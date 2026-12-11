from pathlib import Path

import pytest

from cie.storage import Store


def add_decision(store: Store, project_id: str, decision: str) -> int:
    return store.insert(
        "decisions", project_id, ("decision", "rationale", "created_at"),
        (decision, "Recorded project decision", "2026-12-11T00:00:00+00:00"),
        "decision.create",
    )


def test_linked_context_returns_related_record_and_relation(tmp_path: Path):
    store = Store(tmp_path / "cie.sqlite3")
    store.create_project("alpha", "Alpha")
    old_id = add_decision(store, "alpha", "Use legacy retrieval")
    new_id = add_decision(store, "alpha", "Use contextual retrieval")

    result = store.link_memory(
        "alpha", "decision", new_id, "supersedes", "decision", old_id
    )
    assert result == {"created": True}

    context = store.get_memory_context("alpha", "decision", new_id)
    assert context["record"]["id"] == new_id
    assert len(context["relations"]) == 1
    assert context["relations"][0]["relation"]["relation"] == "supersedes"
    assert context["relations"][0]["record"]["record_id"] == old_id


def test_search_hides_superseded_record_but_keeps_replacement(tmp_path: Path):
    store = Store(tmp_path / "cie.sqlite3")
    store.create_project("alpha", "Alpha")
    old_id = add_decision(store, "alpha", "Choose legacy retrieval architecture")
    new_id = add_decision(store, "alpha", "Choose contextual retrieval architecture")
    store.link_memory(
        "alpha", "decision", new_id, "supersedes", "decision", old_id
    )

    results = store.search_memory("alpha", "retrieval architecture")
    ids = {item["record_id"] for item in results}
    assert new_id in ids
    assert old_id not in ids

    history = store.get_memory_context("alpha", "decision", old_id)
    assert history["relations"][0]["relation"]["relation"] == "supersedes"


def test_links_cannot_cross_project_boundaries(tmp_path: Path):
    store = Store(tmp_path / "cie.sqlite3")
    store.create_project("alpha", "Alpha")
    store.create_project("beta", "Beta")
    alpha_id = add_decision(store, "alpha", "Alpha decision")
    beta_id = add_decision(store, "beta", "Beta decision")

    with pytest.raises(ValueError, match="not found in project"):
        store.link_memory(
            "alpha", "decision", alpha_id, "relates_to", "decision", beta_id
        )


def test_invalid_relationship_and_self_link_are_rejected(tmp_path: Path):
    store = Store(tmp_path / "cie.sqlite3")
    store.create_project("alpha", "Alpha")
    decision_id = add_decision(store, "alpha", "One decision")

    with pytest.raises(ValueError, match="Unsupported memory relation"):
        store.link_memory(
            "alpha", "decision", decision_id, "contradicts", "decision", decision_id + 1
        )
    with pytest.raises(ValueError, match="cannot link to itself"):
        store.link_memory(
            "alpha", "decision", decision_id, "relates_to", "decision", decision_id
        )
