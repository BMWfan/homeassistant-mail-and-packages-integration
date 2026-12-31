"""Undelivered parcels must outlive the search window of their email."""

from datetime import datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest

from custom_components.mail_and_packages.const import CONF_17TRACK_API_KEY, DOMAIN
from custom_components.mail_and_packages.coordinator import (
    ACTIVE_STALE_DAYS,
    MailDataUpdateCoordinator,
)
from tests.const import FAKE_CONFIG_DATA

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


@pytest.mark.parametrize("number", [HERMES, UPS])
async def test_aborted_scan_does_not_lose_delivery(hass, number):
    """A delivery reported by an aborted scan is archived by the next one."""
    coordinator = _coordinator(hass)
    await _scan(coordinator, number, TRANSIT, mail=True)
    with (
        patch.object(coordinator, "_process_manual_tracking", side_effect=TimeoutError),
        pytest.raises(TimeoutError),
    ):
        await _scan(coordinator, number, DELIVERED)

    data, _ = await _scan(coordinator, number, DELIVERED)
    assert [r["number"] for r in data["packages_history_details"]] == [number]
    assert _numbers(data) == []


async def test_manual_parcel_keeps_its_memo(hass):
    """An email mentioning a manual number must not take over its tracking."""
    coordinator = _coordinator(hass)
    await _scan(coordinator, HERMES, TRANSIT, mail=True)
    coordinator._manual_tracking = {HERMES: {"carrier": "evri", "memo": "synthetic"}}
    await _scan(coordinator, HERMES, TRANSIT, mail=True)
    assert coordinator._active == {}

    data, _ = await _scan(coordinator, HERMES, TRANSIT)
    assert [(r["source"], r["memo"]) for r in data["universal_tracking_details"]] == [
        ("manual", "synthetic")
    ]


async def test_rejection_does_not_hide_known_parcel(hass):
    """A transient rejection keeps known parcels but still filters new numbers."""
    coordinator = _coordinator(hass)
    rejected = {"status": "Unknown", "status_code": -1}
    data, _ = await _scan(coordinator, UPS, rejected, mail=True)
    assert _numbers(data) == []

    await _scan(coordinator, UPS, TRANSIT, mail=True)
    data, _ = await _scan(coordinator, UPS, rejected)
    assert _numbers(data) == [UPS]
    assert data["ups_delivering"] == 1


async def test_remembered_hermes_number_retries_with_hint(hass):
    """The Hermes hint still applies once the resolved carrier is remembered."""
    number = "12345678901234"
    coordinator = _coordinator(hass)
    await _scan(coordinator, number, {**TRANSIT, "resolved_carrier": "evri"}, mail=True)
    assert coordinator._active[number]["carrier"] == "evri"
    _, client = await _scan(coordinator, number, {"status_code": -1})
    assert client.register.call_args.kwargs == {"carrier_hints": {number: 100031}}


async def test_expired_status_does_not_extend_parcel(hass):
    """17track giving up on a parcel does not count as a status change."""
    coordinator = _coordinator(hass)
    row = {"number": HERMES, "carrier": "evri", **TRANSIT}
    coordinator._remember_active({"universal_tracking_details": [row]}, "2026-01-01")
    row = {**row, "status": "Expired", "status_code": 20}
    coordinator._remember_active({"universal_tracking_details": [row]}, "2026-01-31")
    assert coordinator._active[HERMES]["changed"] == "2026-01-01"
    coordinator._remember_active({"universal_tracking_details": [row]}, "2026-02-01")
    assert coordinator._active == {}


async def test_remove_service_dismisses_automatic_parcel(
    hass, integration_factory, mock_update
):
    """A removed parcel stays gone across scans, restart and delivery."""
    entry = await integration_factory({**FAKE_CONFIG_DATA, CONF_17TRACK_API_KEY: "x"})
    coordinator = entry.runtime_data.coordinator
    coordinator.data, _ = await _scan(coordinator, UPS, TRANSIT, mail=True)
    assert _numbers(coordinator.data) == [UPS]

    async def call(service):
        await hass.services.async_call(
            DOMAIN, service, {"tracking_number": UPS}, blocking=True
        )

    await call("remove_tracking")
    assert _numbers(coordinator.data) == []
    assert coordinator.data["universal_packages"] == 0

    restarted = MailDataUpdateCoordinator(hass, coordinator.config, entry)
    for status in (TRANSIT, DELIVERED):
        data, client = await _scan(restarted, UPS, status, mail=True)
        client.register.assert_not_called()
        assert _numbers(data) == []
        assert data["ups_delivering"] == data["packages_history"] == 0

    # Adding the number manually is an explicit request to track it again.
    with patch.object(
        coordinator._universal,
        "_enrich_with_17track",
        return_value=[{"number": UPS, "carrier": "ups", **TRANSIT}],
    ):
        await call("add_tracking")
    assert _numbers(coordinator.data) == [UPS]
    data, _ = await _scan(coordinator, UPS, TRANSIT, mail=True)
    assert _numbers(data) == [UPS]


async def test_dismissed_parcel_is_ignored_without_17track(hass):
    """Email-based carrier status must not bring a dismissed parcel back."""
    coordinator = _coordinator(hass, api_key="")
    coordinator.data, _ = await _scan(coordinator, UPS, None, mail=True)
    assert coordinator.dismiss_active(UPS)
    data = {"ups_delivering": 1}
    details = {"ups_delivering": [UPS], "ups_delivered": [UPS]}
    coordinator._apply_tracking_state(data, details, "2026-12-30")
    assert data["ups_delivering"] == 0
    assert coordinator._history == []


async def test_dismissal_expires_and_ignores_unknown_numbers(hass):
    """Dismissals are bounded and only recorded for active parcels."""
    coordinator = _coordinator(hass)
    assert not coordinator.dismiss_active(UPS)
    coordinator._dismissed = {UPS: "2026-01-01"}
    coordinator._finalize_history({}, "2026-04-01")
    assert UPS in coordinator._dismissed
    coordinator._finalize_history({}, "2026-04-02")
    assert coordinator._dismissed == {}


@pytest.mark.parametrize("remove", [False, True])
async def test_manual_parcel_leaves_no_ghost_in_transit(
    hass, integration_factory, mock_update, remove
):
    """A manual parcel once seen by email stops counting when it is done."""
    entry = await integration_factory({**FAKE_CONFIG_DATA, CONF_17TRACK_API_KEY: "x"})
    coordinator = entry.runtime_data.coordinator
    coordinator._manual_tracking = {UPS: {"carrier": "ups"}}
    await _scan(coordinator, UPS, TRANSIT, mail=True)
    coordinator.data, _ = await _scan(coordinator, UPS, TRANSIT)
    assert coordinator.data["ups_delivering"] == 1

    if remove:
        await hass.services.async_call(
            DOMAIN, "remove_tracking", {"tracking_number": UPS}, blocking=True
        )
    data, _ = await _scan(coordinator, UPS, DELIVERED)
    assert _numbers(data) == []
    assert data["ups_delivering"] == data["zpackages_transit"] == 0
    assert data["packages_history"] == (0 if remove else 1)
