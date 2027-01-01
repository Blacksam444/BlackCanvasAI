import hashlib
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
import live_edition as live


class Edition(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.content = b"edition"
        self.image = root / "art.jpg"
        self.image.write_bytes(self.content)
        def connect():
            return sqlite3.connect(root / "catalog.db")
        db = connect()
        db.execute("CREATE TABLE artworks(id,title,filename,gallery_visible,sale_status)")
        db.execute("INSERT INTO artworks VALUES(443,'Girl with Poppies','art.jpg',1,'Listed')")
        db.commit()
        db.close()
        app = FastAPI()
        app.include_router(live.live_router(root,root,connect))
        self.c = TestClient(app, base_url=live.SITE, follow_redirects=False)
        self.remote = self.enterContext(patch.object(live,"stripe_request"))
        self.enterContext(patch.object(live,"HASH",live.digest(self.content)))
        self.enterContext(patch.dict(os.environ,STRIPE_LIVE_SECRET_KEY="rk_live_fake",
            STRIPE_LIVE_WEBHOOK_SECRET="whsec_mock",GALLERY_LIVE_443="enabled"))
        self.s = dict(id="cs_live_fake",livemode=True,status="open",payment_status="unpaid",
            url="https://checkout.stripe.com/demo",currency="usd",amount_total=1200,mode="payment")
        self.remote.return_value = self.s
        self.base = live.BASE
        self.assertEqual(self.offer(),{"443":1200})

    def offer(self):
        return self.c.get(self.base+"/offer").json()

    def buy(self, amount=1200):
        return self.c.post(self.base+"/checkout/443",headers={"origin":live.SITE},data={"expected":amount})

    def start(self):
        self.assertEqual(self.buy().status_code,303)
        fields = self.remote.call_args.args[2]
        self.assertEqual(fields["line_items[0][price_data][unit_amount]"],"1200")
        self.assertEqual(fields["allowed_payment_method_types[0]"], "card")
        self.assertNotIn("payment_method_types[0]", fields)
        oid = fields["client_reference_id"]
        self.s["client_reference_id"] = oid
        self.receipt = self.base+"/receipt/"+oid
        self.file = self.base+"/file/"+oid

    def test_disabled(self):
        for env in [dict(STRIPE_LIVE_SECRET_KEY="sk_test_fake"),dict(GALLERY_LIVE_443=""),
                    dict(STRIPE_LIVE_WEBHOOK_SECRET="")]:
            with patch.dict(os.environ,**env):
                self.assertEqual(self.offer(),{})
                self.assertEqual(self.buy().status_code,403)
        self.assertEqual(self.buy(1).status_code,403)
        self.image.write_bytes(b"wrong")
        self.assertEqual(self.buy().status_code,409)
        self.remote.assert_not_called()

    def test_recovery(self):
        self.start()
        self.assertEqual(self.buy().headers["location"],self.s["url"])
        self.assertEqual(self.c.get(self.receipt).status_code,202)
        self.assertEqual(self.c.get(self.file).status_code,403)
        self.s.update(status="complete",payment_status="paid",payment_intent="pi_mock",livemode=False)
        self.assertEqual(self.c.get(self.receipt).status_code,409)
        self.s.update(livemode=True,amount_total=1)
        self.assertEqual(self.c.get(self.receipt).status_code,409)
        self.s.update(amount_total=1200)
        self.assertEqual(self.offer(),{"receipt":self.receipt})
        self.assertEqual(self.buy().headers["location"],self.receipt)
        self.assertIn("Download artwork",self.c.get(self.receipt).text)
        self.assertEqual(self.c.get(self.file).content,self.content)
        self.c.cookies.clear()
        self.offer()
        self.assertEqual(self.c.get(self.file).status_code,404)

    def test_hook(self):
        self.start()
        self.s.update(status="complete",payment_status="paid",payment_intent="pi_mock")
        body=json.dumps(dict(livemode=True,type="checkout.session.completed",
                             data={"object":self.s})).encode()
        stamp=str(int(time.time()))
        sig=hmac.new(b"whsec_mock",stamp.encode()+b"."+body,hashlib.sha256).hexdigest()
        for value,expected in [("wrong",400),(sig,200),(sig,200)]:
            response=self.c.post(self.base+"/webhook",content=body,
                headers={"Stripe-Signature":f"t={stamp},v1={value}"})
            self.assertEqual(response.status_code,expected)
        with patch.dict(os.environ,GALLERY_LIVE_443=""):
            self.assertEqual(self.c.get(self.file).content,self.content)
