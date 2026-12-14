from app.db.models import EmploymentType, Job, RemoteType, Seniority, UserProfile
from app.modules.matching.scoring import score_job
from app.modules.memory.preferences import (
    SIGNAL_WEIGHTS,
    compute_preference_weights,
    job_features,
    learned_adjustment,
    normalize_company,
)


def _signal(action: str, **features: object) -> dict:
    return {"action": action, "features": features}


def test_aggregation_dismissed_company_is_negative_and_bounded() -> None:
    weights = compute_preference_weights(
        [_signal("dismissed", company="acme", skills=["python"], remote_type="remote")]
    )
    assert weights["company"] == {"acme": -0.5}
    assert weights["skill"] == {"python": -0.5}
    assert weights["remote_type"] == {"remote": -0.5}
    assert weights["seniority"] == {}


def test_aggregation_repeated_applied_saturates_and_opposing_cancels() -> None:
    applied = [_signal("applied", company="acme") for _ in range(3)]
    assert compute_preference_weights(applied)["company"] == {"acme": 0.75}

    mixed = [_signal("applied", company="acme"), _signal("dismissed", company="acme")]
    # (1.0 - 1.0) / (2.0 + 1) == 0 -> pruned below the minimum adjustment.
    assert compute_preference_weights(mixed)["company"] == {}


def test_aggregation_weak_viewed_signal_stays_small() -> None:
    weights = compute_preference_weights([_signal("viewed", company="acme")])
    assert weights["company"]["acme"] == round(0.1 / 1.1, 4)
    assert weights["company"]["acme"] < 0.1


def test_signal_weights_ordering() -> None:
    assert SIGNAL_WEIGHTS["applied"] > SIGNAL_WEIGHTS["saved"] > 0
    assert SIGNAL_WEIGHTS["dismissed"] < SIGNAL_WEIGHTS["unsaved"] < 0
    assert 0 < SIGNAL_WEIGHTS["viewed"] < SIGNAL_WEIGHTS["saved"]


def test_normalize_company_and_job_features() -> None:
    assert normalize_company("  Acme, Inc. ") == "acme inc"
    assert normalize_company(None) is None
    assert normalize_company("!!!") is None

    job = Job(
        title="Backend Engineer",
        description="Python APIs",
        skills=["JS", "Python"],
        remote_type=RemoteType.remote,
        seniority=Seniority.senior,
        employment_type=EmploymentType.full_time,
        region="international",
    )
    features = job_features(job, "Acme, Inc.")
    assert features["company"] == "acme inc"
    assert features["skills"] == ["javascript", "python"]
    assert features["remote_type"] == "remote"
    assert features["seniority"] == "senior"
    assert features["region"] == "international"


def test_learned_adjustment_company_penalty_and_cap() -> None:
    points, reasons = learned_adjustment(
        {"company": {"acme": -0.5}}, company_name="Acme", skills=set()
    )
    assert points == -5.0
    assert reasons and "acme" in reasons[0]

    assert learned_adjustment(None, company_name="Acme") == (0.0, [])
    assert learned_adjustment({}, company_name="Acme") == (0.0, [])

    saturated = {
        "company": {"acme": 1.0},
        "skill": {"python": 1.0},
        "remote_type": {"remote": 1.0},
        "seniority": {"senior": 1.0},
        "employment_type": {"full_time": 1.0},
        "region": {"international": 1.0},
    }
    points, reasons = learned_adjustment(
        saturated,
        company_name="Acme",
        skills={"python"},
        remote_type=RemoteType.remote,
        seniority=Seniority.senior,
        employment_type=EmploymentType.full_time,
        region="international",
    )
    assert points == 15.0  # capped, never above the budget
    assert len(reasons) == 6


def _profile_and_job() -> tuple[UserProfile, Job]:
    profile = UserProfile(
        skills=["Python"],
        years_experience=6.0,
        remote_pref=RemoteType.remote,
    )
    job = Job(
        title="Senior Backend Engineer",
        description="Python FastAPI PostgreSQL APIs with 3+ years experience.",
        skills=["Python"],
        remote_type=RemoteType.remote,
        seniority=Seniority.senior,
        employment_type=EmploymentType.full_time,
        region="remote_global",
        posted_at=None,
    )
    return profile, job


def test_score_job_applies_learned_preferences_transparently() -> None:
    profile, job = _profile_and_job()
    base = score_job(profile=profile, parsed=None, resume_text="Python FastAPI", job=job)
    assert base["preference_adjustment"] == 0.0
    assert base["rationale"]["learned_preferences"] == []

    weights = compute_preference_weights(
        [_signal("dismissed", company="acme"), _signal("dismissed", company="acme")]
    )
    adjusted = score_job(
        profile=profile,
        parsed=None,
        resume_text="Python FastAPI",
        job=job,
        preferences=weights,
        company_name="Acme",
    )
    expected = round(weights["company"]["acme"] * 10, 2)
    assert adjusted["preference_adjustment"] == expected
    assert adjusted["score"] == round(
        min(100.0, max(0.0, base["score"] + expected)), 2
    )
    assert adjusted["score"] < base["score"]
    assert adjusted["rationale"]["learned_preferences"]
    assert "Learned preferences adjusted fit" in adjusted["rationale"]["summary"]

    positive = score_job(
        profile=profile,
        parsed=None,
        resume_text="Python FastAPI",
        job=job,
        preferences={"company": {"acme": 0.75}},
        company_name="ACME",
    )
    assert positive["preference_adjustment"] == 7.5
    assert positive["score"] > base["score"]
