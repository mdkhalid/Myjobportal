from app.modules.memory.service import facts_from_parsed_resume, facts_from_profile
from app.modules.resumes.parser import parse_resume_text


def _by_key(facts: list[dict]) -> dict[str, dict]:
    return {fact["fact_key"]: fact for fact in facts}


def test_facts_from_parsed_resume_maps_sections() -> None:
    parsed = {
        "contact": {
            "name": "Ada Lovelace",
            "email": "ada@example.com",
            "phone": "",
            "location": "London",
            "links": {"github": "https://github.com/ada"},
        },
        "headline": "Backend Engineer",
        "summary": "Builds APIs.",
        "skills": ["Python", "C++", ""],
        "experience": [{"company": "Acme", "title": "Engineer", "bullets": ["Shipped X"]}],
        "education": [],
        "projects": [{"name": "Portal"}],
        "certifications": ["AWS SA"],
        "languages": ["English"],
        "confidence": {"overall": 0.8, "experience": 0.7, "skills": 0.9},
    }

    by_key = _by_key(facts_from_parsed_resume(parsed))

    assert by_key["contact.name"] == {
        "kind": "contact",
        "fact_key": "contact.name",
        "value": "Ada Lovelace",
        "confidence": 0.8,
    }
    assert by_key["contact.email"]["value"] == "ada@example.com"
    assert "contact.phone" not in by_key
    assert by_key["links.github"]["kind"] == "link"
    assert by_key["headline"]["value"] == "Backend Engineer"
    assert by_key["summary"]["confidence"] == 0.8
    assert by_key["skill.python"]["value"] == "Python"
    assert by_key["skill.python"]["confidence"] == 0.9
    assert by_key["skill.c"]["value"] == "C++"
    assert by_key["experience.0"]["kind"] == "experience"
    assert by_key["experience.0"]["confidence"] == 0.7
    assert by_key["projects.0"]["kind"] == "project"
    assert by_key["certifications.0"]["value"] == "AWS SA"
    assert by_key["language.english"]["value"] == "English"


def test_facts_from_parsed_resume_skips_empty_and_clamps_confidence() -> None:
    parsed = parse_resume_text("Jo Dev\njo@example.com\nPython developer with FastAPI.\n")

    facts = facts_from_parsed_resume(parsed)
    by_key = _by_key(facts)

    assert by_key["contact.email"]["value"] == "jo@example.com"
    assert all(fact["value"] not in ("", [], None) for fact in facts)

    clamped = facts_from_parsed_resume(
        {"contact": {"email": "a@b.co"}, "confidence": {"overall": 1.7}}
    )
    assert clamped[0]["confidence"] == 1.0


def test_facts_from_parsed_resume_dedupes_by_fact_key() -> None:
    parsed = {"skills": ["Python", "python", "PYTHON"]}

    facts = facts_from_parsed_resume(parsed)

    assert [fact["fact_key"] for fact in facts] == ["skill.python"]


class _Profile:
    headline = "Staff Engineer"
    summary = "Summary"
    location = "Pune"
    country = "IN"
    timezone = "Asia/Kolkata"
    skills = ["Go"]
    links = {"linkedin": "https://linkedin.com/in/x"}
    desired_titles = ["Backend Engineer"]
    desired_locations = []
    remote_pref = "remote"
    employment_types = []
    excluded_companies = []
    min_salary = 100
    salary_currency = "USD"
    years_experience = 5.0


def test_facts_from_profile_maps_and_filters_fields() -> None:
    profile = _Profile()  # type: ignore[assignment]

    all_facts = _by_key(facts_from_profile(profile))  # type: ignore[arg-type]
    assert all_facts["contact.location"]["value"] == "Pune"
    assert all_facts["skill.go"]["kind"] == "skill"
    assert all_facts["links.linkedin"]["value"] == "https://linkedin.com/in/x"
    assert all_facts["preference.desired_titles"]["value"] == ["Backend Engineer"]
    assert all_facts["preference.remote_pref"]["value"] == "remote"
    assert all_facts["preference.min_salary"]["value"] == {"amount": 100, "currency": "USD"}
    assert "preference.desired_locations" not in all_facts

    only_skills = facts_from_profile(profile, {"skills"})  # type: ignore[arg-type]
    assert [fact["fact_key"] for fact in only_skills] == ["skill.go"]
