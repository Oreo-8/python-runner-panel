import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import tempfile
import zipfile

from fastapi import HTTPException

LIMIT=512*1024**2
EDIT={".py",".json",".yaml",".yml",".toml",".txt",".ini",".cfg",".csv",".md",".conf"}

def safe(base,name):
    p=PurePosixPath(name)
    if not name or "\\" in name or p.is_absolute() or ".." in p.parts or ":" in name or "\x00" in name or not p.parts:
        raise HTTPException(422,"文件路径无效")
    dest=base.joinpath(*p.parts)
    if not dest.resolve().is_relative_to(base.resolve()):
        raise HTTPException(422,"文件不在项目目录内")
    return dest

def copy_input(upload,base):
    name=upload.filename or ""
    if "/" in name or "\\" in name:
        raise HTTPException(422,"请输入单独的文件名")
    path=safe(base,name)
    if path.exists():
        raise HTTPException(422,"文件名重复")
    if upload.size is not None and upload.size>LIMIT:
        raise HTTPException(413,"单个文件上限为 512 MiB")
    with path.open("xb") as f:
        shutil.copyfileobj(upload.file,f)
    return path

def wheel_ok(path):
    from packaging.utils import parse_wheel_filename,InvalidWheelFilename
    from packaging.tags import sys_tags
    try:
        tags=parse_wheel_filename(path.name)[3]
    except InvalidWheelFilename as exc:
        raise HTTPException(422,"无效的 wheel 文件名 "+path.name) from exc
    if not tags.intersection(sys_tags()):
        raise HTTPException(422,"平台不兼容，请上传 Linux x86_64 / CPython 3.12 wheel："+path.name)
    if not zipfile.is_zipfile(path):
        raise HTTPException(422,"wheel 文件已损坏："+path.name)

def manifest(path):
    from packaging.requirements import Requirement,InvalidRequirement
    if path.stat().st_size>1024**2:
        raise HTTPException(413,"依赖清单过大")
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        spec=line.partition("#")[0].strip()
        if spec:
            try:
                if Requirement(spec).url:
                    raise ValueError()
            except (InvalidRequirement,ValueError) as exc:
                raise HTTPException(422,"离线清单请使用包名和版本，例如 Flask==3.1.3："+spec) from exc

def import_file(folder,upload,deps=False):
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        stage=Path(tmp)/"contents"
        stage.mkdir()
        src=copy_input(upload,Path(tmp))
        if src.suffix.lower()==".zip":
            try:
                with zipfile.ZipFile(src) as z:
                    entries=z.infolist()
                    if len(entries)>4000 or sum(x.file_size for x in entries)>LIMIT:
                        raise HTTPException(413,"解压后不能超过 512 MiB 或 4000 项")
                    for item in entries:
                        dest=safe(stage,item.filename)
                        if stat.S_ISLNK(item.external_attr>>16):
                            raise HTTPException(422,"ZIP 不支持符号链接")
                        if not item.is_dir():
                            dest.parent.mkdir(exist_ok=True,parents=True)
                            with z.open(item) as inp,dest.open("xb") as out:
                                shutil.copyfileobj(inp,out)
            except (zipfile.BadZipFile,FileExistsError,RuntimeError) as exc:
                raise HTTPException(422,"ZIP 无效、重名或已加密") from exc
        else:
            if not deps and src.suffix.lower()!=".py":
                raise HTTPException(422,"请选择 .py 文件或项目 ZIP")
            src.rename(stage/src.name)
        files=[p for p in stage.rglob("*") if p.is_file()]
        if not files:
            raise HTTPException(422,"没有可导入的文件")
        changes={}
        for p in files:
            if deps:
                if p.name=="requirements.txt":
                    manifest(p)
                    dest=folder/p.name
                elif p.suffix==".whl":
                    wheel_ok(p)
                    dest=folder/"wheels"/p.name
                else:
                    raise HTTPException(422,"依赖包中仅支持 wheel 和 requirements.txt")
            else:
                dest=safe(folder/"code",p.relative_to(stage).as_posix())
            if dest in changes or dest.is_dir() or any(a.is_file() for a in dest.parents):
                raise HTTPException(422,"文件名或目录冲突")
            changes[dest]=p
        for dest,p in changes.items():
            dest.parent.mkdir(parents=True,exist_ok=True)
            p.replace(dest)
