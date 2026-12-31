"""Undelivered parcels must outlive the search window of their email."""

from datetime import datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest

from custom_components.mail_and_packages.const import CONF_17TRACK_API_KEY
from custom_components.mail_and_packages.coordinator import (
    ACTIVE_STALE_DAYS,
    MailDataUpdateCoordinator,
)

COORDINATOR = "custom_components.mail_and_packages.coordinator."
UNIVERSAL = "custom_components.mail_and_packages.shippers.universal."
HERMES = "H1033370005537701050"
UPS = "1Z999AA10123456784"
TRANSIT = {"status": "InTransit", "status_code": 10, "last_update": "2026-12-01"}
DELIVERED = {
    "status": "Delivered",
    "status_code": 40,
    "last_update": datetime.now().date().isoformat(),
}
NOT_FOUND = {"status": "NotFound", "status_code": 0}


def _coordinator(hass, api_key="synthetic"):
    """Return a coordinator with synthetic settings and storage."""
    config = {
        "host": "imap.test.invalid",
        "scan_interval": 5,
        "resources": ["none"],
        CONF_17TRACK_API_KEY: api_key,
    }
    with patch(COORDINATOR + "Store", return_value=AsyncMock()):
        coordinator = MailDataUpdateCoordinator(hass, config)
    coordinator._store.async_load.return_value = None
    return coordinator


async def _scan(coordinator, number, status, mail=False):
    """Run a full scan with a mocked mailbox and 17track client."""
    client = AsyncMock(auth_failed=False, rate_limited=False)
    client.get_status_batch.return_value = {number: dict(status)} if status else {}
    body = f"Content-Type: text/plain\r\n\r\nSendungsnummer {number}\r\n".encode()
    coordinator._universal._recent = {}
    search = AsyncMock(return_value=[b"1"] if mail else [])
    if mail is None:
        search.side_effect = OSError("synthetic search failure")
    account = AsyncMock()
    with (
        patch.object(coordinator, "_setup_image_config", side_effect=lambda _, c: c),
        patch.object(coordinator, "_get_imap_connection", return_value=account),
        patch.object(coordinator, "_prefetch_imap_searches", return_value=account),
        patch(COORDINATOR + "logout"),
        patch(UNIVERSAL + "email_search_since", search),
        patch(UNIVERSAL + "email_fetch_batch", return_value=("OK", [body])),
        patch(COORDINATOR + "EmailCache") as cache,
        patch(UNIVERSAL + "SeventeenTrackClient", return_value=client),
    ):
        cache.return_value.fetch_batch = AsyncMock(return_value=("OK", [body]))
        data = await coordinator._scan(coordinator.hass, coordinator.config)
    return data, client


def _numbers(data):
    """Return the numbers shown as active."""
    return [row["number"] for row in data.get("universal_tracking_details", [])]


@pytest.mark.parametrize("number", [HERMES, UPS])
async def test_parcel_stays_until_delivered(hass, number):
    """The parcel survives a missing email and a restart, then is archived once."""
    first = _coordinator(hass)
    data, _ = await _scan(first, number, TRANSIT, mail=True)
    assert _numbers(data) == [number]

    coordinator = _coordinator(hass)
    coordinator._store.async_load.return_value = first._store.async_save.call_args.args[
        0
    ]
    data, _ = await _scan(coordinator, number, TRANSIT)
    assert _numbers(data) == [number]
    assert data["universal_packages"] == 1

    data, _ = await _scan(coordinator, number, DELIVERED)
    assert _numbers(data) == []
    assert [r["number"] for r in data["packages_history_details"]] == [number]

    data, client = await _scan(coordinator, number, DELIVERED)
    client.register.assert_not_called()
    assert data["packages_history"] == 1


@pytest.mark.parametrize("mail", [False, None])
async def test_parcel_survives_provider_and_search_failures(hass, mail):
    """A missing status or failed email search must not drop a known parcel."""
    coordinator = _coordinator(hass)
    await _scan(coordinator, HERMES, TRANSIT, mail=True)
    for status in (None, NOT_FOUND, TRANSIT):
        data, _ = await _scan(coordinator, HERMES, status, mail=mail)
        assert _numbers(data) == [HERMES]


async def test_number_without_carrier_data_is_not_kept(hass):
    """Possible false positives still disappear together with their email."""
    coordinator = _coordinator(hass)
    data, _ = await _scan(coordinator, HERMES, NOT_FOUND, mail=True)
    assert _numbers(data) == [HERMES]
    data, _ = await _scan(coordinator, HERMES, NOT_FOUND)
    assert _numbers(data) == []


async def test_remembered_parcels_need_17track(hass):
    """Without an API key a parcel could never leave the list again."""
    coordinator = _coordinator(hass, api_key="")
    coordinator._active = {
        HERMES: {
            "carrier": "evri",
            "state": "",
            "changed": datetime.now().date().isoformat(),
        }
    }
    data, _ = await _scan(coordinator, HERMES, None)
    assert _numbers(data) == []


async def test_stale_parcel_expires_but_changes_extend_it(hass):
    """Only parcels without any status change expire."""
    coordinator = _coordinator(hass)
    start = datetime(2026, 1, 1).date()

    def day(offset):
        return (start + timedelta(days=offset)).isoformat()

    row = {"number": HERMES, "carrier": "evri", **TRANSIT}
    coordinator._remember_active({"universal_tracking_details": [row]}, day(0))
    row = {**row, "last_update": "2026-01-20"}
    for offset in (20, 20 + ACTIVE_STALE_DAYS):
        coordinator._remember_active({"universal_tracking_details": [row]}, day(offset))
        assert HERMES in coordinator._active
    coordinator._remember_active(
        {"universal_tracking_details": [row]}, day(21 + ACTIVE_STALE_DAYS)
    )
    assert coordinator._active == {}


async def test_corrupt_active_storage_is_ignored(hass):
    """Malformed records must not break the scan."""
    coordinator = _coordinator(hass)
    coordinator._store.async_load.return_value = {
        "active": {HERMES: {"carrier": "evri"}, UPS: None}
    }
    await coordinator._async_load_tracking()
    assert coordinator._active == {}


async def test_long_transit_keeps_carrier_count(hass):
    """The carrier TTL must not drop a parcel this scan still reports."""
    coordinator = _coordinator(hass)
    coordinator._in_transit_tracking = {"ups": {UPS: "2026-01-01"}}
    data = {}
    coordinator._apply_tracking_state(data, {"ups_delivering": [UPS]}, "2026-01-20")
    assert data["ups_delivering"] == 1
    assert coordinator._in_transit_tracking["ups"] == {UPS: "2026-01-01"}
