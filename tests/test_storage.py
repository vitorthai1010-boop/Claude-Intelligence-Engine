from pathlib import Path

import pytest

from cie.storage import Store


def test_project_and_note_round_trip(tmp_path: Path):
    store = Store(tmp_path / "cie.sqlite3")
    store.create_project("alpha", "Alpha", "Test project")

    note_id = store.insert(
        "notes",
        "alpha",
        ("content", "tags", "created_at"),
        ("Keep this decision", '["design"]', "2026-12-11T00:00:00+00:00"),
        "note.create",
    )

    context = store.context("alpha")
    assert context["project"]["name"] == "Alpha"
    assert context["notes"][0]["id"] == note_id
    assert context["notes"][0]["content"] == "Keep this decision"
    assert context["notes"][0]["tags"] == '["design"]'


def test_insert_rejects_unknown_project(tmp_path: Path):
    store = Store(tmp_path / "cie.sqlite3")

    with pytest.raises(ValueError, match="Unknown project"):
        store.insert(
            "notes",
            "missing",
            ("content", "tags", "created_at"),
            ("orphan note", "[]", "2026-12-11T00:00:00+00:00"),
            "note.create",
        )


def test_task_status_update_is_persisted_and_audited(tmp_path: Path):
    store = Store(tmp_path / "cie.sqlite3")
    store.create_project("alpha", "Alpha")
    task_id = store.insert(
        "tasks",
        "alpha",
        ("title", "status", "created_at", "updated_at"),
        (
            "Review storage",
            "todo",
            "2026-12-11T00:00:00+00:00",
            "2026-12-11T00:00:00+00:00",
        ),
        "task.create",
    )

    assert store.update_task(task_id, "done") is True
    assert store.context("alpha")["tasks"][0]["status"] == "done"

    with store.connect() as db:
        event = db.execute(
            "SELECT action, details FROM audit_events ORDER BY id DESC LIMIT 1"
        ).fetchone()

    assert event["action"] == "task.update"
    assert str(task_id) in event["details"]
    assert '"status": "done"' in event["details"]


def test_invalid_task_status_is_rejected(tmp_path: Path):
    store = Store(tmp_path / "cie.sqlite3")

    with pytest.raises(ValueError, match="Invalid task status"):
        store.update_task(1, "finished")


def test_unknown_task_update_returns_false(tmp_path: Path):
    store = Store(tmp_path / "cie.sqlite3")

    assert store.update_task(999, "done") is False
