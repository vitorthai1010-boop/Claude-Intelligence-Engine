"""Optional semantic project-memory retrieval using an explicitly configured embeddings API."""
import hashlib
import json
import math
import os
import sqlite3
import urllib.error
import urllib.request
from pathlib import Path


class EmbeddingClient:
    """Small OpenAI-compatible embeddings client; no network is used unless configured."""

    def __init__(self, endpoint=None, model=None, api_key=None, timeout=20):
        self.endpoint = (endpoint if endpoint is not None else os.getenv("CIE_EMBEDDING_API_URL", "")).strip()
        self.model = (model if model is not None else os.getenv("CIE_EMBEDDING_MODEL", "")).strip()
        self.api_key = api_key if api_key is not None else os.getenv("CIE_EMBEDDING_API_KEY", "")
        self.timeout = timeout

    @property
    def configured(self):
        return bool(self.endpoint and self.model)

    def embed(self, texts):
        if not self.configured:
            raise RuntimeError("Semantic embeddings are not configured")
        if not isinstance(texts, list) or not texts or len(texts) > 64:
            raise ValueError("Embedding batches must contain 1 to 64 texts")
        payload = json.dumps({"model": self.model, "input": texts}).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = urllib.request.Request(self.endpoint, data=payload, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                result = json.loads(response.read(8_000_000).decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Embedding provider request failed: {exc}") from exc
        rows = result.get("data") if isinstance(result, dict) else None
        if not isinstance(rows, list) or len(rows) != len(texts):
            raise RuntimeError("Embedding provider returned an unexpected response")
        rows = sorted(rows, key=lambda row: row.get("index", 0))
        vectors = [row.get("embedding") for row in rows]
        if any(not _valid_vector(vector) for vector in vectors):
            raise RuntimeError("Embedding provider returned an invalid vector")
        return vectors


def _valid_vector(vector):
    return (
        isinstance(vector, list)
        and 1 <= len(vector) <= 10000
        and all(isinstance(value, (int, float)) and math.isfinite(value) for value in vector)
        and any(value != 0 for value in vector)
    )


def _cosine(left, right):
    if len(left) != len(right):
        return None
    denominator = math.sqrt(sum(x * x for x in left) * sum(y * y for y in right))
    if not denominator:
        return None
    return sum(x * y for x, y in zip(left, right)) / denominator


class SemanticMemory:
    """Stores optional vectors beside the existing SQLite FTS5 memory index."""

    def __init__(self, database_path, client):
        self.path = Path(database_path)
        self.client = client
        with self.connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS memory_embeddings(
                    project_id TEXT NOT NULL,
                    record_type TEXT NOT NULL,
                    record_id INTEGER NOT NULL,
                    model TEXT NOT NULL,
                    content_hash TEXT NOT NULL,
                    vector_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY(project_id,record_type,record_id,model)
                )
            """)
            db.execute("CREATE INDEX IF NOT EXISTS idx_memory_embeddings_project ON memory_embeddings(project_id,model)")

    def connect(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def index_project(self, project_id, batch_size=32, max_documents=5000):
        if not self.client.configured:
            return {"indexed": 0, "skipped": 0, "configured": False,
                    "message": "Set CIE_EMBEDDING_API_URL and CIE_EMBEDDING_MODEL to enable embeddings."}
        batch_size = max(1, min(int(batch_size), 64))
        max_documents = max(1, min(int(max_documents), 20000))
        with self.connect() as db:
            if db.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone() is None:
                raise ValueError("Unknown project")
            docs = db.execute(
                """SELECT doc_id,record_type,record_id,title,body
                   FROM memory_documents WHERE project_id=? ORDER BY doc_id DESC""",
                (project_id,),
            ).fetchall()
            existing = {
                (row["record_type"], row["record_id"]): row["content_hash"]
                for row in db.execute(
                    "SELECT record_type,record_id,content_hash FROM memory_embeddings WHERE project_id=? AND model=?",
                    (project_id, self.client.model),
                )
            }
            pending = []
            unchanged = 0
            for doc in docs:
                text = f'{doc["title"]}\n{doc["body"]}'
                digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
                key = (doc["record_type"], doc["record_id"])
                if existing.get(key) != digest:
                    pending.append((doc, text, digest))
                else:
                    unchanged += 1

        # Process newest pending documents first; older ones remain eligible on later calls.
        selected = pending[:max_documents]
        indexed = 0
        for offset in range(0, len(selected), batch_size):
            batch = selected[offset:offset + batch_size]
            vectors = self.client.embed([item[1] for item in batch])
            if len(vectors) != len(batch) or any(not _valid_vector(vector) for vector in vectors):
                raise RuntimeError("Embedding provider returned invalid batch dimensions")
            with self.connect() as db:
                for (doc, _text, digest), vector in zip(batch, vectors):
                    db.execute(
                        """INSERT INTO memory_embeddings(project_id,record_type,record_id,model,content_hash,vector_json)
                           VALUES(?,?,?,?,?,?)
                           ON CONFLICT(project_id,record_type,record_id,model) DO UPDATE SET
                           content_hash=excluded.content_hash,vector_json=excluded.vector_json,
                           updated_at=CURRENT_TIMESTAMP""",
                        (project_id, doc["record_type"], doc["record_id"], self.client.model,
                         digest, json.dumps(vector)),
                    )
                    indexed += 1
        return {
            "indexed": indexed,
            "skipped": unchanged,
            "documents_seen": len(docs),
            "remaining": len(pending) - len(selected),
            "configured": True,
            "model": self.client.model,
        }

    def search(self, project_id, query, limit=5):
        if not isinstance(query, str) or not query.strip():
            return {"mode": "semantic", "results": []}
        if not self.client.configured:
            return {"mode": "lexical_only", "results": [],
                    "message": "Semantic embeddings are not configured; use cie_search_memory (FTS5)."}
        query_vector = self.client.embed([query])[0]
        safe_limit = max(1, min(int(limit), 20))
        with self.connect() as db:
            if db.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone() is None:
                raise ValueError("Unknown project")
            rows = db.execute(
                """SELECT e.record_type,e.record_id,e.vector_json,d.title,d.body
                   FROM memory_embeddings e
                   JOIN memory_documents d ON d.project_id=e.project_id
                     AND d.record_type=e.record_type AND d.record_id=e.record_id
                   WHERE e.project_id=? AND e.model=?
                     AND NOT EXISTS (
                       SELECT 1 FROM archived_memory_records a
                       WHERE a.project_id=e.project_id AND a.record_type=e.record_type AND a.record_id=e.record_id
                     )
                     AND NOT EXISTS (
                       SELECT 1 FROM memory_relations r
                       WHERE r.project_id=e.project_id AND r.to_type=e.record_type
                         AND r.to_id=e.record_id AND r.relation='supersedes'
                     )""",
                (project_id, self.client.model),
            ).fetchall()
        ranked = []
        for row in rows:
            vector = json.loads(row["vector_json"])
            score = _cosine(query_vector, vector) if _valid_vector(vector) else None
            if score is not None:
                body = row["body"]
                ranked.append({
                    "record_type": row["record_type"], "record_id": row["record_id"],
                    "title": row["title"], "excerpt": body[:360],
                    "semantic_score": round(score, 6),
                })
        ranked.sort(key=lambda item: item["semantic_score"], reverse=True)
        return {"mode": "semantic", "model": self.client.model,
                "indexed_documents": len(ranked), "results": ranked[:safe_limit]}
