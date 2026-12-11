"""SQLite persistence with parameterized queries."""
import json, sqlite3
from datetime import datetime, timezone
from pathlib import Path

def stamp(): return datetime.now(timezone.utc).isoformat()

class Store:
    def __init__(self,path):
        self.path=Path(path); self.path.parent.mkdir(parents=True,exist_ok=True); self.init()
    def connect(self):
        db=sqlite3.connect(self.path); db.row_factory=sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON"); return db
    def init(self):
        with self.connect() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY,name TEXT NOT NULL,description TEXT NOT NULL DEFAULT '',created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY,project_id TEXT NOT NULL,content TEXT NOT NULL,tags TEXT NOT NULL,created_at TEXT NOT NULL,FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE);
            CREATE TABLE IF NOT EXISTS decisions(id INTEGER PRIMARY KEY,project_id TEXT NOT NULL,decision TEXT NOT NULL,rationale TEXT NOT NULL,created_at TEXT NOT NULL,FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE);
            CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY,project_id TEXT NOT NULL,title TEXT NOT NULL,status TEXT NOT NULL,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE);
            CREATE TABLE IF NOT EXISTS sources(id INTEGER PRIMARY KEY,project_id TEXT NOT NULL,title TEXT NOT NULL,url TEXT,publisher TEXT,published_date TEXT,evidence_note TEXT,created_at TEXT NOT NULL,FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE);
            CREATE TABLE IF NOT EXISTS claims(id INTEGER PRIMARY KEY,project_id TEXT NOT NULL,claim TEXT NOT NULL,source_ids TEXT NOT NULL,created_at TEXT NOT NULL,FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE);
            CREATE TABLE IF NOT EXISTS audit_events(id INTEGER PRIMARY KEY,action TEXT NOT NULL,project_id TEXT,details TEXT NOT NULL,created_at TEXT NOT NULL);
            """)
    def require(self,db,pid):
        if db.execute("SELECT 1 FROM projects WHERE id=?",(pid,)).fetchone() is None: raise ValueError("Unknown project")
    def audit(self,db,action,pid,details):
        db.execute("INSERT INTO audit_events(action,project_id,details,created_at) VALUES(?,?,?,?)",(action,pid,json.dumps(details),stamp()))
    def create_project(self,pid,name,description=""):
        with self.connect() as db:
            db.execute("INSERT INTO projects VALUES(?,?,?,?)",(pid,name,description,stamp()))
            self.audit(db,"project.create",pid,{"name":name})
        return {"id":pid,"name":name,"description":description}
    def list_projects(self):
        with self.connect() as db: return [dict(x) for x in db.execute("SELECT * FROM projects ORDER BY created_at DESC")]
    def context(self,pid):
        with self.connect() as db:
            project=db.execute("SELECT * FROM projects WHERE id=?",(pid,)).fetchone()
            if project is None: raise ValueError("Unknown project")
            result={"project":dict(project)}
            for table in ("notes","decisions","tasks","sources","claims"):
                result[table]=[dict(x) for x in db.execute(f"SELECT * FROM {table} WHERE project_id=? ORDER BY id DESC LIMIT 100",(pid,))]
            return result
    def insert(self,table,pid,columns,values,action):
        if table not in {"notes","decisions","tasks","sources","claims"}: raise ValueError("Unsupported table")
        with self.connect() as db:
            self.require(db,pid); names=",".join(("project_id",*columns)); marks=",".join("?" for _ in range(len(values)+1))
            cur=db.execute(f"INSERT INTO {table}({names}) VALUES({marks})",(pid,*values))
            self.audit(db,action,pid,{"record_id":cur.lastrowid}); return int(cur.lastrowid)
    def update_task(self,tid,status):
        if status not in {"todo","in_progress","blocked","done"}: raise ValueError("Invalid task status")
        with self.connect() as db:
            cur=db.execute("UPDATE tasks SET status=?,updated_at=? WHERE id=?",(status,stamp(),tid))
            if cur.rowcount: self.audit(db,"task.update",None,{"task_id":tid,"status":status})
            return cur.rowcount>0
