import asyncio
import base64
from contextlib import asynccontextmanager
import hashlib
import json
import os
from pathlib import Path
import secrets
import time
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
import engine
from files import EDIT, import_file, safe
from store import LOCK, add_project, allrows, check_credentials, get_project, init, one, project_dir, uid, write

@asynccontextmanager
async def lifespan(app):
    init()
    engine.boot()
    yield
    engine.shutdown.set()

app=FastAPI(lifespan=lifespan,docs_url=None,redoc_url=None)

@app.middleware("http")
async def origin(request,call_next):
    site=request.headers.get("origin")
    if request.method not in ("GET","HEAD") and site and urlparse(site).netloc!=request.headers.get("host"):
        return JSONResponse({"detail":"请从管理面板提交操作"},status_code=403)
    res=await call_next(request)
    res.headers["X-Content-Type-Options"]="nosniff"
    res.headers["X-Frame-Options"]="DENY"
    if request.url.path.startswith("/api/"):
        res.headers["Cache-Control"]="no-store"
    return res

def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()

def auth(request:Request):
    token=digest(request.cookies.get("runner_session",""))
    if not one("SELECT 1 FROM sessions WHERE token=? AND expires>?",(token,time.time())):
        raise HTTPException(401,"请登录管理面板")
    return token

class Login(BaseModel):
    username:str=Field(min_length=1,max_length=64)
    password:str=Field(max_length=1024)

@app.post("/api/login")
def login(body:Login,response:Response):
    if not check_credentials(body.username.strip(),body.password):
        raise HTTPException(401,"账号或密码错误")
    token=secrets.token_urlsafe(32)
    write("DELETE FROM sessions WHERE expires<=?",(time.time(),))
    write("INSERT INTO sessions VALUES(?,?)",(digest(token),time.time()+43200))
    response.set_cookie("runner_session",token,httponly=True,samesite="strict",max_age=43200)
    return {"ok":True}

from fastapi import APIRouter
api=APIRouter(prefix="/api",dependencies=[Depends(auth)])

@api.get("/account")
def account():
    return one("SELECT username FROM admin")

@api.post("/logout")
def logout(request:Request,response:Response):
    write("DELETE FROM sessions WHERE token=?",(digest(request.cookies["runner_session"]),))
    response.delete_cookie("runner_session")
    return {"ok":True}

class Config(BaseModel):
    name:str=Field(min_length=1,max_length=100)
    kind:str=Field(pattern="^(task|service)$")
    entry:str="main.py"
    args:list[str]=[]
    env:dict[str,str]={}
    port:int=Field(default=8000,ge=1,le=65535)
    host_port:int=Field(default=8000,ge=1,le=65535)

def save(pid,c,new=False):
    with LOCK:
        safe(project_dir(pid)/"code",c.entry)
        if not c.entry.endswith(".py"):
            raise HTTPException(422,"请选择 Python 入口文件")
        if any(not k.isidentifier() or "\0" in v for k,v in c.env.items()):
            raise HTTPException(422,"环境变量名或值无效")
        if new:
            add_project(pid,c.name,c.kind)
        get_project(pid)
        if c.kind=="service" and one("SELECT id FROM schedules WHERE pid=?",(pid,)):
            raise HTTPException(409,"有定时计划的项目需要保留任务类型")
        write("UPDATE projects SET name=?,kind=?,entry=?,args=?,env=?,port=?,host_port=? WHERE id=?",
              (c.name,c.kind,c.entry,json.dumps(c.args),json.dumps(c.env),c.port,c.host_port,pid))
    return get_project(pid)

@api.get("/projects")
def projects():
    return [get_project(p["id"]) for p in allrows("SELECT id FROM projects ORDER BY rowid")]

@api.post("/projects")
def create(c:Config):
    return save(uid(),c,True)

@api.put("/projects/{pid}")
def update(pid:str,c:Config):
    return save(pid,c)

@api.get("/projects/{pid}/files")
def tree(pid:str):
    get_project(pid)
    folder=project_dir(pid)/"code"
    return [str(p.relative_to(folder)) for p in sorted(folder.rglob("*")) if p.is_file()]

def editable(pid,path):
    get_project(pid)
    p=safe(project_dir(pid)/"code",path)
    if p.suffix.lower() not in EDIT:
        raise HTTPException(422,"请选择 Python 或文本配置文件")
    return p

class NewFile(BaseModel):
    path: str = Field(min_length=1,max_length=512)

