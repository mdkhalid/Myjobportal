import pytest

from app.integrations.pdf import (
    RESUME_STYLES,
    normalize_style,
    render_pdf_bytes,
    render_resume_html,
)

DATA = {
    "contact": {"name": "Ada Lovelace", "email": "ada@example.com", "phone": "+100"},
    "summary": "Backend engineer.",
    "skills": ["Python", "FastAPI"],
    "experience": [
        {
            "title": "Engineer",
            "company": "Acme",
            "start": "2020-01",
            "end": "2022-01",
            "bullets": ["Built APIs"],
        }
    ],
}


def test_normalize_style_defaults_and_validation() -> None:
    assert RESUME_STYLES == ("classic", "modern", "compact")
    assert normalize_style(None) == "classic"
    assert normalize_style(" Modern ") == "modern"
    assert normalize_style("COMPACT") == "compact"
    with pytest.raises(ValueError):
        normalize_style("fancy")


def test_html_styles_differ_but_keep_same_content_and_headings() -> None:
    classic = render_resume_html(DATA, style="classic")
    modern = render_resume_html(DATA, style="modern")
    compact = render_resume_html(DATA, style="compact")

    for rendered in (classic, modern, compact):
        assert "Ada Lovelace" in rendered
        assert "Built APIs" in rendered
        assert "<h2>Summary</h2>" in rendered
        assert "<h2>Skills</h2>" in rendered
        assert "<h2>Experience</h2>" in rendered

    assert 'data-style="classic"' in classic
    assert 'data-style="modern"' in modern
    assert "#1d4ed8" in modern  # accent headings
    assert "margin: 24px" in compact  # tight margins
    assert "<li>Python</li>" in classic  # classic lists skills
    assert "Python, FastAPI" in modern  # modern/compact inline skills
    assert "Python, FastAPI" in compact


def test_pdf_bytes_differ_by_style_metrics_and_stay_valid() -> None:
    classic = render_pdf_bytes(DATA, style="classic")
    modern = render_pdf_bytes(DATA, style="modern")
    compact = render_pdf_bytes(DATA, style="compact")

    for pdf in (classic, modern, compact):
        assert pdf.startswith(b"%PDF-")
        assert b"Ada Lovelace" in pdf
        assert b"Built APIs" in pdf

    assert classic != modern != compact
    assert b"50 750 Td" in classic
    assert b"56 762 Td" in modern
    assert b"36 776 Td" in compact
    assert b'/F1 9 Tf' in compact


def test_render_rejects_unknown_style() -> None:
    with pytest.raises(ValueError):
        render_resume_html(DATA, style="nope")
    with pytest.raises(ValueError):
        render_pdf_bytes(DATA, style="nope")
