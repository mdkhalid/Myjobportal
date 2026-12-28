from datetime import datetime, timezone
from types import SimpleNamespace

from app.modules.matching.scoring import score_job


def _profile() -> SimpleNamespace:
    return SimpleNamespace(
        skills=["python"],
        years_experience=5.0,
        remote_pref=SimpleNamespace(value="remote"),
        summary=None,
    )


def _job() -> SimpleNamespace:
    return SimpleNamespace(
        title="Backend Engineer",
        description="Build APIs with Python and PostgreSQL. Remote friendly.",
        skills=["python", "postgresql"],
        remote_type=SimpleNamespace(value="remote"),
        seniority=SimpleNamespace(value="senior"),
        employment_type=SimpleNamespace(value="full_time"),
        region="international",
        posted_at=datetime.now(timezone.utc),
    )


def _score(**kwargs: object) -> dict:
    return score_job(
        profile=_profile(),  # type: ignore[arg-type]
        parsed={"skills": ["python"], "summary": "5 years of Python."},
        resume_text="Python backend engineer with FastAPI experience.",
        job=_job(),  # type: ignore[arg-type]
        **kwargs,  # type: ignore[arg-type]
    )


def test_vector_fusion_adjusts_score_and_annotates() -> None:
    base = _score()
    fused = _score(vector_similarity=1.0, vector_weight=0.35)

    assert fused["vector_similarity"] == 1.0
    assert fused["vector_adjustment"] is not None
    assert fused["score"] > base["score"]
    assert "Hybrid semantic recall" in fused["rationale"]["summary"]
    assert any(
        "Semantic (vector) similarity" in strength["text"]
        for strength in fused["rationale"]["strengths"]
    )


def test_no_vector_keeps_deterministic_score() -> None:
    base = _score()
    assert base["vector_similarity"] is None
    assert base["vector_adjustment"] is None
    assert base["rationale"]["vector_similarity"] is None
