import io
import json
import zipfile
from datetime import datetime, timezone

from app.modules.memory.export import build_export_zip, export_counts

_DATA = {
    "facts": [{"id": "fact-1", "fact_key": "contact.email", "value": "ada@example.com"}],
    "answers": [{"id": "answer-1", "question_text": "Authorized?", "answer": True}],
    "preferences": {"enabled": False, "weights": {}, "signal_count": 1, "signals": [{"id": "s1"}]},
    "events": [{"id": 1, "type": "fact.created"}],
}
_CONSENTS = [
    {
        "id": "consent-1",
        "scope": "memory_learning",
        "adapter_id": None,
        "granted": False,
        "version": "preference-learning-v1",
        "created_at": "2026-12-16T00:00:00+00:00",
    }
]


def _zip() -> zipfile.ZipFile:
    blob = build_export_zip(
        task_id="task-1",
        exported_at=datetime(2026, 12, 16, 12, 0, 0, tzinfo=timezone.utc),
        data=_DATA,
        consents=_CONSENTS,
    )
    return zipfile.ZipFile(io.BytesIO(blob))


def test_export_counts_include_all_sections() -> None:
    counts = export_counts(_DATA, _CONSENTS)
    assert counts == {
        "facts": 1,
        "answers": 1,
        "consents": 1,
        "preference_signals": 1,
        "events": 1,
    }


def test_build_export_zip_contains_sections_and_manifest() -> None:
    archive = _zip()
    assert archive.testzip() is None
    assert archive.namelist() == [
        "manifest.json",
        "facts.json",
        "answers.json",
        "consents.json",
        "preferences.json",
        "events.json",
        "README.txt",
    ]

    manifest = json.loads(archive.read("manifest.json"))
    assert manifest["format"] == "myjobportal-memory-export"
    assert manifest["format_version"] == 1
    assert manifest["task_id"] == "task-1"
    assert manifest["counts"]["consents"] == 1

    assert json.loads(archive.read("facts.json")) == _DATA["facts"]
    assert json.loads(archive.read("answers.json")) == _DATA["answers"]
    assert json.loads(archive.read("consents.json")) == _CONSENTS
    assert json.loads(archive.read("preferences.json"))["enabled"] is False
    assert json.loads(archive.read("events.json")) == _DATA["events"]
    assert "memory export" in archive.read("README.txt").decode().lower()


def test_build_export_zip_empty_sections() -> None:
    blob = build_export_zip(
        task_id="task-empty",
        exported_at=datetime(2026, 12, 16, tzinfo=timezone.utc),
        data={},
        consents=[],
    )
    archive = zipfile.ZipFile(io.BytesIO(blob))
    assert json.loads(archive.read("facts.json")) == []
    assert json.loads(archive.read("consents.json")) == []
    manifest = json.loads(archive.read("manifest.json"))
    assert manifest["counts"]["facts"] == 0
    assert manifest["counts"]["preference_signals"] == 0
