import json
from datetime import datetime, timedelta, timezone

import pytest

from cie.storage import Store
from cie.provenance import SourceProvenance


def _setup(path):
    store = Store(path)
    store.create_project("alpha", "Alpha")
    store.create_project("beta", "Beta")
    source_id = store.insert(
        "sources", "alpha",
        ("title", "url", "publisher", "published_date", "evidence_note", "created_at"),
        ("API docs", "https://example.test/docs", "Example", "2026-01-01",
         "Initial note", datetime.now(timezone.utc).isoformat()),
        "source.create",
    )
    return store, SourceProvenance(path), source_id


def test_new_sources_are_flagged_never_checked(tmp_path):
    _, provenance, source_id = _setup(tmp_path / "cie.sqlite3")

    result = provenance.list_freshness("alpha")

    assert result["counts"]["never_checked"] == 1
    assert result["sources"][0]["freshness_status"] == "never_checked"
    assert result["sources"][0]["last_checked_at"] is None


def test_mark_checked_records_human_review_and_freshness(tmp_path):
    store, provenance, source_id = _setup(tmp_path / "cie.sqlite3")

    result = provenance.mark_checked("alpha", source_id, "reviewed_current", "Reviewed manually.", 30)
    history = provenance.history("alpha", source_id)

    assert result["freshness_status"] == "fresh"
    assert result["last_check_outcome"] == "reviewed_current"
    assert history["returned"] == 1
    assert history["history"][0]["event_type"] == "freshness_check"
    with store.connect() as db:
        event = db.execute(
            "SELECT action FROM audit_events WHERE project_id='alpha' ORDER BY id DESC LIMIT 1"
        ).fetchone()
    assert event["action"] == "source.checked"


def test_old_human_check_is_stale_and_can_be_filtered(tmp_path):
    store, provenance, source_id = _setup(tmp_path / "cie.sqlite3")
    old = (datetime.now(timezone.utc) - timedelta(days=120)).isoformat()
    with store.connect() as db:
        db.execute(
            "UPDATE sources SET last_checked_at=?,freshness_days=30 WHERE id=?",
            (old, source_id),
        )

    result = provenance.list_freshness("alpha", "stale")

    assert result["counts"]["stale"] == 1
    assert result["sources"][0]["freshness_status"] == "stale"
    assert result["sources"][0]["days_since_check"] >= 119


def test_metadata_updates_keep_before_and_after_snapshots(tmp_path):
    store, provenance, source_id = _setup(tmp_path / "cie.sqlite3")

    updated = provenance.update_metadata("alpha", source_id, json.dumps({
        "title": "Updated API docs", "publisher": "Official Example", "freshness_days": 45,
    }))
    history = provenance.history("alpha", source_id)

    assert updated["source"]["title"] == "Updated API docs"
    assert updated["source"]["freshness_days"] == 45
    assert history["history"][0]["snapshot"]["before"]["title"] == "API docs"
    assert history["history"][0]["snapshot"]["after"]["title"] == "Updated API docs"
    with store.connect() as db:
        event = db.execute(
            "SELECT action FROM audit_events WHERE project_id='alpha' ORDER BY id DESC LIMIT 1"
        ).fetchone()
    assert event["action"] == "source.metadata_update"


def test_rejects_invalid_metadata_and_cross_project_access(tmp_path):
    _, provenance, source_id = _setup(tmp_path / "cie.sqlite3")

    with pytest.raises(ValueError, match="not found in project"):
        provenance.history("beta", source_id)
    with pytest.raises(ValueError, match="Unsupported source metadata"):
        provenance.update_metadata("alpha", source_id, '{"is_true": true}')
    with pytest.raises(ValueError, match="freshness_days"):
        provenance.mark_checked("alpha", source_id, "reviewed_current", freshness_days=0)


def test_invalid_check_outcome_is_rejected(tmp_path):
    _, provenance, source_id = _setup(tmp_path / "cie.sqlite3")

    with pytest.raises(ValueError, match="Invalid check outcome"):
        provenance.mark_checked("alpha", source_id, "verified_forever")
