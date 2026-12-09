"""Run on a disposable Linux installation. PRP_TEST_PRIVATE_STEP is optional."""
import io
import json
import os
from pathlib import Path
import struct
import subprocess
import time
import zipfile
from urllib.parse import urlparse

import requests

URL=os.environ.get("PRP_TEST_URL","http://127.0.0.1:8088")
CAD=os.environ.get("PRP_TEST_CAD","http://127.0.0.1:5058/api/convert")
panel_container=os.environ["PRP_TEST_PANEL_CONTAINER"]
ROOT=Path(__file__).resolve().parents[1]
s=requests.Session()

def api(method,path,**kw):
    r=s.request(method,URL+"/api"+path,timeout=45,**kw)
    assert r.ok,(r.status_code,r.text)
    return r.json()

def getrun(rid):
    return next(r for r in api("GET","/runs") if r["id"]==rid)

def wait(rid,status):
    for _ in range(120):
        row=getrun(rid)
        if row["ended"]:
            assert row["status"]==status,row
            return row
        time.sleep(.5)
    raise TimeoutError(rid)

def run(pid,args=None,files=None):
    return api("POST",f"/projects/{pid}/run",data={"args":json.dumps(args)},files=files)["id"]

def upload(pid,name,data,deps=False):
    return api("POST",f"/projects/{pid}/upload",params={"deps":str(deps).lower()},files={"file":(name,data)})

def zipped(files):
    b=io.BytesIO()
    with zipfile.ZipFile(b,"w") as z:
        for name,data in files.items():
            z.writestr(name,data)
    return b.getvalue()

def message(text):
    print(text,flush=True)

def cad(path,count):
    for _ in range(30):
        try:
            with path.open("rb") as f:
                res=requests.post(CAD,files={"file":(path.name,f)},timeout=150)
            break
        except requests.ConnectionError:
            time.sleep(.5)
    else:
        raise TimeoutError("STEP API")
    assert res.ok,(res.status_code,res.text[:300])
    glb=res.content
    assert glb[:4]==b"glTF" and len(glb)==struct.unpack_from("<I",glb,8)[0]
    length=struct.unpack_from("<I",glb,12)[0]
    scene=json.loads(glb[20:20+length])
    reachable=set()
    def visit(idx):
        if idx in reachable:return
        reachable.add(idx)
        for child in scene["nodes"][idx].get("children",[]):visit(child)
    for idx in scene["scenes"][scene.get("scene",0)]["nodes"]:visit(idx)
    parts=[scene["nodes"][idx] for idx in reachable if "mesh" in scene["nodes"][idx]]
    assert len(parts)==count and all(scene["meshes"][p["mesh"]]["primitives"] for p in parts)
    message(f"CAD {path.name}: {path.stat().st_size} bytes → {len(glb)} bytes, {res.headers['X-Conversion-Ms']} ms, {count} independently addressable mesh nodes")

