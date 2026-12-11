import json
from pathlib import Path

import pytest

from cie.backup import import_project_bundle
from cie.evidence import EvidenceGraph
from cie.reports import ResearchReports
from cie.storage import Store


def test_bundle_import_rolls_back_project_and_evidence_when_report_import_fails(tmp_path: Path):
    path = tmp_path / "cie.sqlite3"
    store = Store(path)
    evidence = EvidenceGraph(path)
    reports = ResearchReports(path)
    store.create_project("source", "Source project")
    source_id = store.insert(
        "sources", "source",
        ("title", "url", "publisher", "published_date", "evidence_note", "created_at"),
        ("Reference", "", "", "", "", "2026-12-11T00:00:00Z"), "source.create",
    )
    claim_id = store.insert(
        "claims", "source", ("claim", "source_ids", "created_at"),
        ("A sample claim", json.dumps([source_id]), "2026-12-11T00:00:00Z"), "claim.create",
    )
    evidence.link("source", claim_id, source_id, "supports", "primary", "Evidence note")

    payload = json.loads(store.export_project("source"))
    payload["evidence_links"] = evidence.export_links("source")
    payload["research_reports"] = [{
        "title": "Corrupt report",
        "question": "Does this import?",
        "snapshot_json": '{"format":"cie-research-report","format_version":1}',
        "content_sha256": "not-the-real-hash",
        "created_at": "2026-12-11T00:00:00Z",
    }]

    with pytest.raises(ValueError, match="hash mismatch"):
        import_project_bundle(store, evidence, reports, json.dumps(payload), "imported")

    with store.connect() as db:
        assert db.execute("SELECT 1 FROM projects WHERE id='imported'").fetchone() is None
        assert db.execute("SELECT 1 FROM notes WHERE project_id='imported'").fetchone() is None
        assert db.execute("SELECT 1 FROM claim_source_links WHERE project_id='imported'").fetchone() is None
        assert db.execute("SELECT 1 FROM research_reports WHERE project_id='imported'").fetchone() is None
