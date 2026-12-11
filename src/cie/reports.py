"""Immutable, hash-addressed snapshots of project research."""
import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


def _now():
    return datetime.now(timezone.utc).isoformat()


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


class ResearchReports:
    def __init__(self, database_path):
        self.path = Path(database_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS research_reports (
                    id INTEGER PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    question TEXT NOT NULL,
                    snapshot_json TEXT NOT NULL,
                    content_sha256 TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
                )
            """)
            db.execute("""CREATE INDEX IF NOT EXISTS idx_research_reports_project
                          ON research_reports(project_id, created_at, id)""")

    def connect(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db

    @staticmethod
    def _validate_text(value, name, required=False, maximum=20000):
        if not isinstance(value, str) or (required and not value.strip()) or len(value) > maximum:
            raise ValueError(f"Invalid report {name}")
        return value.strip()

    @staticmethod
    def render_markdown(snapshot):
        lines = [
            f"# {snapshot['title']}", "",
            f"**Research question:** {snapshot['question']}", "",
            f"**Project:** {snapshot['project']['name']} ({snapshot['project']['id']})", "",
            f"**Captured:** {snapshot['captured_at']}", "",
        ]
        if snapshot.get("objective"):
            lines.extend(["## Objective", "", snapshot["objective"], ""])
        if snapshot.get("methodology"):
            lines.extend(["## Methodology", "", snapshot["methodology"], ""])
        lines.extend(["## Claims and evidence", ""])
        if not snapshot.get("claims"):
            lines.append("No claim records were attached to this report.")
        for entry in snapshot.get("claims", []):
            claim = entry["claim"]
            lines.extend([f"### Claim {claim['id']}", "", claim["claim"], ""])
            if not entry.get("evidence"):
                lines.extend(["No linked source evidence was captured.", ""])
            for evidence in entry.get("evidence", []):
                lines.extend([
                    f"- **Source:** {evidence['source_title']} (ID {evidence['source_id']})",
                    f"  - Relation: {evidence['relation']}; type: {evidence['evidence_type']}; assessment: {evidence['assessment']}",
                    f"  - Freshness at capture: {evidence['freshness_status_at_capture']}",
                ])
                if evidence.get("url"):
                    lines.append(f"  - URL: {evidence['url']}")
                if evidence.get("note"):
                    lines.append(f"  - Evidence note: {evidence['note']}")
            lines.append("")
        if snapshot.get("notes"):
            lines.extend(["## Research notes", "", snapshot["notes"], ""])
        if snapshot.get("limitations"):
            lines.extend(["## Limitations", ""])
            lines.extend(f"- {item}" for item in snapshot["limitations"])
            lines.append("")
        lines.extend(["## Interpretation boundary", "", snapshot["interpretation_policy"], ""])
        return "\n".join(lines)

    def create(self, project_id, specification_json):
        try:
            spec = json.loads(specification_json)
        except (TypeError, json.JSONDecodeError) as exc:
            raise ValueError("Invalid report specification JSON") from exc
        if not isinstance(spec, dict):
            raise ValueError("Report specification must be a JSON object")
        title = self._validate_text(spec.get("title"), "title", True, 300)
        question = self._validate_text(spec.get("question"), "question", True, 5000)
        objective = self._validate_text(spec.get("objective", ""), "objective")
        methodology = self._validate_text(spec.get("methodology", ""), "methodology")
        notes = self._validate_text(spec.get("notes", ""), "notes")
        limitations = spec.get("limitations", [])
        if not isinstance(limitations, list) or len(limitations) > 100 or not all(
            isinstance(item, str) and len(item) <= 2000 for item in limitations
        ):
            raise ValueError("Report limitations must be an array of text")
        claim_ids = spec.get("claim_ids", [])
        if not isinstance(claim_ids, list) or len(claim_ids) > 500 or not all(
            type(item) is int and item > 0 for item in claim_ids
        ):
            raise ValueError("claim_ids must be an array of positive integers")
        if len(set(claim_ids)) != len(claim_ids):
            raise ValueError("Duplicate claim IDs are not allowed")

        captured_at = _now()
        captured_dt = datetime.fromisoformat(captured_at)
        with self.connect() as db:
            project = db.execute("SELECT id,name,description FROM projects WHERE id=?",
                                 (project_id,)).fetchone()
            if project is None:
                raise ValueError("Unknown project")
            claims = []
            for claim_id in claim_ids:
                claim = db.execute(
                    "SELECT id,claim,created_at FROM claims WHERE id=? AND project_id=?",
                    (claim_id, project_id),
                ).fetchone()
                if claim is None:
                    raise ValueError("Claim not found in project")
                evidence_rows = db.execute(
                    """SELECT l.id AS link_id,l.relation,l.evidence_type,l.assessment,
                              l.note,l.review_note,l.created_at AS linked_at,l.reviewed_at,
                              s.id AS source_id,s.title AS source_title,s.url,s.publisher,
                              s.published_date,s.evidence_note,s.created_at AS source_recorded_at,
                              s.last_checked_at,s.freshness_days,s.metadata_updated_at
                       FROM claim_source_links l
                       JOIN sources s ON s.id=l.source_id AND s.project_id=l.project_id
                       WHERE l.project_id=? AND l.claim_id=?
                       ORDER BY l.id""",
                    (project_id, claim_id),
                ).fetchall()
                evidence = []
                for row in evidence_rows:
                    item = dict(row)
                    checked = item.get("last_checked_at")
                    interval = item.get("freshness_days") or 90
                    if not checked:
                        freshness = "never_checked"
                    else:
                        try:
                            checked_dt = datetime.fromisoformat(checked)
                            if checked_dt.tzinfo is None:
                                checked_dt = checked_dt.replace(tzinfo=timezone.utc)
                            age = (captured_dt - checked_dt).total_seconds() / 86400
                            freshness = "stale" if age > interval else "fresh"
                        except (TypeError, ValueError):
                            freshness = "invalid_check_date"
                    item["freshness_status_at_capture"] = freshness
                    evidence.append(item)
                claims.append({"claim": dict(claim), "evidence": evidence})

            snapshot = {
                "format": "cie-research-report",
                "format_version": 1,
                "project": dict(project),
                "captured_at": captured_at,
                "title": title,
                "question": question,
                "objective": objective,
                "methodology": methodology,
                "claims": claims,
                "notes": notes,
                "limitations": [item.strip() for item in limitations],
                "interpretation_policy": (
                    "This is a snapshot of records and human assessments at capture time. "
                    "Evidence links and assessments do not prove claims. Freshness labels "
                    "reflect recorded human checks, not automatic URL validation. "
                    "No conclusions or confidence scores are inferred by CIE."
                ),
            }
            snapshot_json = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, indent=2)
            digest = hashlib.sha256(_canonical(snapshot).encode("utf-8")).hexdigest()
            created_at = snapshot["captured_at"]
            cur = db.execute(
                """INSERT INTO research_reports
                   (project_id,title,question,snapshot_json,content_sha256,created_at)
                   VALUES(?,?,?,?,?,?)""",
                (project_id, title, question, snapshot_json, digest, created_at),
            )
            db.execute(
                "INSERT INTO audit_events(action,project_id,details,created_at) VALUES(?,?,?,?)",
                ("research_report.create", project_id,
                 json.dumps({"report_id": cur.lastrowid, "sha256": digest}), created_at),
            )
            return {"report_id": cur.lastrowid, "project_id": project_id,
                    "content_sha256": digest, "snapshot": snapshot, "markdown": self.render_markdown(snapshot)}

    def get(self, project_id, report_id):
        with self.connect() as db:
            row = db.execute(
                "SELECT * FROM research_reports WHERE id=? AND project_id=?",
                (report_id, project_id),
            ).fetchone()
            if row is None:
                raise ValueError("Research report not found in project")
            snapshot = json.loads(row["snapshot_json"])
            actual = hashlib.sha256(_canonical(snapshot).encode("utf-8")).hexdigest()
            return {"report_id": row["id"], "project_id": project_id, "title": row["title"],
                    "question": row["question"], "created_at": row["created_at"],
                    "content_sha256": row["content_sha256"], "integrity_ok": actual == row["content_sha256"],
                    "snapshot": snapshot}

    def list(self, project_id, limit=50):
        limit = max(1, min(int(limit), 200))
        with self.connect() as db:
            if db.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone() is None:
                raise ValueError("Unknown project")
            rows = db.execute(
                """SELECT id,title,question,content_sha256,created_at FROM research_reports
                   WHERE project_id=? ORDER BY id DESC LIMIT ?""",
                (project_id, limit),
            ).fetchall()
            return {"project_id": project_id, "reports": [dict(row) for row in rows],
                    "returned": len(rows)}

    def export_reports(self, project_id):
        with self.connect() as db:
            if db.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone() is None:
                raise ValueError("Unknown project")
            return [dict(row) for row in db.execute(
                """SELECT title,question,snapshot_json,content_sha256,created_at
                   FROM research_reports WHERE project_id=? ORDER BY id""",
                (project_id,),
            )]

    def import_reports(self, project_id, reports):
        if not isinstance(reports, list) or not all(isinstance(row, dict) for row in reports):
            raise ValueError("Backup research_reports must be an array")
        imported = 0
        with self.connect() as db:
            if db.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone() is None:
                raise ValueError("Unknown project")
            for row in reports:
                snapshot_json = row.get("snapshot_json")
                try:
                    snapshot = json.loads(snapshot_json)
                except (TypeError, json.JSONDecodeError) as exc:
                    raise ValueError("Backup contains invalid research report JSON") from exc
                digest = hashlib.sha256(_canonical(snapshot).encode("utf-8")).hexdigest()
                if digest != row.get("content_sha256"):
                    raise ValueError("Backup research report hash mismatch")
                if snapshot.get("format") != "cie-research-report" or snapshot.get("format_version") != 1:
                    raise ValueError("Unsupported research report format")
                db.execute(
                    """INSERT INTO research_reports
                       (project_id,title,question,snapshot_json,content_sha256,created_at)
                       VALUES(?,?,?,?,?,?)""",
                    (project_id, row.get("title"), row.get("question"), snapshot_json,
                     digest, row.get("created_at") or _now()),
                )
                imported += 1
        return imported