assert requests.get(URL+"/api/projects").status_code==401
api("POST","/login",json={"username":os.getenv("PRP_TEST_USERNAME","admin"),"password":Path(os.environ["PRP_TEST_PASSWORD_FILE"]).read_text().strip()})
assert requests.get(URL).status_code==200
service=run("cad")
pid=api("POST","/projects",json={"name":"验收脚本","kind":"task","entry":"src/main.py"})["id"]
script="""import os,time,sys
from pathlib import Path
from packaging.version import Version
print('第一行',flush=True)
time.sleep(float(sys.argv[1]))
print('第二行', file=sys.stderr)
out=Path(os.environ['RUN_OUTPUT_DIR'])/'result.txt'
out.write_text(str(Version('1.2.0'))+' '+(Path(os.environ['RUN_INPUT_DIR'])/'a.txt').read_text())
"""
upload(pid,"code.zip",zipped({"src/main.py":script,"config.json":"{}"}))
assert set(api("GET",f"/projects/{pid}/files"))=={"src/main.py","config.json"}
wheel=next((ROOT/"build/wheels").glob("packaging-*.whl"))
upload(pid,"wheelhouse.zip",zipped({wheel.name:wheel.read_bytes(),"requirements.txt":"packaging==26.4"}),True)
install=api("POST",f"/projects/{pid}/install")["id"]
wait(install,"success")
upload(pid,"requirements.txt",b"missing-prp-example==1",True)
bad=api("POST",f"/projects/{pid}/install")["id"]
wait(bad,"failed")
assert api("GET",f"/projects/{pid}/deps")["active"]==install
wrong=s.post(URL+f"/api/projects/{pid}/upload?deps=true",files={"file":("sample-1-cp312-cp312-win_amd64.whl",b"test")})
assert wrong.status_code==422 and "平台" in wrong.text
message("Verified ZIP project import, wheel installation, incompatible platform and failed install rollback")
payload={"files":("a.txt","测试内容".encode())}
first=run(pid,["15"],payload)
second=run(pid,["45"],payload)
a=api("GET","/runs")
assert all(any(r["id"]==x and r["status"]=="running" for r in a) for x in [first,second,service])
logpath=URL+f"/api/runs/{first}/logs"
with s.get(logpath,stream=True,timeout=20) as response:
    lines=response.iter_lines(chunk_size=1)
    offset=int(next(line for line in lines if line.startswith(b"id: ")).split()[1])
    assert next(lines).startswith(b"data: ")
api("POST",f"/runs/{second}/stop")
assert wait(second,"stopped")["exit_code"] is not None
api("PUT",f"/projects/{pid}/source",params={"path":"src/main.py"},json={"text":"raise RuntimeError('QA traceback')"})
subprocess.run(["docker","restart",panel_container],check=True,stdout=subprocess.DEVNULL)
for _ in range(60):
    try:
        if s.get(URL+"/api/projects",timeout=2).ok:break
    except requests.ConnectionError:pass
    time.sleep(.5)
wait(first,"success")
assert getrun(service)["status"]=="running"
import base64
resume=s.get(logpath,headers={"Last-Event-ID":str(offset)},timeout=10)
replayed=b"".join(base64.b64decode(x[6:]) for x in resume.content.splitlines() if x.startswith(b"data: ") and x!=b"data: end").decode()
assert "第二行" in replayed and "第一行" not in replayed
assert s.get(URL+f"/api/runs/{first}/download",params={"path":"result.txt"}).content.decode()=="1.2.0 测试内容"
assert wait(run(pid,[]),"failed")["exit_code"]==1
message("Verified three concurrent containers, stop isolation, code snapshots, SSE resume, panel restart, traceback and output download")
conf=api("POST","/projects",json={"name":"端口冲突","kind":"service","port":5058,"host_port":urlparse(CAD).port or 80})
upload(conf["id"],"main.py",b"print(1)")
assert "端口" in wait(run(conf["id"]),"failed")["reason"]
cad(ROOT/"examples/cad/bracket-assembly.step",2)
if os.environ.get("PRP_TEST_PRIVATE_STEP"):
    cad(Path(os.environ["PRP_TEST_PRIVATE_STEP"]),52)
text=next(p for p in api("GET","/projects") if p["id"]=="text")
api("PUT","/projects/text",json={**text,"args":["--delay","70"]})
sid=api("POST","/schedules",json={"pid":"text","name":"重叠计划","cron":"* * * * *"})["id"]
manual=api("POST",f"/schedules/{sid}/run")["id"]
for _ in range(68):
    if any(r["sid"]==sid and r["status"]=="skipped" for r in api("GET","/runs")):break
    time.sleep(1)
else:raise AssertionError("未记录自动触发的重叠计划")
api("POST",f"/schedules/{sid}/pause")
assert not next(x for x in api("GET","/schedules") if x["id"]==sid)["enabled"]
api("POST",f"/schedules/{sid}/enable")
api("POST",f"/schedules/{sid}/pause")
api("POST",f"/runs/{manual}/stop")
message("Verified real minute cron trigger, overlap skip, pause and resume")
