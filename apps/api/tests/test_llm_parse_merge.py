from app.modules.resumes.llm_parser import merge_parsed


def _det() -> dict:
    return {
        "contact": {
            "name": "Ada Lovelace",
            "email": "ada@example.com",
            "phone": "",
            "location": "",
            "links": {},
        },
        "headline": "",
        "summary": "Builds APIs.",
        "skills": ["python"],
        "experience": [{"company": "", "title": "", "bullets": ["Shipped X"]}],
        "education": [],
        "projects": [],
        "certifications": [],
        "languages": [],
        "confidence": {"overall": 0.7},
    }


def _llm() -> dict:
    return {
        "contact": {
            "name": "WRONG NAME",
            "email": "wrong@example.com",
            "phone": "+44 20 7946 0958",
            "location": "London",
            "links": {"github": "https://github.com/ada"},
        },
        "headline": "Backend Engineer",
        "summary": "FULL LLM SUMMARY THAT MUST NOT WIN",
        "skills": ["rust"],
        "experience": [{"company": "Acme", "title": "Engineer", "bullets": []}],
        "education": [{"institution": "MIT", "degree": "BSc"}],
        "projects": [],
        "certifications": ["AWS SA"],
        "languages": ["English"],
    }


def test_merge_keeps_deterministic_contact_and_fills_gaps() -> None:
    merged = merge_parsed(_det(), _llm())

    # Deterministic contact wins; gaps filled from LLM.
    assert merged["contact"]["name"] == "Ada Lovelace"
    assert merged["contact"]["email"] == "ada@example.com"
    assert merged["contact"]["phone"] == "+44 20 7946 0958"
    assert merged["contact"]["location"] == "London"
    assert merged["contact"]["links"] == {"github": "https://github.com/ada"}

    # Empty det headline filled; non-empty det summary kept.
    assert merged["headline"] == "Backend Engineer"
    assert merged["summary"] == "Builds APIs."

    # Non-empty det sections kept; empty ones filled.
    assert merged["skills"] == ["python"]
    assert merged["experience"][0]["bullets"] == ["Shipped X"]
    assert merged["education"] == [{"institution": "MIT", "degree": "BSc"}]
    assert merged["certifications"] == ["AWS SA"]
    assert merged["languages"] == ["English"]
    assert merged["confidence"]["parser"] == "resume-parse-llm-v1"


def test_merge_tolerates_partial_llm_payload() -> None:
    merged = merge_parsed(_det(), {"contact": {"phone": "+100"}})
    assert merged["contact"]["phone"] == "+100"
    assert merged["contact"]["name"] == "Ada Lovelace"
    assert merged["skills"] == ["python"]
