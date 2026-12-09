import contextlib
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import threading
import time
import uuid

DATA = Path("/data")
LOCK = threading.RLock()
VOLUME = os.environ.get("DATA_VOLUME", "python_runner_data")
IMAGE = "local/python-runner-runtime:1"

def uid():
    return uuid.uuid4().hex

@contextlib.contextmanager
def database():
    db = sqlite3.connect(DATA / "panel.db", timeout=30)
    db.row_factory = sqlite3.Row
    try:
        with db:
            yield db
    finally:
        db.close()

def allrows(sql, args=()):
    with database() as db:
        return [dict(row) for row in db.execute(sql, args)]

def one(sql, args=()):
    rows = allrows(sql, args)
    return rows[0] if rows else None

def write(sql, args=()):
    with database() as db:
        db.execute(sql, args)

def password_hash(password, salt):
    return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**15, r=8, p=1, maxmem=128*1024**2).hex()

def check_credentials(username, password):
    row = one("SELECT * FROM admin")
    matches = hmac.compare_digest(password_hash(password, row["salt"]), row["digest"])
    return matches and username == row["username"]

def project_dir(pid):
    return DATA / "projects" / pid

def add_project(pid, name, kind, entry="main.py", port=8000, dep=""):
    folder = project_dir(pid)
    for sub in ("code", "wheels"):
        (folder/sub).mkdir(parents=True, exist_ok=True)
    write("INSERT INTO projects VALUES (?,?,?,?,?,?,?,?,?)",
          (pid,name,kind,entry,"[]","{}",port,port,dep))

def init():
    DATA.mkdir(exist_ok=True)
    with database() as db:
        db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS admin(salt TEXT,digest TEXT,username TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,expires REAL);
        CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY,name TEXT,kind TEXT,entry TEXT,args TEXT,env TEXT,port INTEGER,host_port INTEGER,dep TEXT);
        CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY,pid TEXT,name TEXT,kind TEXT,status TEXT,started REAL,ended REAL,exit_code INTEGER,sid TEXT,reason TEXT);
        CREATE INDEX IF NOT EXISTS runs_project ON runs(pid,started);
        CREATE TABLE IF NOT EXISTS schedules(id TEXT PRIMARY KEY,pid TEXT,name TEXT,cron TEXT,enabled INTEGER,due REAL);
        """)
        if "username" not in {row["name"] for row in db.execute("PRAGMA table_info(admin)")}:
            db.execute("ALTER TABLE admin ADD COLUMN username TEXT NOT NULL DEFAULT 'admin'")
            db.execute("DELETE FROM sessions")
    if not one("SELECT salt FROM admin"):
        password = Path("/run/secrets/admin_password").read_text().strip()
        if len(password)<12:
            raise RuntimeError("首次安装的管理员密码至少 12 个字符")
        salt = secrets.token_hex(16)
        username = os.environ.get("ADMIN_USERNAME","admin").strip()
        if not 1 <= len(username) <= 64:
            raise RuntimeError("管理员账号长度应为 1 到 64 个字符")
        write("INSERT INTO admin(salt,digest,username) VALUES(?,?,?)",
              (salt,password_hash(password,salt),username))
    for pid, name, kind, entry, port, dep in [
        ("text","文件处理任务","task","main.py",8000,""),
        ("cad","STEP 转 GLB","service","serve.py",5058,"builtin")]:
        if not one("SELECT id FROM projects WHERE id=?",(pid,)):
            folder = project_dir(pid)
            shutil.copytree(Path("/seed/examples")/pid,folder/"code",dirs_exist_ok=True)
            if pid=="cad":
                shutil.copytree("/seed/wheels",folder/"wheels",dirs_exist_ok=True)
                shutil.copyfile(folder/"code/requirements.txt",folder/"requirements.txt")
            add_project(pid,name,kind,entry,port,dep)
            if pid=="cad":
                write("UPDATE projects SET host_port=? WHERE id='cad'",(int(os.getenv("CAD_PORT",5058)),))

def get_project(pid):
    from fastapi import HTTPException
    row = one("SELECT * FROM projects WHERE id=?",(pid,))
    if not row:
        raise HTTPException(404,"项目不存在")
    for key in ("args","env"):
        row[key]=json.loads(row[key])
    return row
