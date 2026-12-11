import pytest

from cie.storage import Store
from cie.evidence import EvidenceGraph


def _setup(path):
    store = Store(path)
    store.create_project("alpha", "Alpha")
    store.create_project("beta", "Beta")
    claim_id = store.insert(
        "claims", "alpha", ("claim", "source_ids", "created_at"),
        ("The API supports feature X", "[]", "2026-12-11T00:00:00+00:00"),
        "claim.create",
    )
    source_id = store.insert(
        "sources", "alpha",
        ("title", "url", "publisher", "published_date", "evidence_note", "created_at"),
        ("Official API docs", "https://example.test/docs", "Example", "2026-12-01",
         "Documents feature X", "2026-12-11T00:00:00+00:00"),
        "source.create",
    )
    return store, EvidenceGraph(path), claim_id, source_id


def test_links_claim_to_source_and_returns_provenance(tmp_path):
    _, graph, claim_id, source_id = _setup(tmp_path / "cie.sqlite3")

    result = graph.link("alpha", claim_id, source_id, "supports", "documentation", "Section 4")
    evidence = graph.get_claim_evidence("alpha", claim_id)

    assert result["created"] is True
    assert evidence["claim"]["claim"] == "The API supports feature X"
    assert evidence["evidence"][0]["source_id"] == source_id
    assert evidence["evidence"][0]["relation"] == "supports"
    assert evidence["evidence"][0]["url"] == "https://example.test/docs"


def test_link_creation_is_idempotent_and_review_is_audited(tmp_path):
    store, graph, claim_id, source_id = _setup(tmp_path / "cie.sqlite3")

    first = graph.link("alpha", claim_id, source_id, "contextualizes")
    second = graph.link("alpha", claim_id, source_id, "contextualizes")
    reviewed = graph.review("alpha", first["link"]["id"], "relevant", "Relevant section.")

    assert first["created"] is True
    assert second["created"] is False
    assert reviewed["reviewed"] is True
    with store.connect() as db:
        actions = [row["action"] for row in db.execute(
            "SELECT action FROM audit_events WHERE project_id='alpha' ORDER BY id"
        )]
    assert "evidence.link" in actions
    assert "evidence.review" in actions


def test_rejects_cross_project_records_and_unknown_relation(tmp_path):
    store, graph, claim_id, source_id = _setup(tmp_path / "cie.sqlite3")
    beta_source = store.insert(
        "sources", "beta",
        ("title", "url", "publisher", "published_date", "evidence_note", "created_at"),
        ("Other source", "", "", "", "", "2026-12-11T00:00:00+00:00"),
        "source.create",
    )

    with pytest.raises(ValueError, match="not found in project"):
        graph.link("alpha", claim_id, beta_source)
    with pytest.raises(ValueError, match="Invalid evidence relation"):
        graph.link("alpha", claim_id, source_id, "proves")


def test_review_and_graph_are_project_scoped(tmp_path):
    _, graph, claim_id, source_id = _setup(tmp_path / "cie.sqlite3")
    link = graph.link("alpha", claim_id, source_id)["link"]

    with pytest.raises(ValueError, match="not found in project"):
        graph.review("beta", link["id"], "relevant")
    with pytest.raises(ValueError, match="not found in project"):
        graph.get_claim_evidence("beta", claim_id)
    assert graph.get_project_graph("alpha")["returned"] == 1
    assert graph.get_project_graph("beta")["returned"] == 0


def test_invalid_assessment_is_rejected(tmp_path):
    _, graph, claim_id, source_id = _setup(tmp_path / "cie.sqlite3")
    link = graph.link("alpha", claim_id, source_id)["link"]

    with pytest.raises(ValueError, match="Assessment must be"):
        graph.review("alpha", link["id"], "true")

def test_evidence_links_export_and_import_with_remapped_ids(tmp_path):
    store, graph, claim_id, source_id = _setup(tmp_path / "cie.sqlite3")
    link = graph.link("alpha", claim_id, source_id, "supports", "documentation", "Original link note")["link"]
    graph.review("alpha", link["id"], "relevant", "Human reviewed.")

    exported = graph.export_links("alpha")
    store.create_project("copy", "Copy")
    copied_claim = store.insert(
        "claims", "copy", ("claim", "source_ids", "created_at"),
        ("Copied claim", "[]", "2026-12-11T00:00:00+00:00"), "claim.create",
    )
    copied_source = store.insert(
        "sources", "copy",
        ("title", "url", "publisher", "published_date", "evidence_note", "created_at"),
        ("Copied source", "", "", "", "", "2026-12-11T00:00:00+00:00"), "source.create",
    )
    count = graph.import_links("copy", exported, {
        "claim": {claim_id: copied_claim}, "source": {source_id: copied_source},
    })
    restored = graph.get_claim_evidence("copy", copied_claim)["evidence"][0]

    assert count == 1
    assert restored["relation"] == "supports"
    assert restored["link_note"] == "Original link note"
    assert restored["review_note"] == "Human reviewed."
    assert restored["assessment"] == "relevant"
