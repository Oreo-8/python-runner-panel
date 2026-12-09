import json
import os
from pathlib import Path
import shutil
import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import docker
from croniter import croniter
from fastapi import HTTPException
from store import DATA, IMAGE, LOCK, VOLUME, allrows, get_project, one, project_dir, uid, write

TZ = ZoneInfo("Asia/Shanghai")
ACTIVE = ("queued","running","stopping")
client = None
shutdown = threading.Event()

def next_due(expr, now=None):
    if len(expr.split()) != 5 or not croniter.is_valid(expr):
        raise HTTPException(422,"请输入有效的五段式 Cron 表达式")
    try:
        return croniter(expr, datetime.fromtimestamp(now or time.time(), TZ)).get_next(datetime).timestamp()
    except (ValueError, OverflowError) as exc:
        raise HTTPException(422,"该表达式没有可用的下次执行时间") from exc

def run_dir(rid):
    return DATA/"runs"/rid

def volume(path, dest, writable=False):
    m = docker.types.Mount(dest,VOLUME,type="volume",read_only=not writable)
    m["VolumeOptions"] = {"NoCopy":True, "Subpath":str(path.relative_to(DATA))}
    return m

def terminal(rid,status,code=None,reason=""):
    write("UPDATE runs SET status=?,exit_code=?,ended=?,reason=? WHERE id=?",
          (status,code,time.time(),reason,rid))

def record(p,kind,sid):
    rid=uid()
    root=run_dir(rid)
    for sub in ("code","input","output","journal"):
        (root/sub).mkdir(parents=True)
    os.chown(root/"output",10001,10001)
    logfile=root/"journal/console.log"
    logfile.touch()
    os.chown(logfile,10001,10001)
    write("INSERT INTO runs VALUES(?,?,?,?,?,?,NULL,NULL,?,?)",
          (rid,p["id"],p["name"],kind,"queued",time.time(),sid,""))
    return rid

def append(rid,message):
    with (run_dir(rid)/"journal/console.log").open("a",encoding="utf8") as f:
        f.write(message+"\n")

def start(pid, args=None, uploads=(), install=False, sid=None, reused=()):
    with LOCK:
        p=get_project(pid)
        kind="install" if install else p["kind"]
        active=allrows("SELECT * FROM runs WHERE pid=? AND status IN ('queued','running','stopping')",(pid,))
        if kind in ("install","service") and any(row["kind"]==kind for row in active):
            raise HTTPException(409,"已有实例运行中。请先停止服务或等待安装完成。")
        rid=record(p,kind,sid)
        if sid and any(row["sid"]==sid for row in active):
            msg="上一次定时运行尚未结束"
            terminal(rid,"skipped",reason=msg)
            append(rid,msg)
            return rid
        root=run_dir(rid)
        src=project_dir(pid)
        container=None
        try:
            mounts=[volume(root/"journal","/journal",True)]
            env={"PYTHONUNBUFFERED":"1", "HOME":"/tmp"}
            options={}
            if install:
                if not (src/"requirements.txt").is_file():
                    raise ValueError("请先上传 requirements.txt，并导入所需的 Linux wheel")
                shutil.copytree(src/"wheels",root/"wheels")
                shutil.copyfile(src/"requirements.txt",root/"code/requirements.txt")
                mounts += [volume(root/"wheels","/wheels"),volume(root/"code","/app"),volume(root/"output","/deps",True)]
                command=["-m","pip","--disable-pip-version-check","install","--no-cache-dir","--ignore-installed","--no-index","--find-links=/wheels","--only-binary=:all:","--target=/deps","-r","/app/requirements.txt"]
            else:
                from files import safe, copy_input
                values = p["args"] if args is None else args
                if kind == "task":
                    names = [f.filename for f in uploads] + [f.name for f in reused]
                    (root/"task.json").write_text(json.dumps({"args": values, "inputs": names}), encoding="utf8")
                for source in reused:
                    shutil.copyfile(source, root/"input"/source.name)
                if not safe(src/"code",p["entry"]).is_file():
                    raise ValueError("入口文件不存在，请在项目设置中选择有效的 .py 文件")
                shutil.copytree(src/"code",root/"code",dirs_exist_ok=True)
                for upload in uploads:
                    copy_input(upload,root/"input")
                mounts += [volume(root/"code","/app"),volume(root/"input","/input"),volume(root/"output","/output",True)]
                env.update(p["env"])
                env.update(RUN_INPUT_DIR="/input",RUN_OUTPUT_DIR="/output",PYTHONDONTWRITEBYTECODE="1")
                if p["dep"]=="builtin":
                    env["PYTHONPATH"]="/opt/cad"
                elif p["dep"]:
                    mounts.append(volume(run_dir(p["dep"])/"output","/deps"))
                    env["PYTHONPATH"]="/deps"
                command=["/app/"+p["entry"],*values]
                if kind=="service":
                    options.update(ports={f'{p["port"]}/tcp':(os.getenv("SERVICE_BIND","0.0.0.0"),p["host_port"])},
                                   restart_policy={"Name":"unless-stopped"})
            if kind!="service":
                options["network_mode"]="none"
            container=client.containers.create(IMAGE,command=command,name="py-panel-"+rid,
                labels={"prp.volume":VOLUME,"prp.run":rid},environment=env,mounts=mounts,
                working_dir="/app",user="10001:10001",read_only=True,init=True,
                tmpfs={"/tmp":"rw,nosuid,nodev,size=768m,mode=1777"},cap_drop=["ALL"],
                security_opt=["no-new-privileges"],pids_limit=256,mem_limit="2g",**options)
            container.start()
            write("UPDATE runs SET status='running' WHERE id=?",(rid,))
        except Exception as exc:
            message=str(exc)
            if "port is already allocated" in message or "address already in use" in message:
                message="宿主机端口已占用，请修改项目的映射端口。 "+message
            append(rid,message)
            terminal(rid,"failed",reason=message)
            if container:
                container.remove(force=True)
        return rid

