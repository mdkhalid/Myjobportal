"""Environment-scoped feature flags with env-setting fallback (F-ADM-05).

Flag values resolve in this order for the active environment:

1. ``feature_flags`` row for ``(environment, key)`` written by an admin
   (audited in ``audit_logs``);
2. the deployment env setting named in ``FLAG_DEFINITIONS``;
3. the static default (fail-closed for new behaviour).

Environment labels come from ``ENV`` (e.g. ``dev``, ``staging``, ``prod``);
admins may inspect/override any valid label so one deployment can prepare
flags for another environment.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import ApiError
from app.db.models import FeatureFlag

ENVIRONMENT_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")

FLAG_DEFINITIONS: dict[str, dict[str, Any]] = {
    "auto_apply": {
        "description": (
            "Allow real auto-apply execution paths (still requires consent, "
            "ToS review and a browser worker)."
        ),
        "setting": "feature_auto_apply",
        "default": False,
    },
    "account_creation": {
        "description": "Allow consented portal account-creation handoff.",
        "setting": "feature_account_creation",
        "default": False,
    },
    "alerts": {
        "description": "Emit saved-search match alerts and notifications.",
        "setting": "feature_saved_search_alerts",
        "default": True,
    },
    "new_sources": {
        "description": "Enable newly added job-source adapters.",
        "setting": "feature_new_sources",
        "default": False,
    },
    "prompt_variants": {
        "description": "Enable experimental prompt variants.",
        "setting": "feature_prompt_variants",
        "default": False,
    },
}


def normalize_environment(environment: str | None) -> str:
    if environment is None:
        candidate = (get_settings().env or "dev").strip().lower()
    else:
        candidate = environment.strip().lower()
    if not ENVIRONMENT_PATTERN.fullmatch(candidate):
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            "environment must be 1-32 chars of lowercase letters, digits, '-' or '_'.",
        )
    return candidate


def flag_default_enabled(key: str) -> bool:
    definition = FLAG_DEFINITIONS.get(key)
    if definition is None:
        raise KeyError(key)
    settings = get_settings()
    setting_name = definition.get("setting")
    if setting_name:
        return bool(getattr(settings, setting_name, definition["default"]))
    return bool(definition["default"])


async def get_environment_flag(
    db: AsyncSession,
    key: str,
    *,
    environment: str | None = None,
) -> bool:
    """Resolve one flag for an environment (DB override then env default)."""
    env = normalize_environment(environment)
    row_enabled = await db.scalar(
        select(FeatureFlag.enabled).where(
            FeatureFlag.environment == env, FeatureFlag.key == key
        )
    )
    if row_enabled is not None:
        return bool(row_enabled)
    return flag_default_enabled(key)


async def is_feature_enabled(
    db: AsyncSession,
    key: str,
    *,
    environment: str | None = None,
) -> bool:
    return await get_environment_flag(db, key, environment=environment)
