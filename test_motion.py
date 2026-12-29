import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from fastapi import FastAPI
from fastapi.testclient import TestClient
from motion_library import motion_routes, publish_routes


class MotionTests(unittest.TestCase):
    def test_visibility_and_append_only_upload(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        app = FastAPI()
        app.include_router(motion_routes(root))
        app.include_router(publish_routes(root))
        client = TestClient(app)
        route = "/api/motion/publish"
        self.assertEqual(client.post(route).status_code,403)
        token = "test"*10
        self.enterContext(patch.dict(os.environ,BLACKCANVAS_GALLERY_ADD_TOKEN=token))
        data = io.BytesIO()
        Image.new("RGB",(10,12)).save(data,"JPEG")
        files = {"still":("still.jpg",data.getvalue()),"film":("film.mp4",b"1234ftypisom")}
        def upload():
            return client.post(route,files=files,data={"title":"Test"},headers={"Authorization":"Bearer "+token})
        self.assertTrue(upload().json()["added"])
        self.assertFalse(upload().json()["added"])
        items = client.get("/api/motion").json()
        self.assertEqual(len(items),1)
        path = "/api/motion/"+items[0]["id"]+"/"
        self.assertEqual(client.get(path+"item.json").status_code,404)
        self.assertEqual(client.get(path+"film.mp4",headers={"Range":"bytes=0-3"}).status_code,206)
        self.assertEqual(client.get(path+"still.jpg").status_code,200)
        pair = path+"original"
        self.assertEqual(client.post(pair).status_code,403)
        def attach(link):
            return client.post(pair,files={"original":files["still"]},data={"title":"Original","listing_url":link},
                               headers={"Authorization":"Bearer "+token})
        self.assertEqual(attach("https://example.org/").status_code,422)
        self.assertEqual(attach("").json()["art_title"],"Original")
        self.assertEqual(attach("").status_code,409)
        self.assertEqual(client.get(path+"frame.jpg").status_code,404)
