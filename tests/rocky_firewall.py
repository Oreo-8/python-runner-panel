"""Run only in the disposable Rocky guest, after install.sh. Uses real network namespaces."""
import http.server
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
import requests

if not Path("/var/tmp/prp-disposable-firewall-test").exists():
    raise SystemExit("This test requires a dedicated disposable VM")
panel = os.environ.get("PRP_TEST_PANEL_CONTAINER","python-runner-panel-1")
url = "http://127.0.0.1:8088/api"
session = requests.Session()
def call(method,path,**kwargs):
    res=session.request(method,url+path,timeout=40,**kwargs)
    res.raise_for_status()
    return res.json()
def cmd(*args):
    return subprocess.check_output(args,text=True,stderr=subprocess.STDOUT).strip()
def rules(): return call("GET","/firewall")
def trial(rows):
    status=rules()
    candidate={"rules":rows,"revision":status["revision"]}
    call("POST","/firewall/preview",json=candidate)
    call("POST","/firewall/trial",json=candidate)
    return rules()["pending"]["token"]
def action(op,token): return call("POST","/firewall/"+op,json={"token":token})
def login():
    call("POST","/login",json={"username":"admin","password":Path(os.environ["PRP_TEST_PASSWORD_FILE"]).read_text().strip()})
def probe(i,port,ipv6=False,udp=False):
    addr=("fd42:7072:700:1::1" if ipv6 else "10.44.1.1")
    code=("import socket,sys;s=socket.socket(%d,%d);s.settimeout(1);s.connect((sys.argv[1],int(sys.argv[2])));"
          % (socket.AF_INET6 if ipv6 else socket.AF_INET,socket.SOCK_DGRAM if udp else socket.SOCK_STREAM))
    if udp: code+="s.send(b'ping');assert s.recv(16)==b'pong'"
    proc=subprocess.run(["ip","netns","exec",f"prp-qa{i}","python3","-c",code,addr,str(port)],capture_output=True)
    return proc.returncode==0
def rule(port,sources,zone="",protocol="tcp"):
    return dict(address="*",protocol=protocol,port=port,sources=sources,zone=zone,note="隔离 VM 验收")
def network(i):
    ns=f"prp-qa{i}";outer=f"prpqa{i}"
    cmd("ip","netns","add",ns)
    cmd("ip","link","add",outer,"type","veth","peer","name","ethqa","netns",ns)
    for prefix,ip1,ip2 in [("",f"10.44.{i}.1/24",f"10.44.{i}.2/24"),("-6",f"fd42:7072:700:{i}::1/64",f"fd42:7072:700:{i}::2/64")]:
        flag=[prefix] if prefix else []
        cmd("ip",*flag,"addr","add",ip1,"dev",outer)
        cmd("ip","-n",ns,*flag,"addr","add",ip2,"dev","ethqa")
    cmd("ip","link","set",outer,"up")
    cmd("ip","-n",ns,"link","set","ethqa","up")
    cmd("ip","-n",ns,"link","set","lo","up")
    cmd("ip","-n",ns,"route","add","default","via",f"10.44.{i}.1")
    cmd("ip","-n",ns,"-6","route","add","default","via",f"fd42:7072:700:{i}::1")
    cmd("firewall-cmd","--zone=public","--add-interface="+outer)
def serve_udp():
    sock=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);sock.bind(("",17652))
    while True:
        _,peer=sock.recvfrom(128);sock.sendto(b"pong",peer)
class HTTP6(http.server.ThreadingHTTPServer):
    address_family=socket.AF_INET6
if sys.argv[1:]==["--after-reboot"]:
    login()
    state=rules()
    assert state["pending"] is None and len(state["rules"])==3
    for i in [1,2]: network(i)
    try:
        assert probe(1,15558) and not probe(2,15558)
        print("PASS full VM reboot, confirmed allowlist and CAD endpoint restored",flush=True)
    finally:
        for i in [1,2]: cmd("ip","netns","del",f"prp-qa{i}")
    sys.exit(0)
login()
assert cmd("getenforce")=="Enforcing"
assert not rules()["rules"] and not rules()["pending"]
for i in [1,2]: network(i)
try:
    threading.Thread(target=HTTP6(("::",17651),http.server.SimpleHTTPRequestHandler).serve_forever,daemon=True).start()
    threading.Thread(target=serve_udp,daemon=True).start()
    service=call("POST","/projects/cad/run")["id"]
    time.sleep(2)
    assert probe(1,15558) and probe(2,15558),"published port must work for both before trial"
    sources=["10.44.1.2","fd42:7072:700:1::2"]
    selected=[rule(15558,sources),rule(17651,sources,"public"),rule(17652,["10.44.1.2"],"public","udp")]
    token=trial(selected)
    action("confirm",token)
    for port in (15558,17651):
        assert probe(1,port) and not probe(2,port),(port,"IPv4 allowlist")
    assert probe(1,17651,True) and not probe(2,17651,True),"IPv6 allowlist"
    assert probe(1,17652,udp=True) and not probe(2,17652,udp=True),"UDP allowlist"
    print("PASS two independent source networks, host TCP/UDP, IPv6, Docker 15558 -> 5058",flush=True)
    token=trial([]);assert probe(2,15558);action("rollback",token)
    assert not probe(2,15558),"manual rollback"
    token=trial(selected+[rule(8088,["192.0.2.22"])])
    assert not probe(1,8088)
    cmd("docker","stop",panel)
    try:
        end=time.monotonic()+135
        # Check the host-owned deadline independently of the panel.
        while time.monotonic()<end:
            state=json.loads(Path("/var/lib/python-runner-firewall/state.json").read_text())
            if not state["pending"]:break
            time.sleep(1)
        assert not state["pending"] and state["history"][-1]["actor"]=="超时自动恢复"
    finally:cmd("docker","start",panel)
    for _ in range(30):
        if probe(1,8088):break
        time.sleep(1)
    assert probe(1,8088)
    cmd("systemctl","restart","docker")
    for _ in range(30):
        try:
            if rules()["rules"] and probe(1,15558):break
        except requests.RequestException:pass
        time.sleep(1)
    assert probe(1,15558) and not probe(2,15558)
    print("PASS manual rollback, 120 s autonomous rollback with panel stopped, Docker restart",flush=True)
finally:
    for i in [1,2]:
        subprocess.run(["ip","netns","del",f"prp-qa{i}"],check=False)
