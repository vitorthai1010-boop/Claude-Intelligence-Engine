from pathlib import Path

import pytest

from cie.storage import Store
from cie.consolidation import MemoryConsolidator


STAMP = "2026-12-11T00:00:00+00:00"


def _setup(path: Path):
    store = Store(path)
    store.create_project("alpha", "Alpha")
    store.create_project("beta", "Beta")
    consolidator = MemoryConsolidator(path)
    return store, consolidator


def _note(store, project, content):
    return store.insert(
        "notes", project, ("content", "tags", "created_at"),
        (content, "[]", STAMP), "note.create",
    )


def test_detects_near_duplicate_candidates_for_review(tmp_path):
    store, consolidator = _setup(tmp_path / "cie.sqlite3")
    first = _note(store, "alpha", "NovaBlock project uses a persistent SQLite memory database")
    second = _note(store, "alpha", "NovaBlock project uses persistent SQLite memory database")

    result = consolidator.detect("alpha")

    assert result["candidates_found"] == 1
    candidate = result["candidates"][0]
    assert {candidate["left_id"], candidate["right_id"]} == {first, second}
    assert candidate["status"] == "pending"
    assert "does not prove" in result["note"]


def test_detection_is_idempotent_and_review_is_persisted(tmp_path):
    store, consolidator = _setup(tmp_path / "cie.sqlite3")
    _note(store, "alpha", "NovaBlock project uses a persistent SQLite memory database")
    _note(store, "alpha", "NovaBlock project uses persistent SQLite memory database")

    first = consolidator.detect("alpha")
    second = consolidator.detect("alpha")
    candidate_id = first["candidates"][0]["id"]

    assert first["new_candidates"] == 1
    assert second["new_candidates"] == 0
    assert consolidator.review("alpha", candidate_id, "duplicate", "Same memory, wording differs.")["reviewed"]
    assert consolidator.list_candidates("alpha", "duplicate")[0]["review_note"].startswith("Same memory")


def test_excludes_archived_superseded_and_other_projects(tmp_path):
    store, consolidator = _setup(tmp_path / "cie.sqlite3")
    old = _note(store, "alpha", "NovaBlock project uses a persistent SQLite memory database")
    current = _note(store, "alpha", "NovaBlock project uses persistent SQLite memory database")
    archived_a = _note(store, "alpha", "Archived memory contains a different database record")
    archived_b = _note(store, "alpha", "Archived memory contains different database record")
    store.link_memory("alpha", "note", current, "supersedes", "note", old)
    store.archive_memory_record("alpha", "note", archived_a)
    store.archive_memory_record("alpha", "note", archived_b)
    _note(store, "beta", "NovaBlock project uses persistent SQLite memory database")

    assert consolidator.detect("alpha")["candidates_found"] == 0
    assert consolidator.detect("beta")["candidates_found"] == 0


def test_review_rejects_invalid_status_and_cross_project_id(tmp_path):
    store, consolidator = _setup(tmp_path / "cie.sqlite3")
    _note(store, "alpha", "NovaBlock project uses a persistent SQLite memory database")
    _note(store, "alpha", "NovaBlock project uses persistent SQLite memory database")
    candidate_id = consolidator.detect("alpha")["candidates"][0]["id"]

    with pytest.raises(ValueError, match="Status must be"):
        consolidator.review("alpha", candidate_id, "pending")
    with pytest.raises(ValueError, match="not found"):
        consolidator.review("beta", candidate_id, "duplicate")


def test_rejects_invalid_threshold_and_unknown_project(tmp_path):
    _, consolidator = _setup(tmp_path / "cie.sqlite3")
    with pytest.raises(ValueError, match="between 0 and 1"):
        consolidator.detect("alpha", 1.5)
    with pytest.raises(ValueError, match="Unknown project"):
        consolidator.detect("missing")
