"""Check service upgrade fallback and overdue schedules in the disposable acceptance environment."""
import os
import subprocess
import time
from pathlib import Path
from urllib.parse import urlparse
import requests

root=os.environ.get("PRP_TEST_URL","http://127.0.0.1:8088")+"/api"
panel_container=os.environ["PRP_TEST_PANEL_CONTAINER"]
s=requests.Session()
def api(method,path,**kw):
    r=s.request(method,root+path,timeout=20,**kw)
    r.raise_for_status()
    return r.json()
api("POST","/login",json={"username":os.getenv("PRP_TEST_USERNAME","admin"),"password":Path(os.environ["PRP_TEST_PASSWORD_FILE"]).read_text().strip()})
project=next(p for p in api("GET","/projects") if p["id"]=="cad")
old=next(r for r in api("GET","/runs") if r["pid"]=="cad" and not r["ended"])
api("PUT","/projects/cad",json={**project,"host_port":urlparse(root).port or 80})
bad=api("POST","/projects/cad/restart")["id"]
rows=api("GET","/runs")
assert next(r for r in rows if r["id"]==bad)["status"]=="failed"
assert next(r for r in rows if r["id"]==old["id"])["status"]=="running"
api("PUT","/projects/cad",json=project)
new=api("POST","/projects/cad/restart")["id"]
assert new!=old["id"]
url=os.environ.get("PRP_TEST_CAD","http://127.0.0.1:5058/api/convert")
for _ in range(25):
    try:
        if requests.post(url,timeout=3).status_code==400:break
    except requests.ConnectionError:pass
    time.sleep(.4)
else:raise AssertionError("restored CAD endpoint unavailable")
print("Service restart adopted new run; occupied port rollback restored old instance.",flush=True)
plan=api("POST","/schedules",json={"pid":"text","name":"停机窗口验收","cron":"* * * * *"})["id"]
due=next(x["due"] for x in api("GET","/schedules") if x["id"]==plan)
subprocess.run(["docker","stop",panel_container],check=True,stdout=subprocess.DEVNULL)
try:
    time.sleep(max(0,due+2-time.time()))
finally:
    subprocess.run(["docker","start",panel_container],check=True,stdout=subprocess.DEVNULL)
for _ in range(40):
    try:
        plans=api("GET","/schedules")
        break
    except requests.RequestException:time.sleep(.5)
else:raise AssertionError("panel did not recover")
assert next(p["due"] for p in plans if p["id"]==plan)>time.time()
assert not any(r["sid"]==plan for r in api("GET","/runs"))
api("POST",f"/schedules/{plan}/pause")
assert next(r for r in api("GET","/runs") if r["id"]==new)["status"]=="running"
print("Offline schedule missed while panel stopped: zero backfilled runs; next due advanced.",flush=True)
