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


def attach_original(folder, source, title, link):
    from PIL import ImageOps
    import shutil
    record = folder/"item.json"
    info = json.loads(record.read_text(encoding="utf8"))
    if info.get("art_title"):
        raise HTTPException(409, "Artwork already paired")
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        stage = Path(tmp)
        with Image.open(source, formats=["JPEG","PNG","WEBP"]) as image:
            if image.width*image.height > 40000000:
                raise HTTPException(413)
            image.thumbnail((1600,1600))
            ImageOps.exif_transpose(image).convert("RGB").save(stage/"still.jpg",quality=94)
        info.update(art_title=title,listing_url=link)
        (stage/"item.json").write_text(json.dumps(info),encoding="utf8")
        if not (folder/"frame.jpg").exists():
            shutil.copyfile(folder/"still.jpg",folder/"frame.jpg")
        (stage/"still.jpg").replace(folder/"still.jpg")
        (stage/"item.json").replace(record)
    return info


def publish_routes(root):
    router = APIRouter()

    def require_publisher(request):
        token = os.getenv("BLACKCANVAS_GALLERY_ADD_TOKEN","").strip()
        auth = request.headers.get("Authorization","")
        if len(token)<32 or not secrets.compare_digest(auth.encode(),("Bearer "+token).encode()):
            raise HTTPException(403)

    @router.post("/api/motion/{key}/original")
    async def pair(key: str, request: Request):
        require_publisher(request)
        if not re.fullmatch("[0-9a-f]{32}",key) or not (root/key/"item.json").is_file():
            raise HTTPException(404)
        length = request.headers.get("content-length","")
        if not length.isdigit() or not 0<int(length)<=13*1024**2:
            raise HTTPException(413)
        async with request.form(max_files=1,max_fields=2) as form:
            title = str(form.get("title","")).strip()
            link = str(form.get("listing_url","")).strip()
            source = form.get("original")
            if not 0<len(title)<=200 or not hasattr(source,"file"):
                raise HTTPException(422)
            if link and not re.fullmatch(r"https://www\.artmajeur\.com/jeffrey-mckay/en/artworks/[0-9]+/[a-z0-9-]+",link):
                raise HTTPException(422,"Invalid artwork listing")
            try:
                return await run_in_threadpool(attach_original,root/key,source.file,title,link)
            except (Image.UnidentifiedImageError,Image.DecompressionBombError):
                raise HTTPException(422,"Invalid artwork")

    @router.post("/api/motion/publish")
    async def publish(request: Request):
        require_publisher(request)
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
