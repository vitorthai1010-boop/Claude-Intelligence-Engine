from pathlib import Path

from cie.semantic import SemanticMemory


class FakeEmbeddings:
    configured = True
    model = "test-vectors"

    def embed(self, texts):
        vectors = []
        for text in texts:
            lowered = text.lower()
            if "soccer" in lowered or "football" in lowered or "goal" in lowered:
                vectors.append([1.0, 0.0])
            elif "recipe" in lowered or "cooking" in lowered:
                vectors.append([0.0, 1.0])
            else:
                vectors.append([0.5, 0.5])
        return vectors


def _store(path):
    from cie.storage import Store
    store = Store(path)
    store.create_project("alpha", "Alpha")
    store.create_project("beta", "Beta")
    return store


def test_semantic_search_matches_related_meaning_and_is_project_scoped(tmp_path: Path):
    path = tmp_path / "cie.sqlite3"
    store = _store(path)
    store.insert("notes", "alpha", ("content", "tags", "created_at"),
                 ("Football tactics and scoring a goal", "[]", "2026-12-11T00:00:00Z"), "note.create")
    store.insert("notes", "alpha", ("content", "tags", "created_at"),
                 ("Cooking a pasta recipe", "[]", "2026-12-11T00:00:00Z"), "note.create")
    store.insert("notes", "beta", ("content", "tags", "created_at"),
                 ("Football tactics and scoring a goal", "[]", "2026-12-11T00:00:00Z"), "note.create")
    semantic = SemanticMemory(path, FakeEmbeddings())

    assert semantic.index_project("alpha")["indexed"] == 2
    result = semantic.search("alpha", "soccer")
    assert result["results"][0]["excerpt"].startswith("Football")
    assert len(result["results"]) == 2


def test_semantic_index_updates_changed_documents_and_skips_unchanged(tmp_path: Path):
    path = tmp_path / "cie.sqlite3"
    store = _store(path)
    note_id = store.insert("notes", "alpha", ("content", "tags", "created_at"),
                           ("Football practice", "[]", "2026-12-11T00:00:00Z"), "note.create")
    semantic = SemanticMemory(path, FakeEmbeddings())
    assert semantic.index_project("alpha")["indexed"] == 1
    assert semantic.index_project("alpha")["skipped"] == 1
    with store.connect() as db:
        db.execute("UPDATE notes SET content=? WHERE id=?", ("Cooking recipe", note_id))
        row = db.execute("SELECT * FROM notes WHERE id=?", (note_id,)).fetchone()
        store._index_record(db, "notes", row)
    assert semantic.index_project("alpha")["indexed"] == 1
    assert semantic.search("alpha", "recipe")["results"][0]["excerpt"].startswith("Cooking")


def test_semantic_search_excludes_archived_and_superseded_records(tmp_path: Path):
    path = tmp_path / "cie.sqlite3"
    store = _store(path)
    old_id = store.insert("notes", "alpha", ("content", "tags", "created_at"),
                          ("Football old plan", "[]", "2026-12-11T00:00:00Z"), "note.create")
    new_id = store.insert("notes", "alpha", ("content", "tags", "created_at"),
                          ("Football new plan", "[]", "2026-12-11T00:00:00Z"), "note.create")
    archived_id = store.insert("notes", "alpha", ("content", "tags", "created_at"),
                               ("Football archived plan", "[]", "2026-12-11T00:00:00Z"), "note.create")
    store.link_memory("alpha", "note", new_id, "supersedes", "note", old_id)
    store.archive_memory_record("alpha", "note", archived_id)
    semantic = SemanticMemory(path, FakeEmbeddings())
    semantic.index_project("alpha")
    results = semantic.search("alpha", "football")["results"]
    assert {item["record_id"] for item in results} == {new_id}


def test_unconfigured_embeddings_do_not_make_network_calls(tmp_path: Path):
    class Disabled:
        configured = False
        model = ""
    semantic = SemanticMemory(tmp_path / "empty.sqlite3", Disabled())
    result = semantic.index_project("missing")
    assert result["configured"] is False
    assert semantic.search("missing", "anything")["mode"] == "lexical_only"



def test_semantic_index_limit_processes_newest_first_and_leaves_older_docs_for_next_run(tmp_path: Path):
    path = tmp_path / "cie.sqlite3"
    store = _store(path)
    ids = []
    for content in ("Older football note", "Middle cooking note", "Newest goal note"):
        ids.append(store.insert(
            "notes", "alpha", ("content", "tags", "created_at"),
            (content, "[]", "2026-12-11T00:00:00Z"), "note.create",
        ))

    semantic = SemanticMemory(path, FakeEmbeddings())
    first = semantic.index_project("alpha", max_documents=2)
    assert first["indexed"] == 2
    assert first["remaining"] == 1
    with semantic.connect() as db:
        indexed_ids = {
            row["record_id"] for row in db.execute(
                "SELECT record_id FROM memory_embeddings WHERE project_id='alpha'"
            )
        }
    assert indexed_ids == set(ids[1:])

    second = semantic.index_project("alpha", max_documents=2)
    assert second["indexed"] == 1
    assert second["remaining"] == 0
    with semantic.connect() as db:
        all_indexed_ids = {
            row["record_id"] for row in db.execute(
                "SELECT record_id FROM memory_embeddings WHERE project_id='alpha'"
            )
        }
    assert all_indexed_ids == set(ids)
