"""Reviewable duplicate and near-duplicate memory candidate detection."""
import re
import sqlite3
import unicodedata
from datetime import datetime, timezone
from pathlib import Path


def _stamp():
    return datetime.now(timezone.utc).isoformat()


class MemoryConsolidator:
    """Find overlapping active memories; never merges, archives or deletes automatically."""

    STOPWORDS = {
        "the", "and", "for", "with", "that", "this", "from", "have", "has",
        "are", "was", "were", "will", "would", "should", "can", "could",
        "uma", "umas", "uns", "dos", "das", "com", "para", "por", "que",
        "este", "esta", "isso", "essa", "esse", "sao", "ser", "foi", "tem",
        "de", "do", "da", "em", "no", "na", "os", "as", "um", "uma",
    }

    def __init__(self, database_path):
        self.path = Path(database_path)
        with self.connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS memory_duplicate_candidates(
                    id INTEGER PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    left_type TEXT NOT NULL,
                    left_id INTEGER NOT NULL,
                    right_type TEXT NOT NULL,
                    right_id INTEGER NOT NULL,
                    similarity REAL NOT NULL,
                    shared_terms TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    review_note TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    reviewed_at TEXT,
                    UNIQUE(project_id,left_type,left_id,right_type,right_id),
                    CHECK(status IN ('pending','duplicate','distinct','obsolete')),
                    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
                )
            """)
            db.execute("""
                CREATE INDEX IF NOT EXISTS idx_memory_duplicate_project_status
                ON memory_duplicate_candidates(project_id,status,created_at)
            """)

    def connect(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db

    @classmethod
    def _tokens(cls, value):
        normalized = unicodedata.normalize("NFKD", value.lower())
        normalized = "".join(char for char in normalized if not unicodedata.combining(char))
        return {
            token for token in re.findall(r"[^\\W_]+", normalized, flags=re.UNICODE)
            if len(token) > 1 and token not in cls.STOPWORDS
        }

    def detect(self, project_id, min_similarity=0.78, max_pairs=100):
        """Create review candidates using token Jaccard similarity, scoped to one project."""
        try:
            threshold = float(min_similarity)
            pair_limit = max(1, min(int(max_pairs), 500))
        except (TypeError, ValueError) as exc:
            raise ValueError("Invalid detection limits") from exc
        if not 0.0 <= threshold <= 1.0:
            raise ValueError("min_similarity must be between 0 and 1")

        with self.connect() as db:
            if db.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone() is None:
                raise ValueError("Unknown project")
            docs = db.execute("""
                SELECT d.record_type,d.record_id,d.title,d.body
                FROM memory_documents d
                WHERE d.project_id=?
                  AND NOT EXISTS (
                    SELECT 1 FROM archived_memory_records a
                    WHERE a.project_id=d.project_id AND a.record_type=d.record_type
                      AND a.record_id=d.record_id
                  )
                  AND NOT EXISTS (
                    SELECT 1 FROM memory_relations r
                    WHERE r.project_id=d.project_id AND r.to_type=d.record_type
                      AND r.to_id=d.record_id AND r.relation='supersedes'
                  )
                ORDER BY d.doc_id DESC LIMIT 500
            """, (project_id,)).fetchall()

            prepared = []
            for doc in docs:
                words = self._tokens(f"{doc['title']} {doc['body']}")
                if len(words) >= 3:
                    prepared.append((doc, words))

            candidates = []
            new_candidates = 0
            for index, (left, left_words) in enumerate(prepared):
                for right, right_words in prepared[index + 1:]:
                    union = left_words | right_words
                    shared = left_words & right_words
                    if not union:
                        continue
                    score = len(shared) / len(union)
                    if score < threshold or len(shared) < 3:
                        continue
                    first, second = sorted((
                        (left["record_type"], left["record_id"]),
                        (right["record_type"], right["record_id"]),
                    ))
                    cur = db.execute("""
                        INSERT OR IGNORE INTO memory_duplicate_candidates
                        (project_id,left_type,left_id,right_type,right_id,similarity,
                         shared_terms,status,created_at)
                        VALUES(?,?,?,?,?,?,?,'pending',?)
                    """, (project_id, first[0], first[1], second[0], second[1],
                          score, __import__("json").dumps(sorted(shared)[:30]), _stamp()))
                    new_candidates += cur.rowcount
                    row = db.execute("""
                        SELECT c.*,l.title AS left_title,l.body AS left_excerpt,
                               r.title AS right_title,r.body AS right_excerpt
                        FROM memory_duplicate_candidates c
                        LEFT JOIN memory_documents l ON l.project_id=c.project_id
                          AND l.record_type=c.left_type AND l.record_id=c.left_id
                        LEFT JOIN memory_documents r ON r.project_id=c.project_id
                          AND r.record_type=c.right_type AND r.record_id=c.right_id
                        WHERE c.project_id=? AND c.left_type=? AND c.left_id=?
                          AND c.right_type=? AND c.right_id=?
                    """, (project_id, first[0], first[1], second[0], second[1])).fetchone()
                    candidates.append(dict(row))

            if new_candidates:
                db.execute("""
                    INSERT INTO audit_events(action,project_id,details,created_at)
                    VALUES(?,?,?,?)
                """, ("memory.duplicates.detect", project_id,
                      __import__("json").dumps({
                          "new_candidates": new_candidates,
                          "threshold": threshold,
                      }), _stamp()))
            candidates.sort(key=lambda item: item["similarity"], reverse=True)
            return {
                "project_id": project_id,
                "candidates_found": len(candidates),
                "new_candidates": new_candidates,
                "candidates": candidates[:pair_limit],
                "note": (
                    "Similarity candidates only. Shared wording does not prove that two "
                    "records are duplicates; review context before deciding. No records "
                    "are merged, archived, superseded or deleted."
                ),
            }

    def list_candidates(self, project_id, status=""):
        if status not in {"", "pending", "duplicate", "distinct", "obsolete"}:
            raise ValueError("Invalid duplicate-candidate status")
        with self.connect() as db:
            if db.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone() is None:
                raise ValueError("Unknown project")
            query = """
                SELECT c.*,l.title AS left_title,l.body AS left_excerpt,
                       r.title AS right_title,r.body AS right_excerpt
                FROM memory_duplicate_candidates c
                LEFT JOIN memory_documents l ON l.project_id=c.project_id
                  AND l.record_type=c.left_type AND l.record_id=c.left_id
                LEFT JOIN memory_documents r ON r.project_id=c.project_id
                  AND r.record_type=c.right_type AND r.record_id=c.right_id
                WHERE c.project_id=?
            """
            params = [project_id]
            if status:
                query += " AND c.status=?"
                params.append(status)
            query += " ORDER BY CASE c.status WHEN 'pending' THEN 0 ELSE 1 END, c.created_at DESC"
            return [dict(row) for row in db.execute(query, params)]

    def review(self, project_id, candidate_id, status, review_note=""):
        """Store a human classification; this method never mutates source memory records."""
        if status not in {"duplicate", "distinct", "obsolete"}:
            raise ValueError("Status must be duplicate, distinct or obsolete")
        if not isinstance(review_note, str):
            raise ValueError("review_note must be text")
        with self.connect() as db:
            if db.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone() is None:
                raise ValueError("Unknown project")
            cur = db.execute("""
                UPDATE memory_duplicate_candidates
                SET status=?,review_note=?,reviewed_at=?
                WHERE id=? AND project_id=?
            """, (status, review_note, _stamp(), candidate_id, project_id))
            if not cur.rowcount:
                raise ValueError("Duplicate candidate not found in project")
            db.execute("""
                INSERT INTO audit_events(action,project_id,details,created_at)
                VALUES(?,?,?,?)
            """, ("memory.duplicates.review", project_id,
                  __import__("json").dumps({
                      "candidate_id": candidate_id, "status": status,
                  }), _stamp()))
            return {"candidate_id": candidate_id, "status": status, "reviewed": True}
