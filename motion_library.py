from pathlib import Path
import json, re
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

def catalog(root, drafts=False):
    items = []
    for path in root.glob("*/item.json"):
        if not re.fullmatch("[0-9a-f]{32}", path.parent.name):
            continue
        item = json.loads(path.read_text(encoding="utf8"))
        if drafts or item["visible"]:
            items.append(item)
    return sorted(items, key=lambda x:x["created"], reverse=True)

def motion_routes(root, drafts=False):
    router = APIRouter()

    @router.get("/api/motion")
    def library():
        return catalog(root, drafts)

    @router.get("/api/motion/{key}/{asset}")
    def media(key: str, asset: str):
        if re.fullmatch("[0-9a-f]{32}", key) and asset in ("still.jpg","film.mp4"):
            folder = root/key
            record = folder/"item.json"
            if record.is_file() and (drafts or json.loads(record.read_text(encoding="utf8"))["visible"]):
                return FileResponse(folder/asset,headers={"Cache-Control":"private, no-store"})
        raise HTTPException(404)
    return router
import hashlib
import os
import secrets
import tempfile
import time
from fastapi import Request
from PIL import Image
from starlette.concurrency import run_in_threadpool


def install_clip(root, movie, still, title, collection):
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        stage = Path(tmp)
        with Image.open(still, formats=["JPEG"]) as image:
            if image.width * image.height > 16000000:
                raise HTTPException(413)
            image.convert("RGB").save(stage/"still.jpg", quality=94)
        digest = hashlib.sha256()
        if movie.read(8)[4:] != b"ftyp":
            raise HTTPException(422, "Expected an MP4 from Motion Art")
        movie.seek(0)
        with (stage/"film.mp4").open("wb") as out:
            while chunk := movie.read(1024 * 1024):
                digest.update(chunk)
                out.write(chunk)
        key = digest.hexdigest()[:32]
        target = root/key
        if target.exists():
            return {"id":key, "added":False}
        info = dict(id=key,title=title,collection=collection,visible=True,created=time.time())
        (stage/"item.json").write_text(json.dumps(info), encoding="utf8")
        stage.rename(target)
        return {"id":key, "added":True}


def publish_routes(root):
    router = APIRouter()

    @router.post("/api/motion/publish")
    async def publish(request: Request):
        token = os.getenv("BLACKCANVAS_GALLERY_ADD_TOKEN","").strip()
        auth = request.headers.get("Authorization","")
        if len(token)<32 or not secrets.compare_digest(auth.encode(),("Bearer "+token).encode()):
            raise HTTPException(403)
        length = request.headers.get("content-length","")
        if not length.isdigit() or not 0<int(length)<=265*1024**2:
            raise HTTPException(413)
        async with request.form(max_files=2,max_fields=2) as form:
            title = str(form.get("title","")).strip()
            group = str(form.get("collection","Motion Art")).strip()
            film, still = form.get("film"), form.get("still")
            if not 0<len(title)<=150 or len(group)>100 or not hasattr(film,"file") or not hasattr(still,"file"):
                raise HTTPException(422)
            if still.size>12*1024**2 or film.size>250*1024**2:
                raise HTTPException(413)
            try:
                return await run_in_threadpool(install_clip,root,film.file,still.file,title,group)
            except (Image.UnidentifiedImageError, Image.DecompressionBombError):
                raise HTTPException(422,"Invalid still image")
    return router
