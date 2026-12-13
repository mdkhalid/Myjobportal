from app.modules.portals.adapters import DryRunAdapter, canonical_fields_from_facts


def test_canonical_mapping_from_confirmed_facts() -> None:
    facts = [
        {"fact_key": "contact.name", "value": "Ada Lovelace"},
        {"fact_key": "contact.email", "value": "ada@example.com"},
        {"fact_key": "contact.location", "value": "London"},
        {"fact_key": "skill.python", "value": "Python"},
        {"fact_key": "authorization.work_eu", "value": "EU work authorized"},
        {"fact_key": "unrelated.key", "value": "ignored"},
    ]

    fields, unknown = canonical_fields_from_facts(facts)

    assert fields["full_name"] == {"value": "Ada Lovelace", "source": "fact:contact.name"}
    assert fields["email"]["value"] == "ada@example.com"
    assert fields["skills"]["value"] == ["Python"]
    assert fields["work_authorization"]["value"] == "EU work authorized"
    assert "unrelated.key" not in fields
    assert unknown == ["phone"]


def test_dry_run_adapter_fills_from_facts_then_answers() -> None:
    adapter = DryRunAdapter("https://www.greenhouse.io/jobs/1")
    assert adapter.detect("https://greenhouse.io/apply")
    assert not adapter.detect("https://evil.example.com/apply")

    facts = [
        {"fact_key": "contact.name", "value": "Ada Lovelace"},
        {"fact_key": "contact.email", "value": "ada@example.com"},
    ]
    fields, unknown = adapter.build_fields(facts)
    assert unknown == ["phone", "location"]

    fields, unknown = adapter.build_fields(facts, {"phone": "+100", "location": "London"})
    assert unknown == []
    assert fields["phone"] == {"value": "+100", "source": "answer_bank"}
