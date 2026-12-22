import base64
import io
import os
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

import storage
from gallery_publish import ROUTE, gallery_publish_router


class GalleryPublishTests(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        self.db_path = directory / "gallery.db"
        self.uploads = directory / "uploads"
        # Close the initialization connection before Windows removes the temporary folder.
        with closing(self.connect()) as init_db, patch.multiple(
            storage, DATA_DIR=directory, DB_PATH=self.db_path, UPLOAD_DIR=self.uploads,
            connect=lambda: init_db,
        ):
            storage.initialize()
        self.prior = self.image("red")
        (self.uploads / "original.png").write_bytes(self.prior)
        with closing(self.connect()) as db, db:
            db.execute("INSERT INTO artworks(id,title,collection,filename,gallery_visible) VALUES (7,'Original','Gallery','original.png',1)")
            db.execute("INSERT INTO studio_settings VALUES ('gallery_settings','{}')")
        app = FastAPI()
        app.include_router(gallery_publish_router(self.uploads, self.connect))
        self.client = TestClient(app)
        self.token = "test-" * 8
        self.enterContext(patch.dict(os.environ, {"BLACKCANVAS_GALLERY_ADD_TOKEN": self.token}))
        self.headers = {"Authorization": "Bearer " + self.token}
        self.item = {"title": "New work", "collection": "Gallery", "image_base64": self.encode(self.image("blue"))}

    def connect(self):
        db = sqlite3.connect(self.db_path)
        db.row_factory = sqlite3.Row
        return db

    @staticmethod
    def image(color):
        stream = io.BytesIO()
        Image.new("RGB", (10, 10), color).save(stream, format="PNG")
        return stream.getvalue()

    @staticmethod
    def encode(data):
        return base64.b64encode(data).decode()

    def test_append_preserves_catalog_and_retries_do_not_duplicate(self):
        response = self.client.post(ROUTE, headers=self.headers, json={"artworks": [self.item]})
        self.assertEqual(200, response.status_code, response.text)
        added = response.json()["artworks"][0]
        self.assertTrue(added["added"])
        retry = self.client.post(ROUTE, headers=self.headers, json={
            "artworks": [self.item, {**self.item, "image_base64": self.encode(self.prior)}],
        })
        self.assertEqual([added["id"], 7], [item["id"] for item in retry.json()["artworks"]])
        self.assertTrue(all(not item["added"] for item in retry.json()["artworks"]))
        with closing(sqlite3.connect(self.db_path)) as db:
            self.assertEqual([(7, "Original"), (added["id"], "New work")], db.execute("SELECT id,title FROM artworks ORDER BY id").fetchall())
            self.assertEqual(("{}",), db.execute("SELECT value FROM studio_settings WHERE key='gallery_settings'").fetchone())
        self.assertEqual(self.prior, (self.uploads / "original.png").read_bytes())
        self.assertEqual(2, len(list(self.uploads.iterdir())))

    def test_missing_credential_and_invalid_image_leave_existing_gallery_untouched(self):
        self.assertEqual(403, self.client.post(ROUTE, json={"artworks": [self.item]}).status_code)
        response = self.client.post(ROUTE, headers=self.headers, json={"artworks": [
            self.item, {**self.item, "image_base64": self.encode(b"not a PNG")},
        ]})
        self.assertEqual(422, response.status_code)
        with closing(sqlite3.connect(self.db_path)) as db:
            self.assertEqual([(7, "Original")], db.execute("SELECT id,title FROM artworks").fetchall())
        self.assertEqual(["original.png"], [item.name for item in self.uploads.iterdir()])