@api.post("/projects/{pid}/files",status_code=201)
def new_file(pid: str, body: NewFile):
    with LOCK:
        name=body.path.strip()
        if not name or any(part in ("", ".", "..") for part in name.split("/")) or any(ord(c)<32 for c in name):
            raise HTTPException(422, "请输入项目内的相对文件路径")
        dest=editable(pid,name)
        try:
            dest.parent.mkdir(parents=True,exist_ok=True)
            with dest.open("x",encoding="utf8"):
                pass
        except (FileExistsError,NotADirectoryError,IsADirectoryError) as exc:
            raise HTTPException(409, "文件已存在，或路径与现有文件冲突") from exc
        except (OSError,ValueError) as exc:
            raise HTTPException(422, "无法创建文件，请检查路径和目录权限") from exc
    return {"path":name}

@api.get("/projects/{pid}/source")
def source(pid:str,path:str):
    p=editable(pid,path)
    if not p.is_file() or p.stat().st_size>2**20:
        raise HTTPException(422,"文件不存在或超过 1 MiB 编辑上限")
    try:
        return {"text":p.read_text(encoding="utf-8-sig")}
    except UnicodeError:
        raise HTTPException(422,"仅支持 UTF-8 文本")

class Document(BaseModel):
    text:str
@api.put("/projects/{pid}/source")
def edit(pid:str,path:str,b:Document):
    p=editable(pid,path)
    if len(b.text.encode())>2**20:
        raise HTTPException(413,"编辑上限为 1 MiB")
    with LOCK:
        p.parent.mkdir(parents=True,exist_ok=True)
        tmp=p.with_name("."+uid())
        tmp.write_text(b.text,encoding="utf8")
        tmp.replace(p)
    return {"ok":True}

@api.post("/projects/{pid}/upload")
def upload(pid:str,file:UploadFile=File(),deps:bool=False):
    get_project(pid)
    with LOCK:
        try:
            import_file(project_dir(pid),file,deps)
        except (UnicodeError,OSError) as exc:
            raise HTTPException(422,"导入失败："+str(exc)) from exc
    return {"ok":True}

@api.get("/projects/{pid}/deps")
def deps(pid:str):
    p=get_project(pid)
    folder=project_dir(pid)
    manifest=folder/"requirements.txt"
    return {"wheels":sorted(x.name for x in (folder/"wheels").glob("*.whl")),
            "requirements":manifest.read_text(encoding="utf-8-sig") if manifest.exists() else "",
            "active":p["dep"]}

@api.post("/projects/{pid}/install")
def install(pid:str):
    return {"id":engine.start(pid,install=True)}

@api.post("/projects/{pid}/run")
def run(pid:str,args:str=Form("null"),files:list[UploadFile]=File(default=[])):
    try:
        values=json.loads(args)
        if values is not None and (not isinstance(values,list) or not all(isinstance(s,str) for s in values)):
            raise ValueError()
    except ValueError:
        raise HTTPException(422,"参数应为字符串数组")
    return {"id":engine.start(pid,values,files)}

@api.post("/projects/{pid}/restart")
def restart(pid:str):
    return {"id":engine.restart(pid)}

@api.get("/runs")
def runs():
    return allrows("SELECT * FROM runs ORDER BY started DESC")

def find_run(rid):
    r=one("SELECT * FROM runs WHERE id=?",(rid,))
    if not r:
        raise HTTPException(404,"运行记录不存在")
    return r

class Retry(BaseModel):
    args: list[str]

def retry_options(rid):
    row = find_run(rid)
    project = get_project(row["pid"])
    if row["kind"] != "task" or not row["ended"] or row["status"] == "skipped" or project["kind"] != "task":
        raise HTTPException(409, "仅可重跑已结束的一次性任务")
    root = engine.run_dir(rid)
    folder = root/"input"
    manifest = root/"task.json"
    saved = json.loads(manifest.read_text(encoding="utf8")) if manifest.exists() else None
    names = saved["inputs"] if saved else sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []
    def available(name):
        return isinstance(name, str) and name not in ("", ".", "..") and Path(name).name == name and not (folder/name).is_symlink() and (folder/name).is_file()
    return {"pid": project["id"], "args": saved["args"] if saved else project["args"],
            "historical": saved is not None, "inputs": names, "missing": [n for n in names if not available(n)]}

@api.get("/runs/{rid}/rerun-options")
def options(rid: str):
    return retry_options(rid)

@api.post("/runs/{rid}/rerun")
def rerun(rid: str, body: Retry):
    with LOCK:
        config = retry_options(rid)
        if config["missing"]:
            raise HTTPException(409, "上次输入文件不完整，请进入项目重新选择文件")
        inputs = [engine.run_dir(rid)/"input"/name for name in config["inputs"]]
        return {"id": engine.start(config["pid"], body.args, reused=inputs)}

