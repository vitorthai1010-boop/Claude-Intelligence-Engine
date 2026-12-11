from pathlib import Path

import pytest

from cie.storage import Store


STAMP = "2026-12-11T00:00:00+00:00"


def _store(path: Path) -> Store:
    store = Store(path)
    store.create_project("alpha", "Alpha")
    store.create_project("beta", "Beta")
    return store


def _note(store: Store, project: str, text: str) -> int:
    return store.insert(
        "notes", project, ("content", "tags", "created_at"),
        (text, "[]", STAMP), "note.create",
    )


def test_detects_opposite_states_as_reviewable_candidates(tmp_path: Path):
    store = _store(tmp_path / "cie.sqlite3")
    enabled = _note(store, "alpha", "The server feature is enabled for project memory")
    disabled = _note(store, "alpha", "The server feature is disabled for project memory")

    result = store.detect_memory_conflicts("alpha")

    assert result["candidates_found"] == 1
    candidate = result["candidates"][0]
    assert {candidate["left_id"], candidate["right_id"]} == {enabled, disabled}
    assert candidate["status"] == "pending"
    assert "opposite_terms:enabled/disabled" in candidate["signals"]
    assert "do not prove a contradiction" in result["note"]


def test_detects_negation_mismatch_but_does_not_auto_confirm(tmp_path: Path):
    store = _store(tmp_path / "cie.sqlite3")
    _note(store, "alpha", "The server stores project memory")
    _note(store, "alpha", "The server does not store project memory")

    result = store.detect_memory_conflicts("alpha")

    assert result["candidates_found"] == 1
    assert "negation_mismatch" in result["candidates"][0]["signals"]
    assert result["candidates"][0]["status"] == "pending"


def test_detection_is_project_scoped_and_ignores_archived_or_superseded(tmp_path: Path):
    store = _store(tmp_path / "cie.sqlite3")
    old = _note(store, "alpha", "The server feature is enabled for project memory")
    new = _note(store, "alpha", "The server feature is disabled for project memory")
    archived = _note(store, "alpha", "The database option is enabled for project memory")
    store.link_memory("alpha", "note", new, "supersedes", "note", old)
    store.archive_memory_record("alpha", "note", archived)
    _note(store, "beta", "The server feature is disabled for project memory")

    assert store.detect_memory_conflicts("alpha")["candidates_found"] == 0
    assert store.detect_memory_conflicts("beta")["candidates_found"] == 0


def test_detection_is_idempotent_and_review_state_is_persisted(tmp_path: Path):
    store = _store(tmp_path / "cie.sqlite3")
    left = _note(store, "alpha", "The server feature is enabled for project memory")
    right = _note(store, "alpha", "The server feature is disabled for project memory")

    first = store.detect_memory_conflicts("alpha")
    second = store.detect_memory_conflicts("alpha")
    conflict_id = first["candidates"][0]["id"]

    assert first["new_candidates"] == 1
    assert second["new_candidates"] == 0
    assert len(store.list_memory_conflicts("alpha", "pending")) == 1

    result = store.review_memory_conflict(
        "alpha", conflict_id, "dismissed", "Different environments explain the difference."
    )
    assert result["reviewed"] is True
    reviewed = store.list_memory_conflicts("alpha", "dismissed")[0]
    assert reviewed["review_note"].startswith("Different environments")
    assert store.context("alpha")["notes"][0]["id"] in {left, right}


def test_review_rejects_invalid_status_and_cross_project_id(tmp_path: Path):
    store = _store(tmp_path / "cie.sqlite3")
    _note(store, "alpha", "The server feature is enabled for project memory")
    _note(store, "alpha", "The server feature is disabled for project memory")
    conflict_id = store.detect_memory_conflicts("alpha")["candidates"][0]["id"]

    with pytest.raises(ValueError, match="Status must be"):
        store.review_memory_conflict("alpha", conflict_id, "pending")
    with pytest.raises(ValueError, match="not found"):
        store.review_memory_conflict("beta", conflict_id, "confirmed")


def test_detection_rejects_invalid_threshold_and_unknown_project(tmp_path: Path):
    store = _store(tmp_path / "cie.sqlite3")
    with pytest.raises(ValueError, match="between 0 and 1"):
        store.detect_memory_conflicts("alpha", 1.5)
    with pytest.raises(ValueError, match="Unknown project"):
        store.detect_memory_conflicts("missing")
