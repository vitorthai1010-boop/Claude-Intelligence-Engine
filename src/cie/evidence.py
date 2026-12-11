"""Project-scoped claim-to-source evidence graph with human-reviewed assessments."""
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


def _stamp():
    return datetime.now(timezone.utc).isoformat()


class EvidenceGraph:
    RELATIONS = {"supports", "contradicts", "contextualizes", "mentions"}
    EVIDENCE_TYPES = {"primary", "secondary", "dataset", "documentation", "other"}
    ASSESSMENTS = {"unreviewed", "relevant", "insufficient", "not_relevant"}

    def __init__(self, database_path):
        self.path = Path(database_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS claim_source_links (
                    id INTEGER PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    claim_id INTEGER NOT NULL,
                    source_id INTEGER NOT NULL,
                    relation TEXT NOT NULL,
                    evidence_type TEXT NOT NULL DEFAULT 'other',
                    assessment TEXT NOT NULL DEFAULT 'unreviewed',
                    note TEXT NOT NULL DEFAULT '',
                    review_note TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    reviewed_at TEXT,
                    UNIQUE(project_id, claim_id, source_id),
                    CHECK(relation IN ('supports','contradicts','contextualizes','mentions')),
                    CHECK(evidence_type IN ('primary','secondary','dataset','documentation','other')),
                    CHECK(assessment IN ('unreviewed','relevant','insufficient','not_relevant')),
                    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
                )
            """)
            columns = {row["name"] for row in db.execute("PRAGMA table_info(claim_source_links)")}
            if "review_note" not in columns:
                db.execute("ALTER TABLE claim_source_links ADD COLUMN review_note TEXT NOT NULL DEFAULT ''")
            db.execute("""CREATE INDEX IF NOT EXISTS idx_claim_source_project
                          ON claim_source_links(project_id, claim_id, source_id)""")

    def connect(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db

    @staticmethod
    def _require_record(db, table, record_id, project_id, label):
        row = db.execute(
            f"SELECT id FROM {table} WHERE id=? AND project_id=?",
            (record_id, project_id),
        ).fetchone()
        if row is None:
            raise ValueError(f"{label} not found in project")

    def validate_source_ids(self, project_id, source_ids):
        if not isinstance(source_ids, list) or not all(type(x) is int and x > 0 for x in source_ids):
            raise ValueError("Expected JSON positive integer array")
        if len(set(source_ids)) != len(source_ids):
            raise ValueError("Duplicate source IDs are not allowed")
        with self.connect() as db:
            if db.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone() is None:
                raise ValueError("Unknown project")
            for source_id in source_ids:
                self._require_record(db, "sources", source_id, project_id, "Source")
        return True

    def link(self, project_id, claim_id, source_id, relation="contextualizes",
             evidence_type="other", note=""):
        if relation not in self.RELATIONS:
            raise ValueError("Invalid evidence relation")
        if evidence_type not in self.EVIDENCE_TYPES:
            raise ValueError("Invalid evidence type")
        if not isinstance(note, str):
            raise ValueError("Evidence note must be text")
        with self.connect() as db:
            if db.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone() is None:
                raise ValueError("Unknown project")
            self._require_record(db, "claims", claim_id, project_id, "Claim")
            self._require_record(db, "sources", source_id, project_id, "Source")
            cur = db.execute(
                """INSERT OR IGNORE INTO claim_source_links
                   (project_id,claim_id,source_id,relation,evidence_type,note,created_at)
                   VALUES(?,?,?,?,?,?,?)""",
                (project_id, claim_id, source_id, relation, evidence_type, note, _stamp()),
            )
            if cur.rowcount:
                db.execute(
                    "INSERT INTO audit_events(action,project_id,details,created_at) VALUES(?,?,?,?)",
                    ("evidence.link", project_id, json.dumps({
                        "claim_id": claim_id, "source_id": source_id,
                        "relation": relation, "evidence_type": evidence_type,
                    }), _stamp()),
                )
            row = db.execute(
                """SELECT * FROM claim_source_links
                   WHERE project_id=? AND claim_id=? AND source_id=?""",
                (project_id, claim_id, source_id),
            ).fetchone()
            return {"created": cur.rowcount > 0, "link": dict(row)}

    def review(self, project_id, link_id, assessment, note=""):
        if assessment not in self.ASSESSMENTS - {"unreviewed"}:
            raise ValueError("Assessment must be relevant, insufficient or not_relevant")
        if not isinstance(note, str):
            raise ValueError("Review note must be text")
        with self.connect() as db:
            if db.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone() is None:
                raise ValueError("Unknown project")
            cur = db.execute(
                """UPDATE claim_source_links
                   SET assessment=?,review_note=?,reviewed_at=?
                   WHERE id=? AND project_id=?""",
                (assessment, note, _stamp(), link_id, project_id),
            )
            if not cur.rowcount:
                raise ValueError("Evidence link not found in project")
            db.execute(
                "INSERT INTO audit_events(action,project_id,details,created_at) VALUES(?,?,?,?)",
                ("evidence.review", project_id, json.dumps({
                    "link_id": link_id, "assessment": assessment,
                }), _stamp()),
            )
            return {"link_id": link_id, "assessment": assessment, "reviewed": True}

    def export_links(self, project_id):
        with self.connect() as db:
            if db.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone() is None:
                raise ValueError("Unknown project")
            return [dict(row) for row in db.execute(
                """SELECT claim_id,source_id,relation,evidence_type,assessment,note,review_note,
                          created_at,reviewed_at
                   FROM claim_source_links WHERE project_id=? ORDER BY id""",
                (project_id,),
            )]

    def import_links(self, project_id, links, id_maps):
        if not isinstance(links, list):
            raise ValueError("Evidence links must be an array")
        source_map = id_maps.get("source", {})
        claim_map = id_maps.get("claim", {})
        imported = 0
        with self.connect() as db:
            if db.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone() is None:
                raise ValueError("Unknown project")
            for item in links:
                old_claim, old_source = item.get("claim_id"), item.get("source_id")
                if old_claim not in claim_map or old_source not in source_map:
                    raise ValueError("Evidence link references a missing backup record")
                relation = item.get("relation")
                evidence_type = item.get("evidence_type", "other")
                assessment = item.get("assessment", "unreviewed")
                if relation not in self.RELATIONS or evidence_type not in self.EVIDENCE_TYPES:
                    raise ValueError("Backup contains invalid evidence metadata")
                if assessment not in self.ASSESSMENTS:
                    raise ValueError("Backup contains invalid evidence assessment")
                db.execute(
                    """INSERT INTO claim_source_links
                       (project_id,claim_id,source_id,relation,evidence_type,assessment,
                        note,review_note,created_at,reviewed_at) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                    (project_id, claim_map[old_claim], source_map[old_source], relation,
                     evidence_type, assessment, item.get("note", ""), item.get("review_note", ""),
                     item.get("created_at") or _stamp(), item.get("reviewed_at")),
                )
                imported += 1
        return imported

    def delete_record_links(self, project_id, record_type, record_id):
        if record_type not in {"claim", "source"}:
            return 0
        column = "claim_id" if record_type == "claim" else "source_id"
        with self.connect() as db:
            cur = db.execute(
                f"DELETE FROM claim_source_links WHERE project_id=? AND {column}=?",
                (project_id, record_id),
            )
            return cur.rowcount

    def get_claim_evidence(self, project_id, claim_id):
        with self.connect() as db:
            if db.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone() is None:
                raise ValueError("Unknown project")
            self._require_record(db, "claims", claim_id, project_id, "Claim")
            claim = dict(db.execute(
                "SELECT id,claim,created_at FROM claims WHERE id=? AND project_id=?",
                (claim_id, project_id),
            ).fetchone())
            rows = db.execute(
                """SELECT l.id AS link_id,l.relation,l.evidence_type,l.assessment,
                          l.note AS link_note,l.review_note,l.created_at AS linked_at,l.reviewed_at,
                          s.id AS source_id,s.title,s.url,s.publisher,s.published_date,
                          s.evidence_note,s.created_at AS source_recorded_at
                   FROM claim_source_links l
                   JOIN sources s ON s.id=l.source_id AND s.project_id=l.project_id
                   WHERE l.project_id=? AND l.claim_id=?
                   ORDER BY l.created_at,l.id""",
                (project_id, claim_id),
            ).fetchall()
            return {
                "project_id": project_id, "claim": claim,
                "evidence": [dict(row) for row in rows],
                "note": "Links record provenance and human assessments. A relationship or assessment does not independently establish that a claim is true.",
            }

    def get_project_graph(self, project_id, max_links=200):
        limit = max(1, min(int(max_links), 1000))
        with self.connect() as db:
            if db.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone() is None:
                raise ValueError("Unknown project")
            rows = db.execute(
                """SELECT l.id AS link_id,l.claim_id,c.claim,l.source_id,s.title,s.url,
                          l.relation,l.evidence_type,l.assessment,l.note,l.created_at,l.reviewed_at
                   FROM claim_source_links l
                   JOIN claims c ON c.id=l.claim_id AND c.project_id=l.project_id
                   JOIN sources s ON s.id=l.source_id AND s.project_id=l.project_id
                   WHERE l.project_id=?
                   ORDER BY l.created_at,l.id LIMIT ?""",
                (project_id, limit),
            ).fetchall()
            return {
                "project_id": project_id, "links": [dict(row) for row in rows],
                "returned": len(rows), "limit": limit,
                "note": "This is an explicit provenance graph, not an automated fact-check.",
            }