@api.get("/runs/{rid}/logs/download")
def full_log(rid: str):
    find_run(rid)
    path = engine.run_dir(rid)/"journal"/"console.log"
    if not path.is_file():
        raise HTTPException(404, "日志不存在")
    size = path.stat().st_size
    def chunks():
        remaining = size
        with path.open("rb") as stream:
            while remaining:
                block = stream.read(min(65536, remaining))
                if not block:
                    break
                remaining -= len(block)
                yield block
    return StreamingResponse(chunks(), media_type="text/plain", headers={
        "Content-Length": str(size), "Content-Disposition": f'attachment; filename="run-{rid}.log"'})

@api.post("/runs/{rid}/stop")
def stop(rid:str):
    engine.stop(rid)
    return {"ok":True}

@api.get("/runs/{rid}/outputs")
def outputs(rid:str):
    r=find_run(rid)
    folder=engine.run_dir(rid)/"output"
    if r["kind"]=="install":
        return []
    return [str(p.relative_to(folder)) for p in sorted(folder.rglob("*")) if not p.is_symlink() and p.is_file()]

@api.get("/runs/{rid}/download")
def download(rid:str,path:str):
    if find_run(rid)["kind"]=="install":
        raise HTTPException(404,"没有输出文件")
    p=safe(engine.run_dir(rid)/"output",path)
    if not p.is_file() or p.is_symlink():
        raise HTTPException(404,"文件不存在")
    return FileResponse(p,filename=p.name,media_type="application/octet-stream")

@api.get("/runs/{rid}/logs")
async def logs(rid:str,request:Request):
    find_run(rid)
    try:
        offset=max(0,int(request.headers.get("last-event-id","0")))
    except ValueError:
        offset=0
    async def events():
        pos=offset
        path=engine.run_dir(rid)/"journal/console.log"
        while not await request.is_disconnected():
            finished=find_run(rid)["ended"] is not None
            if path.is_file():
                with path.open("rb") as f:
                    f.seek(pos)
                    while chunk:=f.read(65536):
                        pos+=len(chunk)
                        yield f"id: {pos}\ndata: {base64.b64encode(chunk).decode()}\n\n"
                        await asyncio.sleep(0)
            if finished:
                yield "event: done\ndata: end\n\n"
                return
            yield ": heartbeat\n\n"
            await asyncio.sleep(1)
    return StreamingResponse(events(),media_type="text/event-stream",headers={"X-Accel-Buffering":"no"})

class Schedule(BaseModel):
    pid:str
    name:str=Field(min_length=1,max_length=100)
    cron:str

@api.get("/schedules")
def schedules():
    return allrows("SELECT * FROM schedules ORDER BY rowid DESC")

@api.post("/schedules")
def add_schedule(s:Schedule):
    with LOCK:
        if get_project(s.pid)["kind"]!="task":
            raise HTTPException(422,"定时任务请选择一次性项目")
        due=engine.next_due(s.cron)
        sid=uid()
        write("INSERT INTO schedules VALUES(?,?,?,?,1,?)",(sid,s.pid,s.name,s.cron,due))
    return {"id":sid}

@api.get("/schedule-preview")
def preview(cron: str):
    times = []
    for _ in range(3):
        times.append(engine.next_due(cron, times[-1] if times else None))
    return times

@api.put("/schedules/{sid}")
def update_schedule(sid: str, s: Schedule):
    with LOCK:
        old = one("SELECT * FROM schedules WHERE id=?", (sid,))
        if not old:
            raise HTTPException(404, "计划不存在")
        if old["pid"] != s.pid:
            raise HTTPException(422, "编辑计划需保留关联项目")
        due = engine.next_due(s.cron)
        write("UPDATE schedules SET name=?,cron=?,due=? WHERE id=?", (s.name,s.cron,due,sid))
    return {"id":sid}

@api.post("/schedules/{sid}/{action}")
def schedule_action(sid:str,action:str):
    with LOCK:
        s=one("SELECT * FROM schedules WHERE id=?",(sid,))
        if not s:
            raise HTTPException(404,"计划不存在")
        if action=="run":
            return {"id":engine.start(s["pid"],sid=sid)}
        if action not in ("pause","enable"):
            raise HTTPException(422,"未知操作")
        write("UPDATE schedules SET enabled=?,due=? WHERE id=?",(action=="enable",engine.next_due(s["cron"]),sid))
    return {"ok":True}

from firewall import router as firewall_router
api.include_router(firewall_router)
app.include_router(api)
app.mount("/",StaticFiles(directory="static",html=True),name="web")
