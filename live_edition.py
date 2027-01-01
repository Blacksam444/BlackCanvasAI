"""Live single-edition checkout. No sandbox credentials or offers are shared."""
import os
import secrets
import sqlite3
import time
import hmac
import hashlib
import json
from contextlib import closing, contextmanager
from pathlib import Path

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from digital import SITE, VISIBLE, digest, require, stripe_request

ART = 443
TITLE = "Girl with Poppies"
PRICE = 1200
HASH = "595e890fb66e6f21abecead77a7d30c755cbc4c1cf744da2d00e4443ab490403"
COOKIE = "__Host-gallery-buyer"
BASE = "/digital/live"
DAY = 86400


def live_router(data, uploads, connect):
    router = APIRouter(prefix=BASE)

    @contextmanager
    def orders():
        with closing(sqlite3.connect(data / "digital-live.sqlite", timeout=10)) as db:
            db.row_factory = sqlite3.Row
            with db:
                yield db

    with orders() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS purchases(
            id TEXT PRIMARY KEY, buyer TEXT, created INTEGER, session TEXT UNIQUE,
            paid INTEGER, payment TEXT UNIQUE, requested INTEGER)""")
        db.execute("CREATE INDEX IF NOT EXISTS buyer_idx ON purchases(buyer,created)")

    def key():
        value = os.getenv("STRIPE_LIVE_SECRET_KEY", "")
        require(value.startswith(("rk_live_", "sk_live_")), 503)
        return value

    def enabled():
        return (os.getenv("GALLERY_LIVE_443") == "enabled"
                and os.getenv("STRIPE_LIVE_WEBHOOK_SECRET", "").startswith("whsec_")
                and os.getenv("STRIPE_LIVE_SECRET_KEY", "").startswith(("rk_live_", "sk_live_")))

    def buyer(request):
        token = request.cookies.get(COOKIE, "")
        require(len(token) == 64 and token.isalnum() and token.isascii(), 403)
        return digest(token.encode())

    def artwork():
        with closing(connect()) as db:
            row = db.execute(f"SELECT filename FROM artworks WHERE id=? AND title=? AND {VISIBLE}",
                             (ART, TITLE)).fetchone()
        require(row, 404)
        path = (uploads / row[0]).resolve()
        require(path.parent == uploads.resolve() and path.is_file(), 404)
        return path

    edition = data / "poppies-edition.jpg"

    def prepare():
        path = artwork()
        if not edition.exists():
            content = path.read_bytes()
            require(digest(content) == HASH, 409)
            tmp = edition.with_suffix("." + secrets.token_hex(12))
            tmp.write_bytes(content)
            tmp.replace(edition)
        require(digest(edition.read_bytes()) == HASH, 409)

    def settle(sid):
        require(isinstance(sid, str) and sid.startswith("cs_live_") and sid[8:].isalnum(), 400)
        with orders() as db:
            row = db.execute("SELECT * FROM purchases WHERE session=?", (sid,)).fetchone()
        if not row or row["paid"]:
            return
        s = stripe_request(key(), sid)
        require(s.get("livemode") is True and s["id"] == sid and s["mode"] == "payment"
                and s["client_reference_id"] == row["id"] and s["currency"] == "usd"
                and s["amount_total"] == PRICE, 409)
        if s["status"] == "complete" and s["payment_status"] == "paid" and s.get("payment_intent"):
            with orders() as db:
                db.execute("UPDATE purchases SET paid=?,payment=? WHERE session=? AND paid IS NULL",
                           (int(time.time()), s["payment_intent"], sid))

    @router.get("/offer")
    def offer(request: Request, response: Response):
        result = {}
        if COOKIE in request.cookies:
            with orders() as db:
                row = db.execute("SELECT * FROM purchases WHERE buyer=? AND session IS NOT NULL "
                                 "AND (created>? OR paid>?) ORDER BY created DESC LIMIT 1",
                                 (buyer(request), time.time()-2*DAY, time.time()-DAY)).fetchone()
            if row:
                if not row["paid"] and os.getenv("STRIPE_LIVE_SECRET_KEY"):
                    settle(row["session"])
                with orders() as db:
                    if db.execute("SELECT 1 FROM purchases WHERE id=? AND paid>?",
                                  (row["id"], time.time()-DAY)).fetchone():
                        return {"receipt": BASE + "/receipt/" + row["id"]}
        if enabled():
            artwork()
            if COOKIE not in request.cookies:
                response.set_cookie(COOKIE, secrets.token_hex(32), secure=True, httponly=True,
                                    samesite="lax", max_age=7*DAY)
            result[str(ART)] = PRICE
        return result

    @router.post("/checkout/443")
    def checkout(request: Request, expected: int = Form(...)):
        require(enabled() and expected == PRICE and request.headers.get("origin") == SITE)
        who = buyer(request)
        prepare()
        now = int(time.time())
        with orders() as db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute("SELECT * FROM purchases WHERE buyer=? AND (created>? OR paid>?) "
                             "ORDER BY created DESC LIMIT 1", (who, now-DAY, now-DAY)).fetchone()
            if old and old["paid"]:
                return RedirectResponse(BASE + "/receipt/" + old["id"], 303)
            if not old or (not old["session"] and old["created"] <= now-900):
                oid = secrets.token_hex(24)
                db.execute("INSERT INTO purchases(id,buyer,created) VALUES(?,?,?)", (oid,who,now))
            else:
                oid = old["id"]
        if old and old["session"]:
            previous = stripe_request(key(), old["session"])
            require(previous["livemode"] is True and previous["id"] == old["session"], 409)
            if previous["status"] == "complete":
                return RedirectResponse(BASE + "/receipt/" + old["id"], 303)
            if previous["status"] == "open":
                require(previous["url"].startswith("https://checkout.stripe.com/"), 502)
                return RedirectResponse(previous["url"], 303)
            require(previous["status"] == "expired", 409)
            return HTMLResponse("Checkout expired. Please reopen the gallery after 24 hours.",410)
        session = stripe_request(key(), oid, {
            "mode":"payment", "allowed_payment_method_types[0]":"card", "client_reference_id":oid,
            "line_items[0][quantity]":"1", "line_items[0][price_data][currency]":"usd",
            "line_items[0][price_data][unit_amount]":str(PRICE),
            "line_items[0][price_data][product_data][name]":TITLE + " - Digital download",
            "line_items[0][price_data][product_data][description]":
                "Personal use. One 6144 x 6144 JPEG. No shipping. Download in this browser within 24 hours.",
            "success_url": SITE + BASE + "/receipt/" + oid, "cancel_url":SITE+"/gallery"})
        require(session["livemode"] is True and session["id"].startswith("cs_live_")
                and session["url"].startswith("https://checkout.stripe.com/"), 502)
        with orders() as db:
            db.execute("UPDATE purchases SET session=? WHERE id=?", (session["id"],oid))
        response = RedirectResponse(session["url"], 303)
        response.set_cookie(COOKIE, request.cookies[COOKIE], secure=True, httponly=True,
                            samesite="lax", max_age=7*DAY)
        return response

    @router.post("/webhook")
    async def webhook(request: Request):
        secret = os.getenv("STRIPE_LIVE_WEBHOOK_SECRET", "")
        require(secret.startswith("whsec_"), 503)
        body = await request.body()
        parts = [v.strip().partition("=") for v in request.headers.get("stripe-signature","").split(",")]
        stamp = next((v for k,_,v in parts if k=="t"), "")
        require(stamp.isascii() and stamp.isdigit() and len(stamp)<=11 and abs(time.time()-int(stamp))<=300,400)
        sig = hmac.new(secret.encode(),stamp.encode()+b"."+body,"sha256").hexdigest()
        require(any(k=="v1" and v.isascii() and hmac.compare_digest(sig,v) for k,_,v in parts),400)
        event = json.loads(body)
        if event.get("livemode") is True and event.get("type") == "checkout.session.completed":
            await run_in_threadpool(settle, event["data"]["object"]["id"])
        return {"received":True}

    def lookup(request, oid):
        with orders() as db:
            row = db.execute("SELECT * FROM purchases WHERE id=? AND buyer=?", (oid,buyer(request))).fetchone()
        require(row and row["session"],404)
        return row

    @router.get("/receipt/{oid}")
    def receipt(request: Request, oid: str):
        settle(lookup(request,oid)["session"])
        row = lookup(request,oid)
        if not row["paid"]:
            return HTMLResponse("Payment pending. Refresh this page before trying another payment.",202)
        require(row["paid"] > time.time()-DAY,410)
        return HTMLResponse(f"""<!doctype html><html lang="en"><meta charset="utf-8">
          <meta name="viewport" content="width=device-width,initial-scale=1">
          <title>Girl with Poppies | Celestial Hue</title>
          <style>body{{max-width:34rem;margin:10vh auto;padding:1.5rem;background:#faf6ef;
          color:#201c16;font:1rem/1.55 system-ui}}h1{{font:2.1rem Georgia}}
          a{{color:inherit}}a[download]{{display:inline-block;background:#231e18;color:white;
          padding:1rem 1.5rem;border-radius:.35rem;text-decoration:none}}</style>
          <main>CELESTIAL HUE &middot; $12.00 USD PAID
          <h1>Girl with Poppies</h1><p>6144 &times; 6144 JPEG &middot; Personal use only</p>
          <a download href="{BASE}/file/{row['id']}">Download artwork</a>
          <p>Return here in this browser within 24 hours of payment to download again.
          For help, contact <a href="mailto:celestialhue444@gmail.com">the artist</a>.</p>
          <a href="/gallery">Return to gallery</a></main></html>""")

    @router.get("/file/{oid}")
    def download(request: Request, oid: str):
        row = lookup(request,oid)
        require(row["paid"] and row["paid"] > time.time()-DAY)
        content = edition.read_bytes()
        require(digest(content) == HASH,409)
        with orders() as db:
            db.execute("UPDATE purchases SET requested=coalesce(requested,?) WHERE id=?", (int(time.time()),oid))
        return Response(content, media_type="image/jpeg", headers={
            "Content-Disposition":'attachment; filename="Girl-with-Poppies-6144.jpg"',
            "Cache-Control":"private, no-store"})

    return router
