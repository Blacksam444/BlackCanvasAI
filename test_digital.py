from contextlib import closing
import hmac
import json
import os
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
import digital


class PrintGuide(unittest.TestCase):
    def test_native_sizes_and_fit(self):
        guide = digital.print_guide(4800, 6000)
        self.assertIn("13.33 × 16.66 in", guide)
        self.assertIn("16.00 × 20.00 in", guide)
        self.assertIn("16 × 20</td><td>300</td><td>Meets 300</td><td>Exact fit", guide)
        self.assertIn("11 × 14</td><td>428</td><td>Preferred</td><td>Crop or border", guide)
        self.assertIn("Below 300", guide)
        self.assertIn("20 × 16</td><td>360", digital.print_guide(7200, 5760))
        self.assertIn("16 × 20</td><td>299", digital.print_guide(4799, 6144))

    def test_rotation_and_dpi_tag(self):
        with tempfile.TemporaryDirectory() as folder:
            exif = digital.Image.Exif()
            exif[274] = 6
            for ext in ("png", "jpg"):
                path = Path(folder) / ("sample." + ext)
                digital.Image.new("RGB", (90, 60)).save(path, dpi=(72,72), exif=exif)
                self.assertEqual(digital.image_size(path), (60, 90))


class Checkout(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.file = self.path / "image.png"
        self.file.write_bytes(b"private")
        connect = lambda: sqlite3.connect(self.path / "gallery.db")
        with closing(connect()) as db, db:
            db.execute("CREATE TABLE artworks(id,title,filename,gallery_visible,sale_status)")
            db.execute("INSERT INTO artworks VALUES(1,'One','image.png',1,'Listed')")
        app = FastAPI()
        app.include_router(digital.store_router(self.path,self.path,connect))
        self.c = TestClient(app,base_url=digital.SITE,follow_redirects=False)
        self.other = TestClient(app,base_url=digital.SITE)
        self.headers = {"origin":digital.SITE}
        auth = ("owner","x"*40)
        env = patch.dict(os.environ,STRIPE_TEST_SECRET_KEY="sk_test_fake",
                         STRIPE_TEST_WEBHOOK_SECRET="whsec_fake",GALLERY_STORE_PASSWORD=auth[1])
        env.start()
        self.addCleanup(env.stop)
        page = self.c.get("/digital/manage",auth=auth)
        self.assertEqual(page.status_code,200)
        self.assertIn("Resolution unavailable",page.text)
        self.assertEqual(self.other.get("/digital/manage").status_code,401)
        self.assertEqual(self.c.post("/digital/offer/1",auth=auth,headers=self.headers,
                                     data={"price":"9.99"}).status_code,303)
        self.session = dict(id="cs_test_demo",livemode=False,url="https://checkout.stripe.com/test",
                            payment_intent="pi_test",payment_status="unpaid",mode="payment",
                            currency="usd",amount_total=999,status="complete")
        def remote(key,fields=None):
            if fields:
                self.assertEqual(fields["allowed_payment_method_types[0]"], "card")
                self.session["client_reference_id"] = key
            return self.session
        mock = patch.object(digital,"stripe",remote)
        mock.start()
        self.addCleanup(mock.stop)
        self.assertEqual(self.buy().status_code,303)
        self.oid = self.session["client_reference_id"]
        self.url = "/digital/file/"+self.oid
        self.receipt = "/digital/receipt/"+self.oid

    def buy(self,cents=999):
        return self.c.post("/digital/checkout/1",headers=self.headers,data={"expected":cents})

    def test_access(self):
        self.assertEqual(self.buy(50).status_code,409)
        self.assertEqual(self.c.get(self.receipt).status_code,202)
        self.assertEqual(self.c.get(self.url).status_code,403)
        self.session.update(payment_status="paid", amount_total=100)
        self.assertEqual(self.c.get(self.receipt).status_code,409)
        self.session.update(amount_total=999)
        receipt = self.c.get(self.receipt)
        self.assertEqual(receipt.status_code,200)
        self.assertIn(f'<a download href="{self.url}"', receipt.text)
        self.assertNotIn("location.replace",receipt.text)
        self.assertNotIn("<script",receipt.text)
        self.assertIn("no-store",receipt.headers["cache-control"])
        for _ in range(2):
            result = self.c.get(self.url)
            self.assertEqual(result.content,b"private")
            self.assertEqual(result.headers["content-type"],"image/png")
            self.assertIn("attachment",result.headers["content-disposition"])
        self.assertEqual(self.other.get(self.url).status_code,403)
        self.assertEqual(self.c.get(self.url).content,b"private")
        self.file.write_bytes(b"substituted")
        self.assertEqual(self.c.get(self.url).status_code,409)
        with patch.dict(os.environ,STRIPE_TEST_SECRET_KEY="sk_live_invalid"):
            self.assertEqual(self.c.get(self.url).status_code,503)

    def test_webhook(self):
        self.buy()
        self.assertEqual(self.session["client_reference_id"],self.oid)
        self.session["payment_status"]="paid"
        body=json.dumps(dict(livemode=False,type="checkout.session.completed",
                             data={"object":self.session})).encode()
        t=str(int(time.time()))
        sig=hmac.new(b"whsec_fake",t.encode()+b"."+body,"sha256").hexdigest()
        def send(value):
            return self.other.post("/digital/webhook",content=body,
                                   headers={"stripe-signature":f"t={t},v1={value}"}).status_code
        self.assertEqual(send("fake"),400)
        self.assertEqual(send(sig),200)
        self.assertEqual(send(sig),200)
        self.assertEqual(self.c.get(self.url).content,b"private")
        with closing(sqlite3.connect(self.path/"digital-test.sqlite")) as db:
            self.assertEqual(db.execute("SELECT payment FROM orders").fetchall(),[("pi_test",)])

