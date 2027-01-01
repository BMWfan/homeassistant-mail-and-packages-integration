"""Regression tests for the temporary dependency audit policy."""

import json
import subprocess
import sys
from configparser import ConfigParser
from datetime import UTC, datetime
from pathlib import Path

import pytest

from audit_dependencies import audit_status, main

BEFORE = datetime(2027, 1, 1, 22, 59, 59, tzinfo=UTC)
DEADLINE = datetime(2027, 1, 1, 23, tzinfo=UTC)
FINDING = {"id": "CVE-2026-137940", "fix_versions": []}
PILLOW = {"name": "pillow", "version": "13.0.0", "vulns": [FINDING]}


def report(*deps):
    """Build a pip-audit JSON result."""
    return json.dumps({"dependencies": deps, "fixes": []})


def test_exception_expires_and_is_visible(capsys):
    """Only the intended finding before the deadline can pass."""
    assert audit_status(1, report(PILLOW), BEFORE) == 0
    assert "CVE-2026-137940" in capsys.readouterr().err
    assert audit_status(1, report(PILLOW), DEADLINE) == 1
    assert audit_status(0, report({**PILLOW, "vulns": []}), DEADLINE) == 0


@pytest.mark.parametrize(
    "output",
    [
        report({**PILLOW, "version": "12.3.0"}),
        report({**PILLOW, "name": "other"}),
        report({**PILLOW, "vulns": [{**FINDING, "id": "CVE-OTHER"}]}),
        report({**PILLOW, "vulns": [{**FINDING, "fix_versions": ["13.1.0"]}]}),
        report(PILLOW, {**PILLOW, "name": "other"}),
        report(PILLOW, {"name": "other", "skip_reason": "not audited"}),
        report({**PILLOW, "vulns": []}),
        report(),
    ],
)
def test_unapproved_results_fail(output):
    """Never waive another finding, a published fix or incomplete coverage."""
    assert audit_status(1, output, BEFORE) == 1


def test_scanner_errors_fail():
    """Never accept scanner errors or malformed output."""
    assert audit_status(2, report(PILLOW), BEFORE) == 2
    with pytest.raises(json.JSONDecodeError):
        audit_status(1, "invalid", BEFORE)


@pytest.mark.parametrize("code", [0, 1])
def test_duplicate_findings_never_match_temporary_exception(code):
    """Neither an inconsistent success code nor repeated findings may pass."""
    assert audit_status(code, report(PILLOW, PILLOW), BEFORE) == 1


def test_inconsistent_scanner_success_does_not_hide_a_finding():
    """The exception requires a real scanner finding exit code."""
    assert audit_status(0, report(PILLOW), BEFORE) == 1


@pytest.mark.parametrize("key", ["name", "version"])
@pytest.mark.parametrize("value", [None, " ", 42])
def test_incomplete_clean_dependency_blocks_audit(key, value):
    """Incomplete coverage must fail even alongside the approved finding."""
    dep = {"name": "other", "version": "1", "vulns": [], key: value}
    assert audit_status(0, report(dep), BEFORE) == 1
    assert audit_status(1, report(PILLOW, dep), BEFORE) == 1


def test_missing_dependency_identity_blocks_audit():
    """An empty findings list alone cannot identify an audited dependency."""
    assert audit_status(0, report({"vulns": []}), BEFORE) == 1


@pytest.mark.parametrize(
    "finding",
    [
        None,
        {"fix_versions": []},
        {"id": "CVE-OTHER", "fix_versions": None},
        {"id": "CVE-OTHER", "fix_versions": [None]},
    ],
)
def test_malformed_finding_blocks_audit(finding):
    """Malformed scanner findings fail closed instead of being accepted or crashing."""
    assert audit_status(1, report({**PILLOW, "vulns": [finding]}), BEFORE) == 1


@pytest.mark.parametrize(
    ("code", "output", "expected"),
    [
        (1, report({**PILLOW, "name": "other"}), 1),
        (2, "", 2),
    ],
)
def test_main_runs_strict_audit_and_propagates_failure(
    monkeypatch, code, output, expected
):
    """The real gate scans strictly, ignores nothing and reports failures."""
    commands = []

    def run(command, **kwargs):
        commands.append(command)
        return subprocess.CompletedProcess(command, code, stdout=output)

    monkeypatch.setattr(subprocess, "run", run)
    assert main() == expected
    assert commands == [
        [
            sys.executable,
            *("-I", "-m", "pip_audit", "--local", "--strict"),
            *("--timeout", "15", "--progress-spinner", "off", "--format", "json"),
        ]
    ]


def test_tox_runs_audit_after_tests_without_ignoring_failure():
    """The audit cannot block pytest, and its exit status must count."""
    config = ConfigParser()
    config.read(Path(__file__).parents[1] / "tox.ini")

    def commands(section, key):
        lines = config.get(section, key, fallback="").splitlines()
        return [line for line in lines if line and not line.startswith("#")]

    assert commands("testenv:py314", "commands_post") == [
        "python audit_dependencies.py"
    ]
    assert not config.has_option("testenv:py314", "ignore_errors")
    assert not config.has_option("testenv", "ignore_errors")
    assert "pytest.main()" in "".join(commands("testenv", "commands"))
    assert "audit" not in "".join(
        commands("testenv", "commands") + commands("testenv:py314", "commands_pre")
    )
