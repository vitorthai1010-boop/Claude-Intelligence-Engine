from pathlib import Path

import pytest

from cie.storage import Store

STAMP = "2026-12-11T00:00:00+00:00"


def setup_store(path):
    store = Store(path)
    store.create_project("alpha", "Alpha")
    store.create_project("beta", "Beta")
    return store


def add_note(store, project, content):
    return store.insert("notes", project, ("content", "tags", "created_at"),
                        (content, "[]", STAMP), "note.create")


def test_near_duplicate_candidates_are_review_only(tmp_path: Path):
    store = setup_store(tmp_path / "cie.sqlite3")
    a = add_note(store, "alpha", "Roblox project uses a medieval fantasy world with cooperative exploration")
    b = add_note(store, "alpha", "Roblox project uses a medieval fantasy world with cooperative exploration and quests")
    result = store.detect_memory_consolidation_candidates("alpha")
    assert result["candidates_found"] == 1
    assert {result["candidates"][0]["left_id"], result["candidates"][0]["right_id"]} == {a, b}
    assert store.context("alpha")["notes"] and len(store.context("alpha")["notes"]) == 2


def test_skips_archived_superseded_and_explicitly_linked_pairs(tmp_path: Path):
    store = setup_store(tmp_path / "cie.sqlite3")
    old = add_note(store, "alpha", "Roblox project uses a medieval fantasy world with cooperative exploration")
    new = add_note(store, "alpha", "Roblox project uses a medieval fantasy world with cooperative exploration and quests")
    archived = add_note(store, "alpha", "Roblox project uses a medieval fantasy world with cooperative exploration missions")
    store.link_memory("alpha", "note", new, "supersedes", "note", old)
    store.archive_memory_record("alpha", "note", archived)
    assert store.detect_memory_consolidation_candidates("alpha")["candidates_found"] == 0


def test_idempotency_review_and_project_scope(tmp_path: Path):
    store = setup_store(tmp_path / "cie.sqlite3")
    add_note(store, "alpha", "Roblox project uses a medieval fantasy world with cooperative exploration")
    add_note(store, "alpha", "Roblox project uses a medieval fantasy world with cooperative exploration and quests")
    first = store.detect_memory_consolidation_candidates("alpha")
    second = store.detect_memory_consolidation_candidates("alpha")
    cid = first["candidates"][0]["id"]
    assert first["new_candidates"] == 1 and second["new_candidates"] == 0
    store.review_memory_consolidation_candidate("alpha", cid, "confirmed_duplicate", "Reviewed by a person.")
    assert store.list_memory_consolidation_candidates("alpha", "confirmed_duplicate")[0]["review_note"] == "Reviewed by a person."
    assert store.list_memory_consolidation_candidates("beta") == []


def test_invalid_inputs_and_cross_project_review(tmp_path: Path):
    store = setup_store(tmp_path / "cie.sqlite3")
    with pytest.raises(ValueError, match="between 0 and 1"):
        store.detect_memory_consolidation_candidates("alpha", 1.2)
    with pytest.raises(ValueError, match="Unknown project"):
        store.detect_memory_consolidation_candidates("missing")
    add_note(store, "alpha", "Roblox project uses a medieval fantasy world with cooperative exploration")
    add_note(store, "alpha", "Roblox project uses a medieval fantasy world with cooperative exploration and quests")
    cid = store.detect_memory_consolidation_candidates("alpha")["candidates"][0]["id"]
    with pytest.raises(ValueError, match="Status must be"):
        store.review_memory_consolidation_candidate("alpha", cid, "pending")
    with pytest.raises(ValueError, match="not found"):
        store.review_memory_consolidation_candidate("beta", cid, "dismissed")


def test_backup_preserves_candidate_and_review_state(tmp_path: Path):
    store = setup_store(tmp_path / "cie.sqlite3")
    add_note(store, "alpha", "Roblox project uses a medieval fantasy world with cooperative exploration")
    add_note(store, "alpha", "Roblox project uses a medieval fantasy world with cooperative exploration and quests")
    cid = store.detect_memory_consolidation_candidates("alpha")["candidates"][0]["id"]
    store.review_memory_consolidation_candidate("alpha", cid, "dismissed", "Not duplicates.")
    imported = store.import_project(store.export_project("alpha"), "alpha-copy")
    result = store.list_memory_consolidation_candidates("alpha-copy", "dismissed")
    assert imported["project_id"] == "alpha-copy"
    assert len(result) == 1 and result[0]["review_note"] == "Not duplicates."
