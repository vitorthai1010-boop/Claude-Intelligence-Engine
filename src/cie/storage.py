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
            "tasks": ("Task', title", "title || ' ' || status"),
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
                   ORDER BY rank ASC LIMIT ?""",
                (expression, pid, safe_limit),
            ).fetchall()
            return [dict(row) for row in rows]
