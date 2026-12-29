from types import SimpleNamespace

from app.modules.matching.scoring import score_job
from app.modules.memory.global_preferences import aggregate_global_weights, global_adjustment


def _contrib(user: str, weight: float, **features: object) -> dict:
    return {"user_id": user, "weight": weight, "features": features}


def test_aggregate_drops_below_k_anonymity() -> None:
    contributions = [
        _contrib("u1", 1.0, remote_type="remote", company="acme", skills=["python"]),
        _contrib("u2", 1.0, remote_type="remote"),
        _contrib("u3", -1.0, remote_type="remote"),
        _contrib("u1", 1.0, seniority="senior"),
    ]
    weights = aggregate_global_weights(contributions, min_users=3)

    # remote has 3 distinct users → kept; senior has 1 → dropped.
    assert weights["remote_type"] == {"remote": 0.25}
    assert weights["seniority"] == {}
    # Company/skill dimensions are never globalized.
    assert set(weights) == {"remote_type", "seniority", "employment_type", "region"}


def test_aggregate_smoothing_matches_per_user_formula() -> None:
    contributions = [_contrib(f"u{i}", 1.0, region="india") for i in range(5)]
    weights = aggregate_global_weights(contributions, min_users=5)
    # total=5, strength=5 → 5/6 ≈ 0.8333
    assert weights["region"]["india"] == 0.8333


def test_global_adjustment_caps_and_cites() -> None:
    points, reasons = global_adjustment(
        {"remote_type": {"remote": 1.0}, "seniority": {"senior": 1.0}},
        remote_type=SimpleNamespace(value="remote"),
        seniority=SimpleNamespace(value="senior"),
    )
    assert points == 2.0
    assert len(reasons) == 2

    capped, _ = global_adjustment(
        {
            "remote_type": {"remote": 1.0},
            "seniority": {"senior": 1.0},
            "employment_type": {"full_time": 1.0},
            "region": {"india": 1.0},
        },
        remote_type="remote",
        seniority="senior",
        employment_type="full_time",
        region="india",
    )
    assert capped == 3.0  # default cap


def test_score_job_applies_global_blend() -> None:
    profile = SimpleNamespace(
        skills=["python"],
        years_experience=5.0,
        remote_pref=SimpleNamespace(value="remote"),
        summary=None,
    )
    job = SimpleNamespace(
        title="Backend Engineer",
        description="Build APIs with Python. Remote friendly.",
        skills=["python"],
        remote_type=SimpleNamespace(value="remote"),
        seniority=SimpleNamespace(value="senior"),
        employment_type=SimpleNamespace(value="full_time"),
        region="international",
        posted_at=None,
    )
    parsed = {"skills": ["python"], "summary": "5 years of Python."}
    base = score_job(
        profile=profile,  # type: ignore[arg-type]
        parsed=parsed,
        resume_text="Python backend engineer.",
        job=job,  # type: ignore[arg-type]
    )
    boosted = score_job(
        profile=profile,  # type: ignore[arg-type]
        parsed=parsed,
        resume_text="Python backend engineer.",
        job=job,  # type: ignore[arg-type]
        global_preferences={"remote_type": {"remote": 1.0}},
    )
    assert boosted["score"] > base["score"]
    assert boosted["global_adjustment"] == 1.0
    assert "Global trends" in boosted["rationale"]["summary"]
