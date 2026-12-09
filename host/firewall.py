#!/usr/bin/env python3
"""Manage only Python Runner's inbound allowlists. Runs on the Linux host."""
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import socketserver
import subprocess
import sys
import tempfile
import time
import uuid

STATE = Path("/var/lib/python-runner-firewall/state.json")
SOCKET = Path("/run/python-runner-firewall/control.sock")
TABLE = "prp_ingress"

def command(*argv, stdin=None):
    result = subprocess.run(argv, input=stdin, text=True, capture_output=True, timeout=8)
    if result.returncode:
        raise ValueError((result.stderr or result.stdout or "操作失败").strip()[:800])
    return result.stdout.strip()

def zones():
    return command("firewall-cmd", "--get-zones").split()

def validate(rows):
    if not isinstance(rows, list) or len(rows) > 128:
        raise ValueError("最多托管 128 个端口")
    valid_zones = zones()
    result = []
    for row in rows:
        protocol, port = row["protocol"], row["port"]
        if protocol not in ("tcp","udp") or type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("协议或端口无效")
        target = row["address"]
        if target != "*":
            target = str(ipaddress.ip_address(target))
        if "%" in target:
            raise ValueError("请选择无接口后缀的地址")
        zone = row.get("zone","")
        if zone and zone not in valid_zones:
            raise ValueError("请选择现有防火墙区域")
        if not isinstance(row["sources"], list) or not 1 <= len(row["sources"]) <= 64:
            raise ValueError("请填写 1 至 64 个来源地址或网段")
        sources = sorted({str(ipaddress.ip_network(src, strict=True)) for src in row["sources"]})
        if any("%" in src for src in sources):
            raise ValueError("来源不能包含接口后缀")
        if target != "*" and any(ipaddress.ip_network(src).version != ipaddress.ip_address(target).version for src in sources):
            raise ValueError("来源与监听地址的 IP 版本不一致")
        note = row.get("note","")
        if not isinstance(note,str) or len(note)>120:
            raise ValueError("备注最多 120 字")
        for old in result:
            if (protocol,port)!=(old["protocol"],old["port"]):
                continue
            other=old["address"]
            if target=="*" or other=="*" or target==other:
                raise ValueError("同一端口的监听地址重叠")
            a,b=ipaddress.ip_address(target),ipaddress.ip_address(other)
            if a.version==b.version and (a.is_unspecified or b.is_unspecified):
                raise ValueError("同一端口的监听地址重叠")
        result.append(dict(address=target,protocol=protocol,port=port,zone=zone,sources=sources,note=note))
    return result

def family_match(address):
    if address=="*":
        return ""
    a=ipaddress.ip_address(address)
    family="ip" if a.version==4 else "ip6"
    if a.is_unspecified:
        return "meta nfproto "+("ipv4" if a.version==4 else "ipv6")
    return f"{family} daddr {a}"

def nft_apply(rows):
    # The whole replacement is a single nft transaction, before destination NAT.
    prefix=f"inet {TABLE}"
    lines=[f"add table {prefix}", f"delete table {prefix}"]
    if rows:
        lines.extend([f"add table {prefix}",
            f"add chain {prefix} inbound {{ type filter hook prerouting priority -105; policy accept; }}",
            f'add rule {prefix} inbound iifname "lo" return',
            f"add rule {prefix} inbound ct state established,related return"])
    for row in rows:
        match=f'add rule {prefix} inbound fib daddr type local {family_match(row["address"])} {row["protocol"]} dport {row["port"]}'
        for src in row["sources"]:
            family="ip" if ":" not in src else "ip6"
            lines.append(f"{match} {family} saddr {src} return")
        lines.append(match+" drop")
    command("nft","-f","-",stdin="\n".join(lines)+"\n")

def allowances(rows):
    rules=set()
    for row in rows:
        if not row["zone"]:
            continue
        for src in row["sources"]:
            fam="ipv6" if ":" in src else "ipv4"
            dest=row["address"]
            dst="" if dest=="*" or ipaddress.ip_address(dest).is_unspecified else f' destination address="{dest}"'
            rich=(f'rule family="{fam}" priority="-12501" source address="{src}"{dst} '
                  f'port port="{row["port"]}" protocol="{row["protocol"]}" accept')
            rules.add((row["zone"],rich))
    return rules

def firewalld_has(zone,rule):
    proc=subprocess.run(["firewall-cmd","--zone="+zone,"--query-rich-rule="+rule],capture_output=True,text=True,timeout=8)
    if proc.returncode not in (0,1):
        raise ValueError(proc.stderr.strip() or "无法查询 firewalld")
    return proc.returncode==0

def save(state):
    STATE.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile("w",dir=STATE.parent,delete=False) as out:
        json.dump(state,out,ensure_ascii=False)
        out.flush()
        os.fsync(out.fileno())
    os.replace(out.name,STATE)
    fd=os.open(STATE.parent,os.O_RDONLY)
    try: os.fsync(fd)
    finally: os.close(fd)

def load():
    if STATE.exists():
        return json.loads(STATE.read_text())
    return dict(rules=[],pending=None,owned=[],history=[],revision=0)

