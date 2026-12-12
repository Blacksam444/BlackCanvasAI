"""Authenticated, append-only publication for the hosted gallery."""
import base64
import binascii
import hashlib
import io
import os
import secrets
import uuid
from contextlib import closing
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from PIL import Image
from pydantic import BaseModel, Field, FiniteFloat, ValidationError
from starlette.concurrency import run_in_threadpool

ROUTE = "/api/gallery-publish"
MAX_REQUEST = 40 * 1024 * 1024
MAX_IMAGE = 10 * 1024 * 1024
IMAGE_EXTENSIONS = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp", "GIF": ".gif"}


class GalleryArtwork(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    collection: str = Field(min_length=1, max_length=200)
    tags: str = Field(default="", max_length=4000)
    notes: str = Field(default="", max_length=20000)
    favorite: bool = False
    dimensions: str = Field(default="", max_length=200)
    medium: str = Field(default="", max_length=200)
    price: FiniteFloat = Field(default=0, ge=0)
    sale_status: str = Field(default="In progress", max_length=100)
    listing_url: str = Field(default="", max_length=2000, pattern=r"^(https://[^\s/]+(?:/[^ \r\n]*)?)?$")
    image_base64: str


class GalleryBatch(BaseModel):
    artworks: list[GalleryArtwork] = Field(min_length=1)


def decode_image(value):
    if len(value) > ((MAX_IMAGE + 2) // 3) * 4:
        raise HTTPException(413, "Each artwork must be at most 10 MB.")
    try:
        data = base64.b64decode(value, validate=True)
        if len(data) > MAX_IMAGE:
            raise HTTPException(413, "Each artwork must be at most 10 MB.")
        with Image.open(io.BytesIO(data)) as image:
            extension = IMAGE_EXTENSIONS[image.format]
            image.verify()
    except (binascii.Error, OSError, SyntaxError, ValueError, KeyError, Image.DecompressionBombError):
        raise HTTPException(422, "Each artwork must have a valid PNG, JPEG, WebP, or GIF image.") from None
    return data, extension


def publish(batch, upload_dir: Path, connect):
    prepared = []
    for item in batch.artworks:
        if not item.title.strip() or not item.collection.strip() or item.sale_status.strip().casefold() in {"sold", "not for sale"}:
            raise HTTPException(422, "Use an artwork title, collection, and a gallery-visible sale status.")
        data, extension = decode_image(item.image_base64)
        prepared.append((item, data, extension, hashlib.sha256(data).hexdigest()))

    results = []
    staged = []
    try:
        with closing(connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            existing = {}
            for row in db.execute("SELECT id, title, filename, image_hash FROM artworks"):
                digest = row["image_hash"]
                if not digest:
                    path = upload_dir / Path(row["filename"]).name
                    if not path.is_file():
                        continue
                    digest = hashlib.sha256(path.read_bytes()).hexdigest()
                    db.execute("UPDATE artworks SET image_hash = ? WHERE id = ?", (digest, row["id"]))
                existing.setdefault(digest, {"id": row["id"], "title": row["title"]})

            for item, data, extension, digest in prepared:
                if digest in existing:
                    results.append({**existing[digest], "added": False})
                    continue
                path = upload_dir / (uuid.uuid4().hex + extension)
                staged.append(path)
                path.write_bytes(data)
                cursor = db.execute(
                    "INSERT INTO artworks(title, collection, tags, notes, favorite, dimensions, medium, price, "
                    "sale_status, gallery_visible, listing_url, filename, image_hash) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)",
                    (item.title.strip(), item.collection.strip(), item.tags, item.notes, int(item.favorite),
                     item.dimensions, item.medium, item.price, item.sale_status.strip(), item.listing_url,
                     path.name, digest),
                )
                entry = {"id": cursor.lastrowid, "title": item.title.strip()}
                existing[digest] = entry
                results.append({**entry, "added": True})
    except Exception:
        for path in staged:
            path.unlink(missing_ok=True)
        raise
    return {"artworks": results}


def gallery_publish_router(upload_dir, connect):
    router = APIRouter()

    @router.post(ROUTE)
    async def add_gallery_artworks(request: Request):
        token = os.environ.get("BLACKCANVAS_GALLERY_ADD_TOKEN", "").strip()
        provided = request.headers.get("Authorization", "")
        if len(token) < 32 or not secrets.compare_digest(provided.encode(), f"Bearer {token}".encode()):
            raise HTTPException(403, "Gallery publishing authorization is required.")
        content = bytearray()
        async for chunk in request.stream():
            if len(content) + len(chunk) > MAX_REQUEST:
                raise HTTPException(413, "This gallery publish request is too large.")
            content.extend(chunk)
        try:
            batch = GalleryBatch.model_validate_json(content)
        except ValidationError:
            raise HTTPException(422, "Invalid gallery publication data.") from None
        return await run_in_threadpool(publish, batch, upload_dir, connect)

    return router
