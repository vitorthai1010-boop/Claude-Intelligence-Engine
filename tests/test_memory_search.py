from pathlib import Path

from cie.storage import Store


def test_search_finds_project_notes_and_ranks_relevant_records(tmp_path: Path):
    store = Store(tmp_path / "cie.sqlite3")
    store.create_project("alpha", "Alpha")
    store.create_project("beta", "Beta")

    store.insert(
        "notes", "alpha", ("content", "tags", "created_at"),
        ("Roblox multiplayer networking replication", '["engineering"]', "2026-12-11T00:00:00+00:00"),
        "note.create",
    )
    store.insert(
        "decisions", "alpha", ("decision", "rationale", "created_at"),
        ("Use server authority", "Protect multiplayer networking state from clients", "2026-12-11T00:00:00+00:00"),
        "decision.create",
    )
    store.insert(
        "notes", "beta", ("content", "tags", "created_at"),
        ("Roblox multiplayer networking", "[]", "2026-12-11T00:00:00+00:00"),
        "note.create",
    )

    results = store.search_memory("alpha", "multiplayer networking")
    assert results
    assert all(row["record_type"] in {"note", "decision"} for row in results)
    assert all("Roblox" not in row["excerpt"] for row in results if row["record_type"] == "decision")
    assert len(results) == 2


def test_search_is_project_scoped_and_handles_empty_or_punctuation_query(tmp_path: Path):
    store = Store(tmp_path / "cie.sqlite3")
    store.create_project("alpha", "Alpha")
    store.create_project("beta", "Beta")
    store.insert(
        "notes", "alpha", ("content", "tags", "created_at"),
        ("Persistent memory architecture", "[]", "2026-12-11T00:00:00+00:00"),
        "note.create",
    )
    store.insert(
        "notes", "beta", ("content", "tags", "created_at"),
        ("Persistent memory architecture", "[]", "2026-12-11T00:00:00+00:00"),
        "note.create",
    )

    assert len(store.search_memory("alpha", "persistent memory")) == 1
    assert store.search_memory("alpha", "") == []
    assert store.search_memory("alpha", "!!!") == []


def test_search_updates_task_index_after_status_change(tmp_path: Path):
    store = Store(tmp_path / "cie.sqlite3")
    store.create_project("alpha", "Alpha")
    task_id = store.insert(
        "tasks", "alpha", ("title", "status", "created_at", "updated_at"),
        ("Review retrieval engine", "todo", "2026-12-11T00:00:00+00:00", "2026-12-11T00:00:00+00:00"),
        "task.create",
    )

    assert store.search_memory("alpha", "retrieval todo")
    assert store.update_task(task_id, "done") is True
    assert store.search_memory("alpha", "retrieval done")
    assert store.search_memory("alpha", "retrieval todo") == []


def test_existing_records_are_backfilled_when_index_is_created(tmp_path: Path):
    database = tmp_path / "cie.sqlite3"
    store = Store(database)
    store.create_project("alpha", "Alpha")
    store.insert(
        "notes", "alpha", ("content", "tags", "created_at"),
        ("Migration preserves old memories", "[]", "2026-12-11T00:00:00+00:00"),
        "note.create",
    )

    # Reinitialization simulates opening an existing database with a missing/new index.
    with store.connect() as db:
        db.execute("DELETE FROM memory_documents")
    reopened = Store(database)
    assert reopened.search_memory("alpha", "migration preserves")
