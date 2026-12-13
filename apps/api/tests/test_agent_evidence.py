from app.modules.agent.evidence import find_evidence, validate_evaluation

TITLE = "Senior Backend Engineer"
DESCRIPTION = "Build APIs with Python and PostgreSQL. Kafka experience is a plus."


def _evaluation(**overrides: object) -> dict:
    start = DESCRIPTION.lower().find("python")
    evaluation: dict = {
        "job_id": "job-1",
        "strengths": [
            {
                "text": "Has python experience",
                "resume_fact_id": "fact-1",
                "job_evidence": {
                    "field": "description",
                    "start": start,
                    "end": start + len("python"),
                    "quote": DESCRIPTION[start : start + len("python")],
                },
            }
        ],
        "gaps": [],
    }
    evaluation.update(overrides)
    return evaluation


def _validate(evaluation: dict) -> list[str]:
    return validate_evaluation(
        title=TITLE,
        description=DESCRIPTION,
        evaluation=evaluation,
        confirmed_fact_ids={"fact-1"},
        allowed_job_ids={"job-1"},
    )


def test_find_evidence_locates_exact_span() -> None:
    evidence = find_evidence(["python"], title=TITLE, description=DESCRIPTION)
    assert evidence is not None
    assert DESCRIPTION[evidence["start"] : evidence["end"]] == evidence["quote"]

    titled = find_evidence(["backend"], title=TITLE, description=DESCRIPTION)
    assert titled is not None and titled["field"] == "title"
    assert find_evidence(["rust"], title=TITLE, description=DESCRIPTION) is None


def test_validate_accepts_exact_evidence_and_confirmed_fact() -> None:
    assert _validate(_evaluation()) == []


def test_validate_rejects_tampered_quote_and_offsets() -> None:
    evaluation = _evaluation()
    evaluation["strengths"][0]["job_evidence"]["quote"] = "Python!"
    assert any("quote" in violation for violation in _validate(evaluation))

    evaluation = _evaluation()
    evaluation["strengths"][0]["job_evidence"]["end"] = 10_000
    assert any("offsets" in violation for violation in _validate(evaluation))


def test_validate_rejects_unknown_job_and_unconfirmed_fact() -> None:
    evaluation = _evaluation(job_id="job-not-retrieved")
    assert any("search_jobs" in violation for violation in _validate(evaluation))

    evaluation = _evaluation()
    evaluation["strengths"][0]["resume_fact_id"] = "fact-unconfirmed"
    assert any("confirmed fact" in violation for violation in _validate(evaluation))
