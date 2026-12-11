import json
from pathlib import Path

import pytest

from cie.storage import Store


def add_note(store: Store, project_id: str, content: str) -> int:
    return store.insert(
        "notes", project_id, ("content", "tags", "created_at"),
        (content, "[]", "2026-12-11T00:00:00+00:00"), "note.create",
    )


def test_archive_restore_and_delete_memory_record(tmp_path: Path):
    store = Store(tmp_path / "cie.sqlite3")
    store.create_project("alpha", "Alpha")
    note_id = add_note(store, "alpha", "Unique archive lifecycle keyword")
    assert store.search_memory("alpha", "archive lifecycle")
    assert store.archive_memory_record("alpha", "note", note_id) == {"archived": True}
    assert store.search_memory("alpha", "archive lifecycle") == []
    assert store.archive_memory_record("alpha", "note", note_id) == {"archived": False}
    assert store.restore_memory_record("alpha", "note", note_id) == {"restored": True}
    assert store.search_memory("alpha", "archive lifecycle")
    assert store.delete_memory_record("alpha", "note", note_id) == {"deleted": True}
    assert store.search_memory("alpha", "archive lifecycle") == []
    with pytest.raises(ValueError, match="not found"):
        store.archive_memory_record("alpha", "note", note_id)


def test_delete_removes_relations_and_search_index(tmp_path: Path):
    store = Store(tmp_path / "cie.sqlite3")
    store.create_project("alpha", "Alpha")
    first = add_note(store, "alpha", "First relation target")
    second = add_note(store, "alpha", "Second relation source")
    store.link_memory("alpha", "note", second, "relates_to", "note", first)
    store.delete_memory_record("alpha", "note", first)
    context = store.get_memory_context("alpha", "note", second)
    assert context["relations"] == []


def test_export_import_round_trip_remaps_ids_and_preserves_lifecycle(tmp_path: Path):
    store = Store(tmp_path / "cie.sqlite3")
    store.create_project("alpha", "Alpha", "Backup test")
    source_id = store.insert(
        "sources", "alpha",
        ("title", "url", "publisher", "published_date", "evidence_note", "created_at"),
        ("Reference", "https://example.com", "Example", "", "Source note",
         "2026-12-11T00:00:00+00:00"), "source.create",
    )
    claim_id = store.insert(
        "claims", "alpha", ("claim", "source_ids", "created_at"),
        ("A claim to preserve", json.dumps([source_id]), "2026-12-11T00:00:00+00:00"),
        "claim.create",
    )
    note_id = add_note(store, "alpha", "Archived note for backup")
    newer_id = add_note(store, "alpha", "Newer note for backup")
    store.link_memory("alpha", "note", newer_id, "supersedes", "note", note_id)
    store.archive_memory_record("alpha", "note", note_id)

    backup = store.export_project("alpha")
    parsed = json.loads(backup)
    assert parsed["schema_version"] == 1
    assert parsed["records"]["claims"][0]["source_ids"] == json.dumps([source_id])

    imported = store.import_project(backup, "alpha-copy")
    maps = imported["id_maps"]
    assert imported["project_id"] == "alpha-copy"
    assert maps["source"][source_id] != source_id or source_id not in {
        row["id"] for row in store.context("alpha-copy")["sources"]
    }
    imported_claim = store.context("alpha-copy")["claims"][0]
    assert json.loads(imported_claim["source_ids"]) == [maps["source"][source_id]]
    assert imported_claim["id"] == maps["claim"][claim_id]
    assert store.search_memory("alpha-copy", "Archived note") == []
    imported_context = store.get_memory_context(
        "alpha-copy", "note", maps["note"][newer_id]
    )
    assert imported_context["relations"][0]["record"]["record_id"] == maps["note"][note_id]


def test_import_rejects_existing_project_and_unsupported_schema(tmp_path: Path):
    store = Store(tmp_path / "cie.sqlite3")
    store.create_project("alpha", "Alpha")
    backup = store.export_project("alpha")
    with pytest.raises(ValueError, match="already exists"):
        store.import_project(backup, "alpha")
    bad = json.loads(backup)
    bad["schema_version"] = 999
    with pytest.raises(ValueError, match="Unsupported backup schema"):
        store.import_project(json.dumps(bad), "beta")


def test_import_is_atomic_when_backup_contains_invalid_relation(tmp_path: Path):
    store = Store(tmp_path / "cie.sqlite3")
    store.create_project("alpha", "Alpha")
    note_id = add_note(store, "alpha", "Atomic import note")
    backup = json.loads(store.export_project("alpha"))
    backup["relations"] = [{
        "from_type": "note", "from_id": note_id, "relation": "unknown",
        "to_type": "note", "to_id": note_id + 1,
    }]
    with pytest.raises(ValueError, match="invalid memory relation"):
        store.import_project(json.dumps(backup), "broken-import")
    assert all(project["id"] != "broken-import" for project in store.list_projects())
