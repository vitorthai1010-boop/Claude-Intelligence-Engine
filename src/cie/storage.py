"""SQLite persistence with project-scoped full-text memory search."""
import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


def stamp():
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.init()

    def connect(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def init(self):
        with self.connect() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS projects(
                id TEXT PRIMARY KEY, name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS notes(
                id INTEGER PRIMARY KEY, project_id TEXT NOT NULL, content TEXT NOT NULL,
                tags TEXT NOT NULL, created_at TEXT NOT NULL,
                FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS decisions(
                id INTEGER PRIMARY KEY, project_id TEXT NOT NULL, decision TEXT NOT NULL,
                rationale TEXT NOT NULL, created_at TEXT NOT NULL,
                FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS tasks(
                id INTEGER PRIMARY KEY, project_id TEXT NOT NULL, title TEXT NOT NULL,
                status TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS sources(
                id INTEGER PRIMARY KEY, project_id TEXT NOT NULL, title TEXT NOT NULL,
                url TEXT, publisher TEXT, published_date TEXT, evidence_note TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS claims(
                id INTEGER PRIMARY KEY, project_id TEXT NOT NULL, claim TEXT NOT NULL,
                source_ids TEXT NOT NULL, created_at TEXT NOT NULL,
                FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS audit_events(
                id INTEGER PRIMARY KEY, action TEXT NOT NULL, project_id TEXT,
                details TEXT NOT NULL, created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS memory_documents(
                doc_id INTEGER PRIMARY KEY,
                project_id TEXT NOT NULL,
                record_type TEXT NOT NULL,
                record_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                UNIQUE(record_type, record_id)
            );
            CREATE INDEX IF NOT EXISTS idx_memory_documents_project
                ON memory_documents(project_id);
            CREATE TABLE IF NOT EXISTS memory_relations(
                id INTEGER PRIMARY KEY,
                project_id TEXT NOT NULL,
                from_type TEXT NOT NULL,
                from_id INTEGER NOT NULL,
                relation TEXT NOT NULL,
                to_type TEXT NOT NULL,
                to_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(project_id,from_type,from_id,relation,to_type,to_id),
                CHECK(from_type IN ('note','decision','task','source','claim')),
                CHECK(to_type IN ('note','decision','task','source','claim')),
                CHECK(relation IN ('relates_to','supersedes','blocks','implements')),
                CHECK(NOT (from_type=to_type AND from_id=to_id)),
                FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_memory_relations_from
                ON memory_relations(project_id,from_type,from_id);
            CREATE INDEX IF NOT EXISTS idx_memory_relations_to
                ON memory_relations(project_id,to_type,to_id);
            CREATE TABLE IF NOT EXISTS archived_memory_records(
                project_id TEXT NOT NULL,
                record_type TEXT NOT NULL,
                record_id INTEGER NOT NULL,
                archived_at TEXT NOT NULL,
                PRIMARY KEY(project_id,record_type,record_id),
                CHECK(record_type IN ('note','decision','task','source','claim')),
                FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_archived_memory_project
                ON archived_memory_records(project_id);
            CREATE TABLE IF NOT EXISTS memory_conflicts(
                id INTEGER PRIMARY KEY,
                project_id TEXT NOT NULL,
                left_type TEXT NOT NULL,
                left_id INTEGER NOT NULL,
                right_type TEXT NOT NULL,
                right_id INTEGER NOT NULL,
                similarity REAL NOT NULL,
                shared_terms TEXT NOT NULL,
                signals TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                review_note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                reviewed_at TEXT,
                UNIQUE(project_id,left_type,left_id,right_type,right_id),
                CHECK(status IN ('pending','confirmed','dismissed','resolved')),
                FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_memory_conflicts_project_status
                ON memory_conflicts(project_id,status,created_at);
            CREATE TABLE IF NOT EXISTS memory_consolidation_candidates(
                id INTEGER PRIMARY KEY, project_id TEXT NOT NULL,
                left_type TEXT NOT NULL, left_id INTEGER NOT NULL,
                right_type TEXT NOT NULL, right_id INTEGER NOT NULL,
                kind TEXT NOT NULL, similarity REAL NOT NULL,
                shared_terms TEXT NOT NULL, rationale TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending', review_note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL, reviewed_at TEXT,
                UNIQUE(project_id,left_type,left_id,right_type,right_id),
                CHECK(kind IN ('near_duplicate','possible_revision')),
                CHECK(status IN ('pending','confirmed_duplicate','dismissed','resolved')),
                FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_memory_consolidation_project_status
                ON memory_consolidation_candidates(project_id,status,created_at);
            """)
            db.execute("""
                CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(
                    title, body,
                    content='memory_documents',
                    content_rowid='doc_id',
                    tokenize='unicode61'
                )
            """)
            db.executescript("""
            CREATE TRIGGER IF NOT EXISTS memory_documents_ai AFTER INSERT ON memory_documents BEGIN
                INSERT INTO memory_fts(rowid, title, body)
                VALUES (new.doc_id, new.title, new.body);
            END;
            CREATE TRIGGER IF NOT EXISTS memory_documents_ad AFTER DELETE ON memory_documents BEGIN
                INSERT INTO memory_fts(memory_fts, rowid, title, body)
                VALUES ('delete', old.doc_id, old.title, old.body);
            END;
            CREATE TRIGGER IF NOT EXISTS memory_documents_au AFTER UPDATE ON memory_documents BEGIN
                INSERT INTO memory_fts(memory_fts, rowid, title, body)
                VALUES ('delete', old.doc_id, old.title, old.body);
                INSERT INTO memory_fts(rowid, title, body)
                VALUES (new.doc_id, new.title, new.body);
            END;
            """)
            self._backfill_memory_index(db)

    def _backfill_memory_index(self, db):
        queries = {
            "notes": ("Note", "content || ' ' || tags"),
            "decisions": ("Decision", "decision || ' ' || rationale"),
            "tasks": ("Task", "title || ' ' || status"),
            "sources": ("Source", "title || ' ' || COALESCE(publisher,'') || ' ' || COALESCE(evidence_note,'')"),
            "claims": ("Claim", "claim || ' ' || source_ids"),
        }
        for table, (title, body) in queries.items():
            title_sql = title.replace("'", "''")
            db.execute(
                f"""INSERT OR IGNORE INTO memory_documents
                    (project_id, record_type, record_id, title, body)
                    SELECT project_id, ?, id, '{title_sql}', {body} FROM {table}""",
                (table[:-1],),
            )

    def require(self, db, pid):
        if db.execute("SELECT 1 FROM projects WHERE id=?", (pid,)).fetchone() is None:
            raise ValueError("Unknown project")

    def audit(self, db, action, pid, details):
        db.execute(
            "INSERT INTO audit_events(action,project_id,details,created_at) VALUES(?,?,?,?)",
            (action, pid, json.dumps(details), stamp()),
        )

    def create_project(self, pid, name, description=""):
        with self.connect() as db:
            db.execute(
                "INSERT INTO projects VALUES(?,?,?,?)",
                (pid, name, description, stamp()),
            )
            self.audit(db, "project.create", pid, {"name": name})
        return {"id": pid, "name": name, "description": description}

    def list_projects(self):
        with self.connect() as db:
            return [dict(x) for x in db.execute(
                "SELECT * FROM projects ORDER BY created_at DESC"
            )]

    def context(self, pid):
        with self.connect() as db:
            project = db.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
            if project is None:
                raise ValueError("Unknown project")
            result = {"project": dict(project)}
            for table in ("notes", "decisions", "tasks", "sources", "claims"):
                result[table] = [dict(x) for x in db.execute(
                    f"SELECT * FROM {table} WHERE project_id=? ORDER BY id DESC LIMIT 100",
                    (pid,),
                )]
            return result

    def _index_record(self, db, table, row):
        if table == "notes":
            title, body = "Note", f"{row['content']} {row['tags']}"
        elif table == "decisions":
            title, body = "Decision", f"{row['decision']} {row['rationale']}"
        elif table == "tasks":
            title, body = "Task", f"{row['title']} {row['status']}"
        elif table == "sources":
            title = "Source"
            body = " ".join(str(row[k] or "") for k in
                            ("title", "publisher", "evidence_note", "published_date"))
        elif table == "claims":
            title, body = "Claim", f"{row['claim']} {row['source_ids']}"
        else:
            return
        db.execute(
            """INSERT INTO memory_documents(project_id,record_type,record_id,title,body)
               VALUES(?,?,?,?,?)
               ON CONFLICT(record_type,record_id) DO UPDATE SET
                 project_id=excluded.project_id,title=excluded.title,body=excluded.body""",
            (row["project_id"], table[:-1], row["id"], title, body),
        )

    def insert(self, table, pid, columns, values, action):
        if table not in {"notes", "decisions", "tasks", "sources", "claims"}:
            raise ValueError("Unsupported table")
        with self.connect() as db:
            self.require(db, pid)
            names = ",".join(("project_id", *columns))
            marks = ",".join("?" for _ in range(len(values) + 1))
            cur = db.execute(
                f"INSERT INTO {table}({names}) VALUES({marks})", (pid, *values)
            )
            row = db.execute(f"SELECT * FROM {table} WHERE id=?", (cur.lastrowid,)).fetchone()
            self._index_record(db, table, row)
            self.audit(db, action, pid, {"record_id": cur.lastrowid})
            return int(cur.lastrowid)

    def update_task(self, tid, status):
        if status not in {"todo", "in_progress", "blocked", "done"}:
            raise ValueError("Invalid task status")
        with self.connect() as db:
            cur = db.execute(
                "UPDATE tasks SET status=?,updated_at=? WHERE id=?",
                (status, stamp(), tid),
            )
            if cur.rowcount:
                row = db.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()
                self._index_record(db, "tasks", row)
                self.audit(db, "task.update", None, {"task_id": tid, "status": status})
            return cur.rowcount > 0

    def link_memory(self, pid, from_type, from_id, relation, to_type, to_id):
        """Create a project-scoped typed link between existing memory records."""
        allowed = {"note", "decision", "task", "source", "claim"}
        relations = {"relates_to", "supersedes", "blocks", "implements"}
        if from_type not in allowed or to_type not in allowed:
            raise ValueError("Unsupported memory record type")
        if relation not in relations:
            raise ValueError("Unsupported memory relation")
        if from_type == to_type and int(from_id) == int(to_id):
            raise ValueError("A memory record cannot link to itself")
        with self.connect() as db:
            self.require(db, pid)
            for record_type, record_id in ((from_type, from_id), (to_type, to_id)):
                table = record_type + "s"
                row = db.execute(
                    f"SELECT project_id FROM {table} WHERE id=?", (record_id,)
                ).fetchone()
                if row is None or row["project_id"] != pid:
                    raise ValueError("Memory record not found in project")
            cur = db.execute(
                """INSERT OR IGNORE INTO memory_relations
                   (project_id,from_type,from_id,relation,to_type,to_id,created_at)
                   VALUES(?,?,?,?,?,?,?)""",
                (pid, from_type, from_id, relation, to_type, to_id, stamp()),
            )
            self.audit(db, "memory.link", pid, {
                "from_type": from_type, "from_id": from_id,
                "relation": relation, "to_type": to_type, "to_id": to_id,
            })
            return {"created": cur.rowcount > 0}

    def get_memory_context(self, pid, record_type, record_id):
        """Return one record with typed links; superseded records remain visible as history."""
        allowed = {"note", "decision", "task", "source", "claim"}
        if record_type not in allowed:
            raise ValueError("Unsupported memory record type")
        table = record_type + "s"
        with self.connect() as db:
            self.require(db, pid)
            row = db.execute(
                f"SELECT * FROM {table} WHERE id=? AND project_id=?",
                (record_id, pid),
            ).fetchone()
            if row is None:
                raise ValueError("Memory record not found in project")
            links = db.execute(
                """SELECT from_type,from_id,relation,to_type,to_id,created_at
                   FROM memory_relations
                   WHERE project_id=? AND
                   ((from_type=? AND from_id=?) OR (to_type=? AND to_id=?))
                   ORDER BY id""",
                (pid, record_type, record_id, record_type, record_id),
            ).fetchall()
            related = []
            for link in links:
                other_type = link["to_type"] if (
                    link["from_type"] == record_type and link["from_id"] == record_id
                ) else link["from_type"]
                other_id = link["to_id"] if (
                    link["from_type"] == record_type and link["from_id"] == record_id
                ) else link["from_id"]
                doc = db.execute(
                    """SELECT record_type,record_id,title,body FROM memory_documents
                       WHERE project_id=? AND record_type=? AND record_id=?""",
                    (pid, other_type, other_id),
                ).fetchone()
                related.append({
                    "relation": dict(link),
                    "record": dict(doc) if doc else None,
                })
            return {
                "record": dict(row),
                "relations": related,
                "note": "Relations are user-recorded links, not automatically verified facts. Superseded records are retained as history.",
            }

    def archive_memory_record(self, pid, record_type, record_id):
        """Hide a record from default search without deleting its history."""
        allowed = {"note", "decision", "task", "source", "claim"}
        if record_type not in allowed:
            raise ValueError("Unsupported memory record type")
        table = record_type + "s"
        with self.connect() as db:
            self.require(db, pid)
            exists = db.execute(
                f"SELECT 1 FROM {table} WHERE id=? AND project_id=?",
                (record_id, pid),
            ).fetchone()
            if exists is None:
                raise ValueError("Memory record not found in project")
            cur = db.execute(
                """INSERT OR IGNORE INTO archived_memory_records
                   (project_id,record_type,record_id,archived_at) VALUES(?,?,?,?)""",
                (pid, record_type, record_id, stamp()),
            )
            if cur.rowcount:
                self.audit(db, "memory.archive", pid, {
                    "record_type": record_type, "record_id": record_id,
                })
            return {"archived": cur.rowcount > 0}

    def restore_memory_record(self, pid, record_type, record_id):
        """Restore an archived record to default search results."""
        allowed = {"note", "decision", "task", "source", "claim"}
        if record_type not in allowed:
            raise ValueError("Unsupported memory record type")
        with self.connect() as db:
            self.require(db, pid)
            cur = db.execute(
                """DELETE FROM archived_memory_records
                   WHERE project_id=? AND record_type=? AND record_id=?""",
                (pid, record_type, record_id),
            )
            if cur.rowcount:
                self.audit(db, "memory.restore", pid, {
                    "record_type": record_type, "record_id": record_id,
                })
            return {"restored": cur.rowcount > 0}

    def delete_memory_record(self, pid, record_type, record_id):
        """Permanently delete one record and its search/relationship metadata."""
        allowed = {"note", "decision", "task", "source", "claim"}
        if record_type not in allowed:
            raise ValueError("Unsupported memory record type")
        table = record_type + "s"
        with self.connect() as db:
            self.require(db, pid)
            exists = db.execute(
                f"SELECT 1 FROM {table} WHERE id=? AND project_id=?",
                (record_id, pid),
            ).fetchone()
            if exists is None:
                raise ValueError("Memory record not found in project")
            db.execute(
                """DELETE FROM memory_relations WHERE project_id=? AND
                   ((from_type=? AND from_id=?) OR (to_type=? AND to_id=?))""",
                (pid, record_type, record_id, record_type, record_id),
            )
            db.execute(
                """DELETE FROM archived_memory_records
                   WHERE project_id=? AND record_type=? AND record_id=?""",
                (pid, record_type, record_id),
            )
            db.execute(
                "DELETE FROM memory_documents WHERE project_id=? AND record_type=? AND record_id=?",
                (pid, record_type, record_id),
            )
            db.execute(f"DELETE FROM {table} WHERE id=? AND project_id=?", (record_id, pid))
            self.audit(db, "memory.delete", pid, {
                "record_type": record_type, "record_id": record_id,
            })
            return {"deleted": True}

    def detect_memory_conflicts(self, pid, min_similarity=0.15, max_pairs=100):
        """Find reviewable contradiction candidates using lexical overlap and polarity cues."""
        try:
            threshold = float(min_similarity)
            pair_limit = max(1, min(int(max_pairs), 500))
        except (TypeError, ValueError) as exc:
            raise ValueError("Invalid detection limits") from exc
        if not 0.0 <= threshold <= 1.0:
            raise ValueError("min_similarity must be between 0 and 1")
        stopwords = {
            "the", "and", "for", "with", "that", "this", "from", "have", "has",
            "are", "was", "were", "will", "would", "should", "can", "could",
            "uma", "umas", "uns", "dos", "das", "com", "para", "por", "que",
            "este", "esta", "isso", "essa", "esse", "sao", "ser", "foi", "tem",
        }
        negations = {"not", "no", "never", "without", "cannot", "can't", "don't",
                     "doesn't", "isn't", "não", "nao", "nunca", "sem", "jamais"}
        opposites = {
            ("enabled", "disabled"), ("active", "inactive"), ("allowed", "forbidden"),
            ("on", "off"), ("true", "false"), ("available", "unavailable"),
            ("supports", "unsupported"), ("include", "exclude"),
            ("ativado", "desativado"), ("ativo", "inativo"), ("permitido", "proibido"),
            ("ligado", "desligado"), ("inclui", "exclui"),
        }

        def tokens(value):
            return {word for word in re.findall(r"[^\W_]+", value.lower(), flags=re.UNICODE)
                    if len(word) > 1 and word not in stopwords}

        def conflict_signals(left_words, right_words):
            signals = []
            if bool(left_words & negations) != bool(right_words & negations):
                signals.append("negation_mismatch")
            for first, second in opposites:
                if (first in left_words and second in right_words) or (
                    second in left_words and first in right_words
                ):
                    signals.append(f"opposite_terms:{first}/{second}")
            return signals

        with self.connect() as db:
            self.require(db, pid)
            docs = db.execute(
                """SELECT d.doc_id,d.record_type,d.record_id,d.title,d.body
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
                   ORDER BY d.doc_id DESC LIMIT 500""",
                (pid,),
            ).fetchall()
            prepared = []
            for doc in docs:
                words = tokens(f"{doc['title']} {doc['body']}")
                if words:
                    prepared.append((doc, words))
            candidates = []
            new_count = 0
            for index, (left, left_words) in enumerate(prepared):
                for right, right_words in prepared[index + 1:]:
                    shared = left_words & right_words
                    if len(shared) < 2:
                        continue
                    similarity = len(shared) / len(left_words | right_words)
                    if similarity < threshold:
                        continue
                    signals = conflict_signals(left_words, right_words)
                    if not signals:
                        continue
                    first, second = sorted(
                        ((left["record_type"], left["record_id"]),
                         (right["record_type"], right["record_id"]))
                    )
                    cur = db.execute(
                        """INSERT OR IGNORE INTO memory_conflicts
                           (project_id,left_type,left_id,right_type,right_id,similarity,
                            shared_terms,signals,status,created_at)
                           VALUES(?,?,?,?,?,?,?,?, 'pending', ?)""",
                        (pid, first[0], first[1], second[0], second[1],
                         similarity, json.dumps(sorted(shared)[:20]),
                         json.dumps(signals), stamp()),
                    )
                    new_count += cur.rowcount
                    conflict = db.execute(
                        """SELECT * FROM memory_conflicts WHERE project_id=?
                           AND left_type=? AND left_id=? AND right_type=? AND right_id=?""",
                        (pid, first[0], first[1], second[0], second[1]),
                    ).fetchone()
                    candidates.append(dict(conflict))
            if new_count:
                self.audit(db, "memory.conflicts.detect", pid, {
                    "candidate_count": len(candidates), "new_candidates": new_count,
                })
            candidates.sort(key=lambda item: item["similarity"], reverse=True)
            return {
                "project_id": pid, "candidates_found": len(candidates),
                "new_candidates": new_count, "candidates": candidates[:pair_limit],
                "note": "Heuristic candidates only. Similarity and polarity cues do not prove a contradiction; review each pair before treating it as a conflict.",
            }

    def list_memory_conflicts(self, pid, status=""):
        """List conflict candidates and review outcomes for one project."""
        if status not in {"", "pending", "confirmed", "dismissed", "resolved"}:
            raise ValueError("Invalid conflict status")
        with self.connect() as db:
            self.require(db, pid)
            query = """SELECT c.*,l.title AS left_title,l.body AS left_excerpt,
                              r.title AS right_title,r.body AS right_excerpt
                       FROM memory_conflicts c
                       LEFT JOIN memory_documents l ON l.project_id=c.project_id
                         AND l.record_type=c.left_type AND l.record_id=c.left_id
                       LEFT JOIN memory_documents r ON r.project_id=c.project_id
                         AND r.record_type=c.right_type AND r.record_id=c.right_id
                       WHERE c.project_id=?"""
            params = [pid]
            if status:
                query += " AND c.status=?"
                params.append(status)
            query += " ORDER BY CASE c.status WHEN 'pending' THEN 0 ELSE 1 END, c.created_at DESC"
            return [dict(row) for row in db.execute(query, params)]

    def review_memory_conflict(self, pid, conflict_id, status, review_note=""):
        """Record a review decision without altering either memory record."""
        if status not in {"confirmed", "dismissed", "resolved"}:
            raise ValueError("Status must be confirmed, dismissed or resolved")
        if not isinstance(review_note, str):
            raise ValueError("review_note must be text")
        with self.connect() as db:
            self.require(db, pid)
            cur = db.execute(
                """UPDATE memory_conflicts SET status=?,review_note=?,reviewed_at=?
                   WHERE id=? AND project_id=?""",
                (status, review_note, stamp(), conflict_id, pid),
            )
            if not cur.rowcount:
                raise ValueError("Conflict candidate not found in project")
            self.audit(db, "memory.conflict.review", pid, {
                "conflict_id": conflict_id, "status": status,
            })
            return {"conflict_id": conflict_id, "status": status, "reviewed": True}


    def detect_memory_consolidation_candidates(self, pid, min_similarity=0.72, max_pairs=100):
        """Find possible duplicate or revised memories; never merges or deletes records."""
        try:
            threshold = float(min_similarity)
            pair_limit = max(1, min(int(max_pairs), 500))
        except (TypeError, ValueError) as exc:
            raise ValueError("Invalid detection limits") from exc
        if not 0.0 <= threshold <= 1.0:
            raise ValueError("min_similarity must be between 0 and 1")
        stopwords = {
            "the", "and", "for", "with", "that", "this", "from", "have", "has",
            "are", "was", "were", "will", "would", "should", "can", "could",
            "uma", "umas", "uns", "dos", "das", "com", "para", "por", "que",
            "este", "esta", "isso", "essa", "esse", "sao", "ser", "foi", "tem",
        }
        def tokens(value):
            return {word for word in re.findall(r"[^\W_]+", value.lower(), flags=re.UNICODE)
                    if len(word) > 1 and word not in stopwords}
        with self.connect() as db:
            self.require(db, pid)
            docs = db.execute(
                """SELECT d.doc_id,d.record_type,d.record_id,d.title,d.body
                   FROM memory_documents d WHERE d.project_id=?
                     AND NOT EXISTS (SELECT 1 FROM archived_memory_records a
                       WHERE a.project_id=d.project_id AND a.record_type=d.record_type
                         AND a.record_id=d.record_id)
                     AND NOT EXISTS (SELECT 1 FROM memory_relations r
                       WHERE r.project_id=d.project_id AND r.to_type=d.record_type
                         AND r.to_id=d.record_id AND r.relation='supersedes')
                   ORDER BY d.doc_id DESC LIMIT 500""", (pid,)
            ).fetchall()
            prepared=[]
            for doc in docs:
                words=tokens(f"{doc['title']} {doc['body']}")
                if words: prepared.append((doc,words))
            candidates=[]; new_count=0
            for index,(left,left_words) in enumerate(prepared):
                for right,right_words in prepared[index+1:]:
                    shared=left_words & right_words
                    if len(shared)<3: continue
                    similarity=len(shared)/len(left_words | right_words)
                    if similarity<threshold: continue
                    linked=db.execute(
                        """SELECT 1 FROM memory_relations WHERE project_id=? AND (
                           (from_type=? AND from_id=? AND to_type=? AND to_id=?) OR
                           (from_type=? AND from_id=? AND to_type=? AND to_id=?)) LIMIT 1""",
                        (pid,left["record_type"],left["record_id"],right["record_type"],right["record_id"],
                         right["record_type"],right["record_id"],left["record_type"],left["record_id"])
                    ).fetchone()
                    if linked: continue
                    first,second=sorted(((left["record_type"],left["record_id"]),
                                         (right["record_type"],right["record_id"])))
                    kind="near_duplicate" if similarity>=0.90 else "possible_revision"
                    rationale=("High lexical overlap suggests these records may be duplicates."
                               if kind=="near_duplicate" else
                               "Substantial lexical overlap suggests one record may revise or extend the other.")
                    cur=db.execute(
                        """INSERT OR IGNORE INTO memory_consolidation_candidates
                           (project_id,left_type,left_id,right_type,right_id,kind,similarity,
                            shared_terms,rationale,status,created_at)
                           VALUES(?,?,?,?,?,?,?,?,?,'pending',?)""",
                        (pid,first[0],first[1],second[0],second[1],kind,similarity,
                         json.dumps(sorted(shared)[:30]),rationale,stamp()))
                    new_count+=cur.rowcount
                    row=db.execute(
                        """SELECT * FROM memory_consolidation_candidates WHERE project_id=?
                           AND left_type=? AND left_id=? AND right_type=? AND right_id=?""",
                        (pid,first[0],first[1],second[0],second[1])).fetchone()
                    candidates.append(dict(row))
            if new_count:
                self.audit(db,"memory.consolidation.detect",pid,
                           {"candidate_count":len(candidates),"new_candidates":new_count})
            candidates.sort(key=lambda item:item["similarity"],reverse=True)
            return {"project_id":pid,"candidates_found":len(candidates),"new_candidates":new_count,
                    "candidates":candidates[:pair_limit],
                    "note":"Similarity is a review signal, not proof of duplication or obsolescence. No source records are merged, rewritten, archived or deleted."}

    def list_memory_consolidation_candidates(self, pid, status=""):
        """List possible duplicate/revision candidates for one project."""
        if status not in {"","pending","confirmed_duplicate","dismissed","resolved"}:
            raise ValueError("Invalid consolidation candidate status")
        with self.connect() as db:
            self.require(db,pid)
            query="""SELECT c.*,l.title AS left_title,l.body AS left_excerpt,
                            r.title AS right_title,r.body AS right_excerpt
                     FROM memory_consolidation_candidates c
                     LEFT JOIN memory_documents l ON l.project_id=c.project_id
                       AND l.record_type=c.left_type AND l.record_id=c.left_id
                     LEFT JOIN memory_documents r ON r.project_id=c.project_id
                       AND r.record_type=c.right_type AND r.record_id=c.right_id
                     WHERE c.project_id=?"""
            params=[pid]
            if status: query+=" AND c.status=?"; params.append(status)
            query+=" ORDER BY CASE c.status WHEN 'pending' THEN 0 ELSE 1 END,c.created_at DESC"
            return [dict(row) for row in db.execute(query,params)]

    def review_memory_consolidation_candidate(self, pid, candidate_id, status, review_note=""):
        """Record a human decision without changing either source memory."""
        if status not in {"confirmed_duplicate","dismissed","resolved"}:
            raise ValueError("Status must be confirmed_duplicate, dismissed or resolved")
        if not isinstance(review_note,str): raise ValueError("review_note must be text")
        with self.connect() as db:
            self.require(db,pid)
            cur=db.execute(
                """UPDATE memory_consolidation_candidates SET status=?,review_note=?,reviewed_at=?
                   WHERE id=? AND project_id=?""",
                (status,review_note,stamp(),candidate_id,pid))
            if not cur.rowcount: raise ValueError("Consolidation candidate not found in project")
            self.audit(db,"memory.consolidation.review",pid,
                       {"candidate_id":candidate_id,"status":status})
            return {"candidate_id":candidate_id,"status":status,"reviewed":True}

    def export_project(self, pid):
        """Return a versioned JSON backup of one complete project."""
        tables = ("notes", "decisions", "tasks", "sources", "claims")
        with self.connect() as db:
            project = db.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
            if project is None:
                raise ValueError("Unknown project")
            payload = {
                "schema_version": 1,
                "exported_at": stamp(),
                "project": dict(project),
                "records": {},
                "relations": [],
                "archived_records": [],
                "consolidation_candidates": [],
            }
            for table in tables:
                payload["records"][table] = [
                    dict(row) for row in db.execute(
                        f"SELECT * FROM {table} WHERE project_id=? ORDER BY id", (pid,)
                    )
                ]
            payload["relations"] = [
                dict(row) for row in db.execute(
                    """SELECT from_type,from_id,relation,to_type,to_id,created_at
                       FROM memory_relations WHERE project_id=? ORDER BY id""", (pid,)
                )
            ]
            payload["archived_records"] = [
                dict(row) for row in db.execute(
                    """SELECT record_type,record_id,archived_at
                       FROM archived_memory_records WHERE project_id=?
                       ORDER BY record_type,record_id""", (pid,)
                )
            ]
            payload["consolidation_candidates"] = [
                dict(row) for row in db.execute(
                    """SELECT left_type,left_id,right_type,right_id,kind,similarity,shared_terms,
                              rationale,status,review_note,created_at,reviewed_at
                       FROM memory_consolidation_candidates WHERE project_id=? ORDER BY id""",(pid,))
            ]
            return json.dumps(payload, ensure_ascii=False, indent=2)

    def import_project(self, backup_json, new_project_id=""):
        """Import a versioned project backup under a fresh project ID."""
        try:
            payload = json.loads(backup_json)
        except (TypeError, json.JSONDecodeError) as exc:
            raise ValueError("Invalid backup JSON") from exc
        if not isinstance(payload, dict) or payload.get("schema_version") != 1:
            raise ValueError("Unsupported backup schema version")
        project = payload.get("project")
        records = payload.get("records")
        if not isinstance(project, dict) or not isinstance(records, dict):
            raise ValueError("Backup is missing project or records")
        pid = str(new_project_id or project.get("id") or "").strip()
        name = project.get("name")
        description = project.get("description", "")
        if not pid or not isinstance(name, str) or not name.strip():
            raise ValueError("A project ID and non-empty project name are required")
        if not isinstance(description, str):
            raise ValueError("Invalid project description")
        tables = {
            "notes": ("content", "tags", "created_at"),
            "decisions": ("decision", "rationale", "created_at"),
            "tasks": ("title", "status", "created_at", "updated_at"),
            "sources": ("title", "url", "publisher", "published_date", "evidence_note", "created_at"),
            "claims": ("claim", "source_ids", "created_at"),
        }
        for table in tables:
            if not isinstance(records.get(table), list):
                raise ValueError(f"Backup records.{table} must be an array")
            if not all(isinstance(row, dict) for row in records[table]):
                raise ValueError(f"Backup records.{table} contains an invalid row")
        relations = payload.get("relations", [])
        archived = payload.get("archived_records", [])
        consolidation_candidates = payload.get("consolidation_candidates", [])
        if not isinstance(relations, list) or not all(isinstance(x, dict) for x in relations):
            raise ValueError("Backup relations must be an array")
        if not isinstance(archived, list) or not all(isinstance(x, dict) for x in archived):
            raise ValueError("Backup archived_records must be an array")
        if not isinstance(consolidation_candidates,list) or not all(isinstance(x,dict) for x in consolidation_candidates):
            raise ValueError("Backup consolidation_candidates must be an array")

        id_maps = {kind: {} for kind in ("note", "decision", "task", "source", "claim")}
        with self.connect() as db:
            if db.execute("SELECT 1 FROM projects WHERE id=?", (pid,)).fetchone():
                raise ValueError("Project ID already exists; choose a new ID")
            db.execute(
                "INSERT INTO projects(id,name,description,created_at) VALUES(?,?,?,?)",
                (pid, name, description, stamp()),
            )
            for table, columns in tables.items():
                kind = table[:-1]
                for row in records[table]:
                    old_id = row.get("id")
                    if not isinstance(old_id, int) or old_id <= 0:
                        raise ValueError(f"Invalid {table} record ID")
                    values = []
                    for column in columns:
                        if column not in row:
                            raise ValueError(f"Missing {table}.{column}")
                        values.append(row[column])
                    if table == "claims":
                        try:
                            old_sources = json.loads(row["source_ids"])
                        except (TypeError, json.JSONDecodeError) as exc:
                            raise ValueError("Invalid claim source_ids") from exc
                        if not isinstance(old_sources, list):
                            raise ValueError("Invalid claim source_ids")
                        values[1] = json.dumps([
                            id_maps["source"].get(source_id, source_id)
                            for source_id in old_sources
                        ])
                    names = ",".join(("project_id", *columns))
                    marks = ",".join("?" for _ in range(len(columns) + 1))
                    cur = db.execute(
                        f"INSERT INTO {table}({names}) VALUES({marks})",
                        (pid, *values),
                    )
                    id_maps[kind][old_id] = int(cur.lastrowid)
                    inserted = db.execute(
                        f"SELECT * FROM {table} WHERE id=?", (cur.lastrowid,)
                    ).fetchone()
                    self._index_record(db, table, inserted)

            allowed = {"note", "decision", "task", "source", "claim"}
            allowed_relations = {"relates_to", "supersedes", "blocks", "implements"}
            for link in relations:
                ft, tt, relation = link.get("from_type"), link.get("to_type"), link.get("relation")
                if ft not in allowed or tt not in allowed or relation not in allowed_relations:
                    raise ValueError("Backup contains an invalid memory relation")
                old_from, old_to = link.get("from_id"), link.get("to_id")
                if old_from not in id_maps[ft] or old_to not in id_maps[tt]:
                    raise ValueError("Backup relation references a missing record")
                db.execute(
                    """INSERT INTO memory_relations
                       (project_id,from_type,from_id,relation,to_type,to_id,created_at)
                       VALUES(?,?,?,?,?,?,?)""",
                    (pid, ft, id_maps[ft][old_from], relation, tt, id_maps[tt][old_to],
                     link.get("created_at") or stamp()),
                )
            for item in archived:
                kind, old_id = item.get("record_type"), item.get("record_id")
                if kind not in allowed or old_id not in id_maps[kind]:
                    raise ValueError("Backup archive references a missing record")
                db.execute(
                    """INSERT INTO archived_memory_records
                       (project_id,record_type,record_id,archived_at) VALUES(?,?,?,?)""",
                    (pid, kind, id_maps[kind][old_id], item.get("archived_at") or stamp()),
                )
            for candidate in consolidation_candidates:
                lt,rt=candidate.get("left_type"),candidate.get("right_type")
                li,ri=candidate.get("left_id"),candidate.get("right_id")
                kind,status=candidate.get("kind"),candidate.get("status")
                if (lt not in allowed or rt not in allowed or li not in id_maps[lt] or
                    ri not in id_maps[rt] or kind not in {"near_duplicate","possible_revision"} or
                    status not in {"pending","confirmed_duplicate","dismissed","resolved"}):
                    raise ValueError("Backup contains an invalid consolidation candidate")
                db.execute(
                    """INSERT INTO memory_consolidation_candidates
                       (project_id,left_type,left_id,right_type,right_id,kind,similarity,
                        shared_terms,rationale,status,review_note,created_at,reviewed_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (pid,lt,id_maps[lt][li],rt,id_maps[rt][ri],kind,
                     float(candidate.get("similarity",0)),candidate.get("shared_terms","[]"),
                     candidate.get("rationale",""),status,candidate.get("review_note",""),
                     candidate.get("created_at") or stamp(),candidate.get("reviewed_at")))
            self.audit(db, "project.import", pid, {
                "source_project_id": project.get("id"),
                "record_counts": {table: len(records[table]) for table in tables},
            })
        return {"project_id": pid, "name": name, "id_maps": id_maps}

    def search_memory(self, pid, query, limit=5):
        """Rank project records with FTS5; results are untrusted context, not verified facts."""
        if not isinstance(query, str) or not query.strip():
            return []
        tokens = re.findall(r"\w+", query, flags=re.UNICODE)
        if not tokens:
            return []
        # Quote every token so user text cannot inject FTS operators or syntax.
        expression = " AND ".join(f'"{token.replace(chr(34), chr(34) * 2)}"' for token in tokens)
        safe_limit = max(1, min(int(limit), 20))
        with self.connect() as db:
            self.require(db, pid)
            rows = db.execute(
                """SELECT d.record_type,d.record_id,d.title,
                          snippet(memory_fts,1,'[',']',' … ',18) AS excerpt,
                          bm25(memory_fts) AS rank
                   FROM memory_fts
                   JOIN memory_documents d ON d.doc_id=memory_fts.rowid
                   WHERE memory_fts MATCH ? AND d.project_id=?
                     AND NOT EXISTS (
                         SELECT 1 FROM memory_relations r
                         WHERE r.project_id=d.project_id
                           AND r.to_type=d.record_type AND r.to_id=d.record_id
                           AND r.relation='supersedes'
                     )
                     AND NOT EXISTS (
                         SELECT 1 FROM archived_memory_records a
                         WHERE a.project_id=d.project_id
                           AND a.record_type=d.record_type AND a.record_id=d.record_id
                     )
                   ORDER BY rank ASC LIMIT ?""",
                (expression, pid, safe_limit),
            ).fetchall()
            return [dict(row) for row in rows]
