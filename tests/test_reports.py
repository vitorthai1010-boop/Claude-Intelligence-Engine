import json

import pytest

from cie.storage import Store
from cie.evidence import EvidenceGraph
from cie.provenance import SourceProvenance
from cie.reports import ResearchReports


def _setup(path):
    store = Store(path)
    store.create_project("alpha", "Alpha", "Research project")
    store.create_project("beta", "Beta")
    EvidenceGraph(path)
    SourceProvenance(path)
    reports = ResearchReports(path)
    claim_id = store.insert(
        "claims", "alpha", ("claim", "source_ids", "created_at"),
        ("The system supports exports", "[]", "2026-12-11T00:00:00+00:00"),
        "claim.create",
    )
    source_id = store.insert(
        "sources", "alpha",
        ("title", "url", "publisher", "published_date", "evidence_note", "created_at"),
        ("Product documentation", "https://example.test/docs", "Example", "2026-12-01",
         "Describes exports", "2026-12-11T00:00:00+00:00"),
        "source.create",
    )
    graph = EvidenceGraph(path)
    graph.link("alpha", claim_id, source_id, "supports", "documentation", "Section 2")
    graph.review("alpha", 1, "relevant", "Matches the claim wording.")
    return store, reports, claim_id, source_id


def _spec(claim_id):
    return json.dumps({
        "title": "Export capability review",
        "question": "Does the system support exports?",
        "objective": "Document the available evidence.",
        "methodology": "Review the registered documentation and claim-source link.",
        "claim_ids": [claim_id],
        "notes": "One documented claim was reviewed.",
        "limitations": ["Only the supplied source record was assessed."],
    })


def test_report_captures_claim_source_and_human_assessment(tmp_path):
    _, reports, claim_id, source_id = _setup(tmp_path / "cie.sqlite3")

    created = reports.create("alpha", _spec(claim_id))
    fetched = reports.get("alpha", created["report_id"])
    evidence = fetched["snapshot"]["claims"][0]["evidence"][0]

    assert evidence["source_id"] == source_id
    assert evidence["relation"] == "supports"
    assert evidence["assessment"] == "relevant"
    assert evidence["freshness_status_at_capture"] == "never_checked"
    assert fetched["integrity_ok"] is True
    assert len(fetched["content_sha256"]) == 64


def test_report_requires_same_project_claims_and_unique_ids(tmp_path):
    store, reports, claim_id, _ = _setup(tmp_path / "cie.sqlite3")
    beta_claim = store.insert(
        "claims", "beta", ("claim", "source_ids", "created_at"),
        ("Private beta claim", "[]", "2026-12-11T00:00:00+00:00"), "claim.create",
    )

    with pytest.raises(ValueError, match="Claim not found in project"):
        reports.create("alpha", json.dumps({
            "title": "Cross project", "question": "Question?", "claim_ids": [beta_claim],
        }))
    with pytest.raises(ValueError, match="Duplicate claim IDs"):
        reports.create("alpha", json.dumps({
            "title": "Duplicate", "question": "Question?", "claim_ids": [claim_id, claim_id],
        }))


def test_report_hash_verification_detects_snapshot_tampering(tmp_path):
    store, reports, claim_id, _ = _setup(tmp_path / "cie.sqlite3")
    created = reports.create("alpha", _spec(claim_id))

    with store.connect() as db:
        db.execute(
            "UPDATE research_reports SET snapshot_json=? WHERE id=?",
            ('{"format":"cie-research-report","format_version":1}', created["report_id"]),
        )

    assert reports.get("alpha", created["report_id"])["integrity_ok"] is False


def test_report_export_import_preserves_snapshot_and_hash(tmp_path):
    _, reports, claim_id, _ = _setup(tmp_path / "cie.sqlite3")
    created = reports.create("alpha", _spec(claim_id))
    exported = reports.export_reports("alpha")

    reports_path = tmp_path / "copy.sqlite3"
    copied_store = Store(reports_path)
    copied_store.create_project("copy", "Copy")
    EvidenceGraph(reports_path)
    SourceProvenance(reports_path)
    copied_reports = ResearchReports(reports_path)
    assert copied_reports.import_reports("copy", exported) == 1

    copied = copied_reports.get("copy", 1)
    assert copied["integrity_ok"] is True
    assert copied["content_sha256"] == created["content_sha256"]
    assert copied["snapshot"]["question"] == "Does the system support exports?"


def test_report_list_is_project_scoped_and_limits_results(tmp_path):
    _, reports, claim_id, _ = _setup(tmp_path / "cie.sqlite3")
    reports.create("alpha", _spec(claim_id))

    assert reports.list("alpha")["returned"] == 1
    assert reports.list("beta")["returned"] == 0
    with pytest.raises(ValueError, match="not found in project"):
        reports.get("beta", 1)


def test_import_rejects_report_hash_mismatch(tmp_path):
    _, reports, claim_id, _ = _setup(tmp_path / "cie.sqlite3")
    reports.create("alpha", _spec(claim_id))
    exported = reports.export_reports("alpha")
    exported[0]["snapshot_json"] = '{"format":"cie-research-report","format_version":1}'

    other_path = tmp_path / "other.sqlite3"
    store = Store(other_path)
    store.create_project("copy", "Copy")
    EvidenceGraph(other_path)
    SourceProvenance(other_path)
    other = ResearchReports(other_path)

    with pytest.raises(ValueError, match="hash mismatch"):
        other.import_reports("copy", exported)