def reconcile():
    with LOCK:
        active=allrows("SELECT * FROM runs WHERE status IN ('queued','running','stopping')")
        containers={c.labels.get("prp.run"):c for c in client.containers.list(all=True,filters={"label":"prp.volume="+VOLUME})}
        for row in active:
            rid=row["id"]
            c=containers.get(rid)
            if not c:
                terminal(rid,"failed",reason="未找到关联容器，请查看 Docker 运行情况")
                continue
            state=c.attrs["State"]
            if state["Status"] in ("running","restarting","paused"):
                if row["status"]=="queued":
                    write("UPDATE runs SET status='running' WHERE id=?",(rid,))
                elif row["status"]=="stopping":
                    c.stop(timeout=3)
                continue
            code=state["ExitCode"]
            reason=state.get("Error","")
            if state["Status"]=="created":
                code,reason=1,"容器创建后未成功启动，请检查端口和挂载权限"
            if state.get("OOMKilled"):
                reason="超过容器内存限制"
            status="stopped" if row["status"]=="stopping" else ("failed" if code else "success")
            if row["kind"]=="install" and status=="success":
                write("UPDATE projects SET dep=? WHERE id=?",(rid,row["pid"]))
            if status=="failed" and not reason:
                reason="依赖安装失败，请检查日志中的包名、版本及 Linux x86_64 / CPython 3.12 标签" if row["kind"]=="install" else f"程序退出码 {code}，请查看日志"
            terminal(rid,status,code,reason)
        for rid,c in containers.items():
            if one("SELECT id FROM runs WHERE id=? AND ended IS NOT NULL",(rid,)):
                c.remove(force=True)

def stop(rid):
    with LOCK:
        row=one("SELECT * FROM runs WHERE id=?",(rid,))
        if not row or row["status"] not in ACTIVE:
            raise HTTPException(409,"该实例已经结束")
        write("UPDATE runs SET status='stopping' WHERE id=?",(rid,))
        try:
            client.containers.get("py-panel-"+rid).stop(timeout=5)
        except docker.errors.NotFound:
            pass
        reconcile()

def restart(pid):
    with LOCK:
        if get_project(pid)["kind"]!="service":
            raise HTTPException(422,"仅支持重启服务")
        row=one("SELECT * FROM runs WHERE pid=? AND kind='service' AND ended IS NULL",(pid,))
        if not row:
            return start(pid)
        old=client.containers.get("py-panel-"+row["id"])
        old.stop(timeout=5)
        write("UPDATE runs SET status='stopped',ended=? WHERE id=?",(time.time(),row["id"]))
        try:
            rid=start(pid)
            if find_status(rid)=="failed":
                old.start()
                write("UPDATE runs SET status='running',ended=NULL WHERE id=?",(row["id"],))
                append(rid,"启动失败，已恢复上一版服务")
            else:
                old.reload()
                terminal(row["id"],"stopped",old.attrs["State"]["ExitCode"])
            return rid
        except Exception:
            old.start()
            write("UPDATE runs SET status='running',ended=NULL WHERE id=?",(row["id"],))
            raise

def find_status(rid):
    return one("SELECT status FROM runs WHERE id=?",(rid,))["status"]

def tick():
    now=time.time()
    with LOCK:
        for s in allrows("SELECT * FROM schedules WHERE enabled=1 AND due<=?",(now,)):
            write("UPDATE schedules SET due=? WHERE id=?",(next_due(s["cron"],now),s["id"]))
            if now-s["due"]<60:
                start(s["pid"],sid=s["id"])

def monitor():
    while not shutdown.wait(1):
        try:
            reconcile()
            tick()
        except Exception as exc:
            print("调度或 Docker 状态同步失败",exc,flush=True)

def boot():
    global client
    client=docker.from_env(version="auto")
    reconcile()
    for s in allrows("SELECT * FROM schedules WHERE enabled=1 AND due<=?",(time.time(),)):
        write("UPDATE schedules SET due=? WHERE id=?",(next_due(s["cron"]),s["id"]))
    threading.Thread(target=monitor,daemon=True).start()
