"""Offline canary/drift checks for portal adapters (F-ADM-06 / F-PORT-07 groundwork).

Each bundled JSON fixture replays a recorded, sanitized apply-form snapshot
through the same guarded dry-run state machine used by the browser worker
(``execute_apply`` with ``submit=False``). No live portal is ever contacted:

- The allowlist guard must accept the fixture URL (adapter domain/subdomains
  over HTTPS).
- The dry-run must end at ``filled`` (never a blocker handoff, never submit).
- Every expected canonical field must be matched by the fixture form labels;
  a label/selector move surfaces as ``missing_field:<name>`` drift.

Drift marks active adapters ``degraded`` (service layer) and is audited.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.integrations.browser.driver import execute_apply, url_allowed
from app.modules.portals.adapters import (
    REQUIRED_FIELDS,
    canonical_fields_from_facts,
)
from app.modules.portals.service import normalize_domain

FIXTURES_DIR = Path(__file__).resolve().parent / "canary_fixtures"
_SAFE_DOMAIN = re.compile(r"^[a-z0-9][a-z0-9.-]*$")

SAMPLE_FACTS: tuple[dict[str, str], ...] = (
    {"fact_key": "contact.name", "value": "Canary Candidate"},
    {"fact_key": "contact.email", "value": "canary@example.com"},
    {"fact_key": "contact.phone", "value": "+10000000000"},
    {"fact_key": "contact.location", "value": "Remote"},
)


@dataclass(frozen=True)
class CanaryCheck:
    name: str
    ok: bool
    detail: str


@dataclass(frozen=True)
class CanaryResult:
    status: str  # passed | drift_detected | unsupported
    domain: str
    adapter_version: str
    fixture_version: str | None
    checks: tuple[CanaryCheck, ...] = ()
    failure_reasons: tuple[str, ...] = ()


@lru_cache(maxsize=32)
def _load_fixture_file(domain: str) -> dict[str, Any] | None:
    path = FIXTURES_DIR / f"{domain}.json"
    if not path.is_file():
        return None
    loaded = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        return None
    return loaded


def load_canary_fixture(domain: str) -> dict[str, Any] | None:
    """Load the bundled fixture for a normalized domain, or None if absent."""
    normalized = normalize_domain(domain)
    if not _SAFE_DOMAIN.match(normalized):
        return None
    fixture = _load_fixture_file(normalized)
    if fixture is None:
        return None
    return dict(fixture)


class ReplayPage:
    """Deterministic BrowserPage replaying a fixture snapshot (no network)."""

    def __init__(self, *, labels: list[str], text: str, url: str) -> None:
        self._labels = {str(label).strip().lower() for label in labels}
        self._text = text
        self._goto_url = url
        self._url = "about:blank"
        self.fills: list[tuple[str, str]] = []
        self.submit_attempted = False

    async def goto(self, url: str) -> None:
        self._url = self._goto_url or url

    def url(self) -> str:
        return self._url

    async def text(self) -> str:
        return self._text

    async def fill_by_label(self, labels: list[str], value: str) -> bool:
        for label in labels:
            if label.strip().lower() in self._labels:
                self.fills.append((label, value))
                return True
        return False

    async def screenshot(self) -> bytes | None:
        return None

    async def click_submit(self) -> bool:
        self.submit_attempted = True
        return False

    async def wait_after_submit(self) -> None:
        return None


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if isinstance(item, (str, int, float))]


def _sample_fields() -> dict[str, dict[str, Any]]:
    fields, _ = canonical_fields_from_facts([dict(fact) for fact in SAMPLE_FACTS])
    return fields


async def run_canary(
    adapter: Any,
    *,
    fixtures: dict[str, Any] | None = None,
) -> CanaryResult:
    """Run guarded dry-run fixture checks for one adapter (pure offline)."""
    domain = normalize_domain(str(adapter.domain))
    adapter_version = str(adapter.version)
    fixture = fixtures if fixtures is not None else load_canary_fixture(domain)
    if fixture is None:
        return CanaryResult(
            status="unsupported",
            domain=domain,
            adapter_version=adapter_version,
            fixture_version=None,
            checks=(
                CanaryCheck(
                    "fixture_available",
                    False,
                    f"No bundled canary fixture for {domain}",
                ),
            ),
            failure_reasons=("no_fixture",),
        )

    checks: list[CanaryCheck] = []
    failures: list[str] = []
    fixture_version = str(fixture.get("fixture_version") or "") or None
    fixture_domain = normalize_domain(str(fixture.get("domain") or ""))

    checks.append(CanaryCheck("fixture_available", True, "Bundled offline fixture loaded"))
    if fixture_domain != domain:
        checks.append(
            CanaryCheck(
                "fixture_domain",
                False,
                f"Fixture domain {fixture_domain or 'unknown'} != adapter {domain}",
            )
        )
        failures.append("fixture_domain_mismatch")

    capabilities = _string_list(list(getattr(adapter, "capabilities", None) or []))
    has_apply = "apply" in capabilities
    checks.append(
        CanaryCheck(
            "capability_apply",
            has_apply,
            "apply capability declared" if has_apply else "adapter lacks apply capability",
        )
    )
    if not has_apply:
        failures.append("missing_capability:apply")

    raw_scenarios = fixture.get("scenarios")
    scenarios = raw_scenarios if isinstance(raw_scenarios, list) else []
    if not scenarios:
        checks.append(CanaryCheck("scenarios", False, "Fixture has no scenarios"))
        failures.append("no_scenarios")

    fields = _sample_fields()
    for raw in scenarios:
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("name") or "default")
        url = str(raw.get("url") or "")
        labels = _string_list(raw.get("labels"))
        text = str(raw.get("text") or "")
        expected = _string_list(raw.get("expected_fields")) or list(REQUIRED_FIELDS)

        if not url_allowed(url, domain):
            checks.append(
                CanaryCheck(
                    f"{name}:url_guard",
                    False,
                    f"Fixture URL outside allowlist: {url}",
                )
            )
            failures.append(f"{name}:url_outside_allowlist")
            continue
        checks.append(CanaryCheck(f"{name}:url_guard", True, url))

        page = ReplayPage(labels=labels, text=text, url=url)
        result = await execute_apply(
            page,
            url=url,
            domain=domain,
            fields=fields,
            submit=False,
        )
        if result.outcome != "filled":
            if result.outcome == "awaiting_user" and result.blocker:
                reason = f"blocker:{result.blocker}"
            else:
                reason = result.reason or result.outcome
            checks.append(
                CanaryCheck(
                    f"{name}:dry_run",
                    False,
                    f"outcome={result.outcome} reason={reason}",
                )
            )
            failures.append(f"{name}:{reason}")
            continue
        if page.submit_attempted:
            checks.append(
                CanaryCheck(f"{name}:dry_run", False, "canary attempted to submit")
            )
            failures.append(f"{name}:submit_attempted")
            continue
        checks.append(CanaryCheck(f"{name}:dry_run", True, "filled without submit"))

        missing = [field for field in expected if field not in result.filled_fields]
        if missing:
            checks.append(
                CanaryCheck(
                    f"{name}:fields",
                    False,
                    "missing fields: " + ", ".join(missing),
                )
            )
            failures.extend(f"{name}:missing_field:{field}" for field in missing)
        else:
            checks.append(
                CanaryCheck(
                    f"{name}:fields",
                    True,
                    f"filled {len(expected)} canonical field(s)",
                )
            )

    status = "drift_detected" if failures else "passed"
    return CanaryResult(
        status=status,
        domain=domain,
        adapter_version=adapter_version,
        fixture_version=fixture_version,
        checks=tuple(checks),
        failure_reasons=tuple(failures),
    )
