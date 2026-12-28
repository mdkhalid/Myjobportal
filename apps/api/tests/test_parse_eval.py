from app.modules.resumes.parse_eval import GOLDEN_SET, run_parse_eval, score_fields


def test_score_fields_matches_fixture_shape() -> None:
    expected = {
        "contact": {"name": "Ada Lovelace", "email": "ada@example.com"},
        "skills": ["python", "fastapi"],
        "experience": [{"company": "Acme", "title": "Engineer", "start": "2020-01"}],
        "headline": "Backend Engineer",
        "summary": "present",
    }
    actual = {
        "contact": {"name": "ada lovelace", "email": "ADA@example.com", "phone": ""},
        "skills": ["FastAPI", "Python"],
        "experience": [{"company": "Acme", "title": "Engineer", "start": "2020-01"}],
        "headline": "backend engineer",
        "summary": "Something real.",
    }
    fields = score_fields(expected, actual)
    assert all(fields.values()), fields


def test_parse_eval_report_shape_and_honest_baseline() -> None:
    report = run_parse_eval()
    assert report["cases"] == len(GOLDEN_SET)
    assert 0.0 <= report["overall_accuracy"] <= 1.0
    assert set(report["per_field"]) >= {"contact.email", "skills", "experience"}
    # Report is honest: passed reflects the targets, whatever the baseline is.
    assert report["passed"] == (
        report["overall_accuracy"] >= report["targets"]["overall"]
        and report["experience_skills_accuracy"] >= report["targets"]["experience_skills"]
    )
