from app.modules.career.interview import build_questions


def _experience() -> list[dict]:
    return [
        {
            "fact_id": "fact-exp-1",
            "value": {
                "title": "Backend Engineer",
                "company": "Acme",
                "bullets": ["Built FastAPI services handling 3 production APIs"],
            },
        }
    ]


def test_build_questions_grounds_in_confirmed_facts() -> None:
    questions = build_questions(
        job_title="Senior Backend Engineer",
        job_skills={"python", "fastapi", "kubernetes"},
        matched_skills=["fastapi", "python"],
        missing_skills=["kubernetes"],
        experience=_experience(),
    )

    kinds = [item.kind for item in questions]
    assert kinds[0] == "technical"
    assert "gap" in kinds
    assert "behavioral" in kinds
    assert kinds[-1] == "closing"

    technical = [item for item in questions if item.kind == "technical"]
    fastapi_q = next(item for item in technical if item.skill == "fastapi")
    assert fastapi_q.star is not None
    assert fastapi_q.star.fact_ids == ["fact-exp-1"]
    assert "Acme" in fastapi_q.star.situation

    behavioral = next(item for item in questions if item.kind == "behavioral")
    assert "Acme" in behavioral.question
    assert behavioral.star is not None

    gap = next(item for item in questions if item.kind == "gap")
    assert gap.skill == "kubernetes"
    assert gap.star is None


def test_build_questions_without_experience_has_no_star() -> None:
    questions = build_questions(
        job_title="Backend Engineer",
        job_skills={"python"},
        matched_skills=["python"],
        missing_skills=[],
        experience=[],
    )
    assert all(item.star is None for item in questions)
    assert questions[-1].kind == "closing"
