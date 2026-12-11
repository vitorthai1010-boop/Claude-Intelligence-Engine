"""Source metadata versioning and human-recorded freshness checks."""
import json
import sqlite3
from datetime import datetime, timezone, date
from pathlib import Path


def _now():
    return datetime.now(timezone.utc)


def _iso():
    return _now().isoformat()


class SourceProvenance:
    METADATA_FIELDS = {"title", "url", "publisher", "published_date", "evidence_note"}
    CHECK_OUTCOMES = {"reviewed_current", "updated", "unavailable", "needs_follow_up"}

    def __init__(self, database_path):
        self.path = Path(database_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            columns = {row["name"] for row in db.execute("PRAGMA table_info(sources)")}
            if "last_checked_at" not in columns:
                db.execute("ALTER TABLE sources ADD COLUMN last_checked_at TEXT")
            if "freshness_days" not in columns:
                db.execute("ALTER TABLE sources ADD COLUMN freshness_days INTEGER NOT NULL DEFAULT 90")
            if "metadata_updated_at" not in columns:
                db.execute("ALTER TABLE sources ADD COLUMN metadata_updated_at TEXT")
            db.execute("""
                CREATE TABLE IF NOT EXISTS source_history (
                    id INTEGER PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    source_id INTEGER NOT NULL,
                    event_type TEXT NOT NULL,
                    snapshot_json TEXT NOT NULL,
                    note TEXT NOT NULL DEFAULT '',
                    recorded_at TEXT NOT NULL,
                    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
                )
            """)
            db.execute("""CREATE INDEX IF NOT EXISTS idx_source_history
                          ON source_history(project_id,source_id,recorded_at,id)""")

    def connect(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db

    @staticmethod
    def _require_source(db, project_id, source_id):
        row = db.execute(
            "SELECT * FROM sources WHERE id=? AND project_id=?",
            (source_id, project_id),
        ).fetchone()
        if row is None:
            raise ValueError("Source not found in project")
        return dict(row)

    @staticmethod
    def _snapshot(source):
        return {key: source.get(key) for key in (
            "id", "project_id", "title", "url", "publisher", "published_date",
            "evidence_note", "created_at", "last_checked_at", "freshness_days",
            "metadata_updated_at",
        )}

    def update_metadata(self, project_id, source_id, metadata_json):
        changes = json.loads(metadata_json)
        if not isinstance(changes, dict) or not changes:
            raise ValueError("Metadata must be a non-empty JSON object")
        unknown = set(changes) - self.METADATA_FIELDS - {"freshness_days"}
        if unknown:
            raise ValueError("Unsupported source metadata fields: " + ", ".join(sorted(unknown)))
        if any(not isinstance(value, str) for key, value in changes.items()
               if key in self.METADATA_FIELDS):
            raise ValueError("Source metadata values must be text")
        if "freshness_days" in changes and (
            type(changes["freshness_days"]) is not int or
            not 1 <= changes["freshness_days"] <= 3650
        ):
            raise ValueError("freshness_days must be an integer from 1 to 3650")
        with self.connect() as db:
            source = self._require_source(db, project_id, source_id)
            before = self._snapshot(source)
            assignments = ", ".join(f"{key}=?" for key in changes)
            values = list(changes.values())
            db.execute(
                f"UPDATE sources SET {assignments},metadata_updated_at=? WHERE id=? AND project_id=?",
                (*values, _iso(), source_id, project_id),
            )
            updated = self._require_source(db, project_id, source_id)
            db.execute(
                """INSERT INTO source_history
                   (project_id,source_id,event_type,snapshot_json,note,recorded_at)
                   VALUES(?,?,?,?,?,?)""",
                (project_id, source_id, "metadata_updated", json.dumps({
                    "before": before, "after": self._snapshot(updated),
                }, ensure_ascii=False), "Source metadata updated", _iso()),
            )
            db.execute(
                "INSERT INTO audit_events(action,project_id,details,created_at) VALUES(?,?,?,?)",
                ("source.metadata_update", project_id, json.dumps({
                    "source_id": source_id, "fields": sorted(changes),
                }), _iso()),
            )
            return {"source": updated, "history_recorded": True}

    def mark_checked(self, project_id, source_id, outcome, note="", freshness_days=None):
        if outcome not in self.CHECK_OUTCOMES:
            raise ValueError("Invalid check outcome")
        if not isinstance(note, str):
            raise ValueError("Check note must be text")
        if freshness_days is not None and (
            type(freshness_days) is not int or not 1 <= freshness_days <= 3650
        ):
            raise ValueError("freshness_days must be an integer from 1 to 3650")
        now = _iso()
        with self.connect() as db:
            source = self._require_source(db, project_id, source_id)
            before = self._snapshot(source)
            if freshness_days is None:
                db.execute(
                    "UPDATE sources SET last_checked_at=? WHERE id=? AND project_id=?",
                    (now, source_id, project_id),
                )
            else:
                db.execute(
                    "UPDATE sources SET last_checked_at=?,freshness_days=? WHERE id=? AND project_id=?",
                    (now, freshness_days, source_id, project_id),
                )
            updated = self._require_source(db, project_id, source_id)
            db.execute(
                """INSERT INTO source_history
                   (project_id,source_id,event_type,snapshot_json,note,recorded_at)
                   VALUES(?,?,?,?,?,?)""",
                (project_id, source_id, "freshness_check", json.dumps({
                    "before": before, "after": self._snapshot(updated),
                    "outcome": outcome,
                }, ensure_ascii=False), note, now),
            )
            db.execute(
                "INSERT INTO audit_events(action,project_id,details,created_at) VALUES(?,?,?,?)",
                ("source.checked", project_id, json.dumps({
                    "source_id": source_id, "outcome": outcome,
                    "freshness_days": updated["freshness_days"],
                }), now),
            )
            return self._freshness_item(updated, now, outcome)

    @staticmethod
    def _freshness_item(source, now=None, last_outcome=None):
        now_dt = _now() if now is None else datetime.fromisoformat(now)
        checked = source.get("last_checked_at")
        if not checked:
            status, age = "never_checked", None
        else:
            try:
                checked_dt = datetime.fromisoformat(checked)
                if checked_dt.tzinfo is None:
                    checked_dt = checked_dt.replace(tzinfo=timezone.utc)
                age = max(0, (now_dt - checked_dt).total_seconds() / 86400)
                status = "stale" if age > source["freshness_days"] else "fresh"
            except (TypeError, ValueError):
                status, age = "invalid_check_date", None
        result = dict(source)
        result.update({"freshness_status": status, "days_since_check": round(age, 2) if age is not None else None})
        if last_outcome is not None:
            result["last_check_outcome"] = last_outcome
        return result

    def list_freshness(self, project_id, status="all"):
        allowed = {"all", "fresh", "stale", "never_checked", "invalid_check_date"}
        if status not in allowed:
            raise ValueError("Invalid freshness status")
        with self.connect() as db:
            if db.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone() is None:
                raise ValueError("Unknown project")
            sources = [dict(row) for row in db.execute(
                "SELECT * FROM sources WHERE project_id=? ORDER BY id", (project_id,)
            )]
            now = _iso()
            results = [self._freshness_item(source, now) for source in sources]
            if status != "all":
                results = [item for item in results if item["freshness_status"] == status]
            counts = {key: sum(item["freshness_status"] == key for item in results)
                      for key in ("fresh", "stale", "never_checked", "invalid_check_date")}
            return {"project_id": project_id, "sources": results, "counts": counts,
                    "policy": "Freshness is based on human-recorded last_checked_at and each source's configured freshness_days. It does not mean the URL was automatically fetched or authenticated."}

    def history(self, project_id, source_id, limit=50):
        limit = max(1, min(int(limit), 200))
        with self.connect() as db:
            self._require_source(db, project_id, source_id)
            rows = db.execute(
                """SELECT id,event_type,snapshot_json,note,recorded_at FROM source_history
                   WHERE project_id=? AND source_id=? ORDER BY id DESC LIMIT ?""",
                (project_id, source_id, limit),
            ).fetchall()
            return {"project_id": project_id, "source_id": source_id,
                    "history": [{**dict(row), "snapshot": json.loads(row["snapshot_json"])}
                                for row in rows], "returned": len(rows)}

    def delete_history(self, project_id, source_id):
        with self.connect() as db:
            cur = db.execute(
                "DELETE FROM source_history WHERE project_id=? AND source_id=?",
                (project_id, source_id),
            )
            return cur.rowcount