def apply(state,rows):
    owned={tuple(x) for x in state["owned"]}
    wanted=allowances(rows)
    # Drop unwanted sources before opening any new firewalld allowance.
    # Remove stale zone allowances before relaxing the old ingress filter.
    for zone,rule in sorted(owned-wanted):
        if firewalld_has(zone,rule):
            command("firewall-cmd","--zone="+zone,"--remove-rich-rule="+rule)
        owned.remove((zone,rule))
        state["owned"]=sorted(owned)
        save(state)
    nft_apply(rows)
    for zone,rule in sorted(wanted):
        if not firewalld_has(zone,rule):
            owned.add((zone,rule))
            state["owned"]=sorted(owned)
            save(state)
            command("firewall-cmd","--zone="+zone,"--add-rich-rule="+rule)

def audit(state,actor,action,rows,detail=""):
    state["history"]=(state["history"]+[dict(time=time.time(),actor=actor,action=action,
        before=state["rules"],after=rows,detail=detail)])[-100:]

def rollback(state,actor):
    pending=state["pending"]
    try:
        apply(state,state["rules"])
    except Exception:
        # Keep management reachable even if firewalld went offline mid-trial.
        nft_apply(state["rules"])
        raise
    audit(state,actor,"已回滚",pending["rules"])
    state.update(pending=None,revision=state["revision"]+1)
    save(state)

def listeners():
    rows=[]
    for line in command("ss","-H","-lnutp").splitlines():
        parts=line.split()
        if len(parts)<5: continue
        addr,sep,port=parts[4].rpartition(":")
        if not sep or not port.isdigit(): continue
        name=re.search(r'users:\(\("([^"]+)"',line)
        rows.append(dict(protocol=parts[0],address=addr.strip("[]").split("%")[0],port=int(port),
                         name=name.group(1) if name else "宿主机"))
    return rows

def handle(req):
    state=load()
    actor=str(req.get("actor","管理员"))[:64]
    op=req.get("action")
    if state["pending"] and time.time()>=state["pending"]["until"]:
        rollback(state,"超时自动恢复")
    if op=="status":
        return dict(**state,zones=zones(),defaultZone=command("firewall-cmd","--get-default-zone"),listeners=listeners())
    if op in ("confirm","rollback"):
        pending=state["pending"]
        if not pending or pending["token"]!=req.get("token"):
            raise ValueError("试用已结束，请刷新")
        if op=="rollback":
            rollback(state,actor)
        else:
            audit(state,actor,"已确认",pending["rules"])
            state.update(rules=pending["rules"],pending=None,revision=state["revision"]+1)
            save(state)
        return {"ok":True}
    if op not in ("preview","trial"):
        raise ValueError("不支持的操作")
    if state["pending"] or state["revision"]!=req.get("revision"):
        raise ValueError("规则已变化或正在试用，请刷新")
    rows=validate(req["rules"])
    if rows==state["rules"]:
        raise ValueError("没有待应用的变更")
    if op=="preview": return {"rules":rows}
    state["pending"]=dict(token=uuid.uuid4().hex,until=time.time()+120,rules=rows)
    audit(state,actor,"开始试用",rows)
    save(state)
    try:
        apply(state,rows)
    except Exception as exc:
        audit(state,actor,"应用失败",rows,str(exc))
        save(state)
        rollback(state,"应用失败自动恢复")
        raise
    return {"ok":True}

class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.request.settimeout(2)
        try:
            data=self.rfile.readline(262145)
            if len(data)>262144: raise ValueError("请求过大")
            result={"ok":True,"data":handle(json.loads(data))}
        except Exception as exc:
            result={"ok":False,"error":str(exc)[:800]}
        self.wfile.write(json.dumps(result,ensure_ascii=False).encode()+b"\n")

def serve():
    state=load()
    if state["pending"]: rollback(state,"助手重启恢复")
    elif state["rules"] or state["owned"]: apply(state,state["rules"])
    SOCKET.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    SOCKET.unlink(missing_ok=True)
    with socketserver.UnixStreamServer(str(SOCKET),Handler) as server:
        os.chmod(SOCKET,0o600)
        server.timeout=0.5
        checked=time.monotonic()
        while True:
            server.handle_request()
            state=load()
            pending=state["pending"]
            if pending and time.time()>=pending["until"]:
                rollback(state,"超时自动恢复")
            elif time.monotonic()-checked>=15:
                checked=time.monotonic()
                rows=pending["rules"] if pending else state["rules"]
                if rows: apply(state,rows)

if __name__=="__main__":
    if sys.argv[1:]==["rollback"]:
        def local_request(data):
            with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as sock:
                sock.connect(str(SOCKET))
                sock.sendall(json.dumps(data).encode()+b"\n")
                with sock.makefile("rb") as stream:
                    reply=json.load(stream)
                    if not reply["ok"]: raise SystemExit(reply["error"])
                    return reply["data"]
        pending=local_request({"action":"status"})["pending"]
        if pending: local_request({"action":"rollback","actor":"VM 控制台","token":pending["token"]})
    else:
        serve()
