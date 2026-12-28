"""Golden-set parse-accuracy eval (F-RES-02, F-PLAT-04).

Scores field-level accuracy of a parser (deterministic baseline here; the
LLM path plugs in behind ``score_parser`` when a key is configured) against
hand-labeled fixtures. Targets from FEATURES F-RES-02: overall >= 90%,
experience/skills >= 95%. The deterministic parser is regex/keyword based,
so its baseline is reported honestly — the gate only *passes* at target;
below-target is a report, not a silent pass.
"""

from __future__ import annotations

from typing import Any

from app.modules.resumes.parser import parse_resume_text

OVERALL_TARGET = 0.90
EXPERIENCE_SKILL_TARGET = 0.95


def _norm(value: Any) -> str:
    return " ".join(str(value or "").strip().lower().split())


def _field_match(expected: Any, actual: Any) -> bool:
    if isinstance(expected, list):
        expected_set = {_norm(item) for item in expected}
        actual_set = {_norm(item) for item in (actual or [])}
        return expected_set == actual_set
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return False
        return all(_field_match(exp, actual.get(key)) for key, exp in expected.items())
    return _norm(expected) == _norm(actual)


def score_fields(expected: dict[str, Any], actual: dict[str, Any]) -> dict[str, bool]:
    """Per-field match booleans for the scored fields."""
    contact_expected = expected.get("contact") or {}
    contact_actual = actual.get("contact") or {}
    experience_expected = expected.get("experience") or []
    experience_actual = actual.get("experience") or []
    results: dict[str, bool] = {
        "contact.name": _field_match(
            contact_expected.get("name"), contact_actual.get("name")
        ),
        "contact.email": _field_match(
            contact_expected.get("email"), contact_actual.get("email")
        ),
        "contact.phone": _field_match(
            contact_expected.get("phone"), contact_actual.get("phone")
        ),
        "skills": _field_match(expected.get("skills"), actual.get("skills")),
        "experience": bool(experience_expected) == bool(experience_actual)
        and _experience_match(experience_expected, experience_actual),
        "headline": _field_match(expected.get("headline"), actual.get("headline")),
        "summary_present": _norm(actual.get("summary")) != ""
        if expected.get("summary")
        else _norm(actual.get("summary")) == "",
    }
    return results


def _experience_match(expected: list[Any], actual: list[Any]) -> bool:
    if len(expected) != len(actual):
        return False
    for exp, act in zip(expected, actual, strict=True):
        if not isinstance(exp, dict) or not isinstance(act, dict):
            return bool(exp == act)
        for key in ("company", "title", "start"):
            if key in exp and not _field_match(exp.get(key), act.get(key)):
                return False
    return True


def accuracy(results: dict[str, bool]) -> float:
    if not results:
        return 0.0
    return sum(1 for ok in results.values() if ok) / len(results)


GOLDEN_SET: list[dict[str, Any]] = [
    {
        "name": "backend_engineer",
        "text": (
            "Priya Sharma\n"
            "priya@example.com\n"
            "+91 9876543210\n"
            "Senior Backend Engineer with Python FastAPI PostgreSQL Redis Docker experience.\n"
            "Built APIs with FastAPI and PostgreSQL. Used Redis for caching.\n"
        ),
        "expected": {
            "contact": {
                "name": "Priya Sharma",
                "email": "priya@example.com",
                "phone": "+91 9876543210",
            },
            "skills": ["docker", "fastapi", "postgresql", "python", "redis"],
            "experience": [{"start": ""}],
            "headline": "",
            "summary": "present",
        },
    },
    {
        "name": "frontend_developer",
        "text": (
            "Alex Chen\n"
            "alex@example.com\n"
            "React TypeScript JavaScript developer with 4 years of experience.\n"
            "Built design systems with React and TypeScript.\n"
        ),
        "expected": {
            "contact": {"name": "Alex Chen", "email": "alex@example.com"},
            "skills": ["javascript", "react", "typescript"],
            "experience": [{"start": ""}],
            "headline": "",
            "summary": "present",
        },
    },
    {
        "name": "ml_engineer_no_phone",
        "text": (
            "Samira Khan\n"
            "samira@example.com\n"
            "Machine Learning Engineer skilled in Python PyTorch TensorFlow SQL.\n"
            "Trained models with PyTorch and deployed with Docker on AWS.\n"
        ),
        "expected": {
            "contact": {"name": "Samira Khan", "email": "samira@example.com", "phone": ""},
            "skills": [
                "aws",
                "docker",
                "machine learning",
                "python",
                "pytorch",
                "sql",
                "tensorflow",
            ],
            "experience": [{"start": ""}],
            "headline": "",
            "summary": "present",
        },
    },
]


def run_parse_eval(parser=parse_resume_text) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    """Score ``parser`` over the golden set. Pure; JSON-serializable report."""
    per_case: list[dict[str, Any]] = []
    totals: dict[str, int] = {}
    hits: dict[str, int] = {}
    for case in GOLDEN_SET:
        actual = parser(case["text"])
        fields = score_fields(case["expected"], actual)
        for field, ok in fields.items():
            totals[field] = totals.get(field, 0) + 1
            hits[field] = hits.get(field, 0) + (1 if ok else 0)
        per_case.append(
            {
                "name": case["name"],
                "accuracy": round(accuracy(fields), 4),
                "fields": fields,
            }
        )

    per_field = {
        field: round(hits.get(field, 0) / totals[field], 4) if totals[field] else 0.0
        for field in totals
    }
    overall_values = [case["accuracy"] for case in per_case]
    overall = round(sum(overall_values) / len(overall_values), 4) if overall_values else 0.0
    exp_skill_values = [
        per_field[field]
        for field in ("skills", "experience")
        if field in per_field
    ]
    exp_skill = (
        round(sum(exp_skill_values) / len(exp_skill_values), 4) if exp_skill_values else 0.0
    )
    return {
        "parser": getattr(parser, "__name__", "custom"),
        "cases": len(GOLDEN_SET),
        "overall_accuracy": overall,
        "experience_skills_accuracy": exp_skill,
        "per_field": per_field,
        "per_case": per_case,
        "targets": {
            "overall": OVERALL_TARGET,
            "experience_skills": EXPERIENCE_SKILL_TARGET,
        },
        "passed": overall >= OVERALL_TARGET and exp_skill >= EXPERIENCE_SKILL_TARGET,
    }
