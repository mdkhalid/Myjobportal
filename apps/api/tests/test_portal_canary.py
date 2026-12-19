import asyncio
import copy
from typing import Any

import pytest

from app.db.models import PortalAdapter
from app.modules.portals.canary import load_canary_fixture, run_canary


def _adapter(
    domain: str,
    *,
    capabilities: list[str] | None = None,
    version: str = "1.0.0",
    status: str = "active",
) -> PortalAdapter:
    return PortalAdapter(
        id="adapter-1",
        domain=domain,
        name=domain.split(".")[0].title(),
        version=version,
        status=status,
        capabilities=capabilities if capabilities is not None else ["apply"],
        config={},
    )


def _fixture(domain: str = "greenhouse.io") -> dict[str, Any]:
    fixture = load_canary_fixture(domain)
    assert fixture is not None
    return copy.deepcopy(fixture)


@pytest.mark.parametrize("domain", ["greenhouse.io", "lever.co", "ashbyhq.com"])
def test_bundled_fixtures_pass_guarded_dry_run(domain: str) -> None:
    adapter = _adapter(domain)
    result = asyncio.run(run_canary(adapter))

    assert result.status == "passed", result.failure_reasons
    assert result.fixture_version == "2026-12-19"
    assert result.failure_reasons == ()
    assert result.checks
    assert all(check.ok for check in result.checks)
    assert any(
        check.name.endswith(":dry_run") and "filled without submit" in check.detail
        for check in result.checks
    )


def test_missing_label_is_selector_drift() -> None:
    fixture = _fixture()
    fixture["scenarios"][0]["labels"] = ["full name", "email address", "location"]

    result = asyncio.run(run_canary(_adapter("greenhouse.io"), fixtures=fixture))

    assert result.status == "drift_detected"
    assert "job_board_apply:missing_field:phone" in result.failure_reasons
    fields_check = next(
        check for check in result.checks if check.name == "job_board_apply:fields"
    )
    assert fields_check.ok is False
    assert "phone" in fields_check.detail


def test_blocker_text_parks_canary_as_drift() -> None:
    fixture = _fixture()
    fixture["scenarios"][0]["text"] = "Apply now. Please enter the verification code we sent."

    result = asyncio.run(run_canary(_adapter("greenhouse.io"), fixtures=fixture))

    assert result.status == "drift_detected"
    assert "job_board_apply:blocker:otp" in result.failure_reasons


def test_fixture_url_outside_allowlist_is_rejected_before_fill() -> None:
    fixture = _fixture()
    fixture["scenarios"][0]["url"] = "https://evil.example.com/apply"

    result = asyncio.run(run_canary(_adapter("greenhouse.io"), fixtures=fixture))

    assert result.status == "drift_detected"
    assert "job_board_apply:url_outside_allowlist" in result.failure_reasons
    assert not any(check.name.endswith(":fields") for check in result.checks)


def test_fixture_domain_mismatch_and_missing_capability_detected() -> None:
    fixture = _fixture("lever.co")
    adapter = _adapter("greenhouse.io", capabilities=["login"])

    result = asyncio.run(run_canary(adapter, fixtures=fixture))

    assert result.status == "drift_detected"
    assert "fixture_domain_mismatch" in result.failure_reasons
    assert "missing_capability:apply" in result.failure_reasons


def test_adapter_without_fixture_is_unsupported_not_drift() -> None:
    result = asyncio.run(run_canary(_adapter("unknown-portal.example")))

    assert result.status == "unsupported"
    assert result.failure_reasons == ("no_fixture",)
    assert result.fixture_version is None
