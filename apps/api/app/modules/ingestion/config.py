"""Job-source configuration schema (F-JOB-07 / F-ADM-01).

Source config lives in ``job_sources.config`` and is validated by the admin
CRUD endpoints so rate limits and field mappings stay bounded and predictable.
Adapters can read these keys when runtime enforcement is wired; unknown keys
and out-of-range values are rejected rather than stored silently.
"""

from __future__ import annotations

from typing import Any

from app.core.errors import ApiError

SOURCE_NAME_PATTERN = r"^[a-z0-9][a-z0-9_-]{0,63}$"
SOURCE_TYPES = {"api", "rss", "ats", "manual"}

CONFIG_LIMITS: dict[str, tuple[int, int]] = {
    "rate_limit_per_minute": (1, 600),
    "max_items_per_sync": (1, 500),
    "request_timeout_seconds": (1, 300),
}
CONFIG_KEYS = {*CONFIG_LIMITS, "mapping"}
MAX_MAPPING_ENTRIES = 30
MAX_MAPPING_VALUE_LENGTH = 200

SOURCE_MAPPING_FIELDS = {
    "title",
    "description",
    "company_name",
    "location",
    "country",
    "city",
    "remote_type",
    "employment_type",
    "seniority",
    "salary_min",
    "salary_max",
    "salary_currency",
    "salary_period",
    "posted_at",
    "apply_url",
    "canonical_url",
    "skills",
    "tags",
    "external_id",
    "region",
}


def normalize_source_config(config: Any) -> dict[str, Any]:
    if not isinstance(config, dict):
        raise ApiError(422, "VALIDATION_ERROR", "Source config must be a JSON object.")
    unknown = sorted(str(key) for key in config if key not in CONFIG_KEYS)
    if unknown:
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            f"Unknown source config key(s): {', '.join(unknown)}.",
        )
    clean: dict[str, Any] = {}
    for key, (low, high) in CONFIG_LIMITS.items():
        if key not in config or config[key] is None:
            continue
        value = config[key]
        if isinstance(value, bool) or not isinstance(value, int):
            raise ApiError(422, "VALIDATION_ERROR", f"{key} must be an integer.")
        if value < low or value > high:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                f"{key} must be between {low} and {high}.",
            )
        clean[key] = int(value)

    if "mapping" in config and config["mapping"] is not None:
        raw_mapping = config["mapping"]
        if not isinstance(raw_mapping, dict):
            raise ApiError(422, "VALIDATION_ERROR", "mapping must be a JSON object.")
        if len(raw_mapping) > MAX_MAPPING_ENTRIES:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                f"mapping supports at most {MAX_MAPPING_ENTRIES} entries.",
            )
        mapping: dict[str, str] = {}
        for raw_field, raw_value in raw_mapping.items():
            field = str(raw_field).strip()
            if field not in SOURCE_MAPPING_FIELDS:
                raise ApiError(
                    422,
                    "VALIDATION_ERROR",
                    f"Unknown mapping field: {field or raw_field!r}.",
                )
            if (
                not isinstance(raw_value, str)
                or not raw_value.strip()
                or len(raw_value.strip()) > MAX_MAPPING_VALUE_LENGTH
            ):
                raise ApiError(
                    422,
                    "VALIDATION_ERROR",
                    f"Mapping value for {field} must be a non-empty string up to "
                    f"{MAX_MAPPING_VALUE_LENGTH} chars.",
                )
            mapping[field] = raw_value.strip()
        clean["mapping"] = mapping
    return clean
