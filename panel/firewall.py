import json
import socket

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from typing import Literal
import engine
from store import one

router = APIRouter(prefix="/firewall")
SOCKET = "/run/python-runner-firewall/control.sock"

def host(action, **payload):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(35)
        try:
            client.connect(SOCKET)
            client.sendall(json.dumps(dict(action=action,actor=one("SELECT username FROM admin")["username"],**payload)).encode()+b"\n")
            with client.makefile("rb") as stream:
                result=json.load(stream)
        except (OSError,ValueError) as exc:
            raise HTTPException(503,"宿主机防火墙助手未连接或响应超时，请检查 python-runner-firewall.service 后刷新") from exc
    if not result["ok"]:
        raise HTTPException(409,result["error"])
    return result["data"]

class Rule(BaseModel):
    protocol: Literal["tcp","udp"]
    port: int = Field(ge=1,le=65535)
    address: str = Field(max_length=64)
    sources: list[str] = Field(min_length=1,max_length=64)
    zone: str = Field(default="",max_length=64)
    note: str = Field(default="",max_length=120)

class Candidate(BaseModel):
    rules: list[Rule] = Field(max_length=128)
    revision: int

class Trial(BaseModel):
    token: str = Field(max_length=64)

@router.get("")
def status():
    info=host("status")
    published=[]
    for container in engine.client.containers.list():
        for port,mappings in (container.attrs["NetworkSettings"].get("Ports") or {}).items():
            for binding in mappings or []:
                proto=port.split("/")[-1]
                if proto in ("tcp","udp"):
                    label=container.name
                    run=container.labels.get("prp.run")
                    if run:
                        row=one("SELECT name FROM runs WHERE id=?",(run,))
                        if row: label=row["name"]
                    published.append(dict(protocol=proto,port=int(binding["HostPort"]),address=binding["HostIp"] or "*",name=label,docker=True))
    info.pop("owned",None)
    # Prefer the administrator-facing container name over docker-proxy's socket.
    keys={(p["protocol"],p["port"],p["address"]) for p in published}
    info["listeners"]=published+[p for p in info["listeners"] if (p["protocol"],p["port"],p["address"]) not in keys]
    return info

@router.post("/preview")
def preview(body: Candidate):
    return host("preview",**body.model_dump())

@router.post("/trial")
def trial(body: Candidate):
    return host("trial",**body.model_dump())

@router.post("/confirm")
def confirm(body: Trial):
    return host("confirm",token=body.token)

@router.post("/rollback")
def rollback(body: Trial):
    return host("rollback",token=body.token)
