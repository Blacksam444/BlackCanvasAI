"""Owner-only Stripe sandbox. No live credential or public test checkout is accepted."""
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from contextlib import closing, contextmanager
from html import escape
from decimal import Decimal
from pathlib import Path

import httpx
from PIL import Image
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.security import HTTPBasic

SITE = "https://gallery.celestialhue.art"
API = "https://api.stripe.com/v1/checkout/sessions"
COOKIE = "__Host-gallery-test"
VISIBLE = "gallery_visible=1 AND sale_status NOT IN ('Sold','Not for sale')"


def require(ok, code=403):
    if not ok:
        raise HTTPException(code, "Unavailable")


def settings():
    key = os.getenv("STRIPE_TEST_SECRET_KEY", "")
    hook = os.getenv("STRIPE_TEST_WEBHOOK_SECRET", "")
    password = os.getenv("GALLERY_STORE_PASSWORD", "")
    require(key.startswith(("sk_test_", "rk_test_")) and hook.startswith("whsec_")
            and len(password) >= 32, 503)
    return key, hook, password


def stripe(order, fields=None):
    return stripe_request(settings()[0], order, fields)


def stripe_request(key, order, fields=None):
    headers = {"Authorization": "Bearer " + key}
    try:
        if fields:
            headers["Idempotency-Key"] = order
            result = httpx.post(API, headers=headers, data=fields, timeout=15)
        else:
            result = httpx.get(API + "/" + order, headers=headers, timeout=15)
        result.raise_for_status()
        return result.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(502, "Stripe unavailable. Try again.") from None


def digest(data):
    return hashlib.sha256(data).hexdigest()


PRINTS = ((8, 10), (11, 14), (12, 16), (16, 20), (18, 24), (24, 36))


def image_size(path):
    # Only inspect the header. PNG getexif() can decode the whole image.
    with Image.open(path, formats=("JPEG", "PNG", "WEBP")) as image:
        exif = Image.Exif()
        if image.info.get("exif"):
            exif.load(image.info["exif"])
        return image.size[::-1] if exif.get(274) in (5, 6, 7, 8) else image.size


def print_guide(width, height):
    def inches(ppi):
        # Round down so the displayed maximum never promises more than the file provides.
        return " × ".join(f"{(n * 100 // ppi) / 100:.2f}" for n in (width, height))

    rows = []
    for a, b in PRINTS:
        if width > height:
            a, b = b, a
        ppi = min(width // a, height // b)
        label = "Preferred" if ppi >= 360 else "Meets 300" if ppi >= 300 else "Below 300"
        fit = "Exact fit" if width * b == height * a else "Crop or border"
        rows.append(f"<tr><td>{a} × {b}</td><td>{ppi}</td><td>{label}</td><td>{fit}</td></tr>")
    return f"""<div class="guide">
        <b>{width:,} × {height:,} px</b>
        <span>360 PPI · {inches(360)} in</span><span>300 PPI · {inches(300)} in</span>
        <details><summary>Compare standard prints</summary>
        <table><thead><tr><th>Inches</th><th>PPI</th><th>Resolution</th><th>Fit</th></tr></thead>
        <tbody>{''.join(rows)}</tbody></table>
        <small>PPI assumes an edge-to-edge print. For a different shape, use a border to keep the entire image.</small>
        </details></div>"""


def store_router(data, uploads, connect):
    router = APIRouter(prefix="/digital")

    @contextmanager
    def shop():
        with closing(sqlite3.connect(data / "digital-test.sqlite", timeout=10)) as db:
            db.row_factory = sqlite3.Row
            with db:
                yield db

    with shop() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS offers(art INTEGER PRIMARY KEY, file TEXT, hash TEXT, cents INTEGER);
        CREATE TABLE IF NOT EXISTS orders(
          id TEXT PRIMARY KEY, session TEXT UNIQUE, art INTEGER, title TEXT, file TEXT,
          hash TEXT, cents INTEGER, browser TEXT, created INTEGER, paid INTEGER,
          payment TEXT UNIQUE, downloaded INTEGER);
        """)

    def file_path(name):
        path = (uploads / name).resolve()
        require(path.parent == uploads.resolve() and path.is_file()
                and path.suffix.lower() in (".jpg",".jpeg",".png",".webp"), 404)
        return path

    def original(name):
        return file_path(name).read_bytes()

    def owner(creds=Depends(HTTPBasic())):
        require(creds.username == "owner" and secrets.compare_digest(
            creds.password.encode(), settings()[2].encode()), 401)

    def browser(request):
        token = request.cookies.get(COOKIE, "")
        stamp, _, mac = token.rpartition(".")
        expires = stamp.split(".")[0]
        require(stamp.isascii() and expires.isdigit() and len(expires) <= 11
                and int(expires) > time.time() and mac.isascii()
                and hmac.compare_digest(mac, sign(stamp)))
        return digest(token.encode())

    def sign(stamp):
        return hmac.new(settings()[2].encode(), stamp.encode(), "sha256").hexdigest()

    @router.get("/manage", dependencies=[Depends(owner)])
    def manage(request: Request):
        with closing(connect()) as db:
            works = db.execute(f"SELECT id,title,filename FROM artworks WHERE {VISIBLE} ORDER BY title").fetchall()
        with shop() as db:
            prices = dict(db.execute("SELECT art,cents FROM offers").fetchall())
            orders = db.execute("""SELECT *,datetime(created,'unixepoch') AS date
                                   FROM orders ORDER BY created DESC""").fetchall()
        html = """<!doctype html><meta name=viewport content="width=device-width,initial-scale=1">
        <title>Digital editions | Celestial Hue</title><style>
        body{font:16px system-ui;max-width:850px;margin:3em auto;padding:1em;background:#faf7f1;color:#211e20}
        h1,h2{font:normal 2em Georgia}form{display:flex;gap:10px;align-items:center;flex-wrap:wrap;
        border-top:1px solid #ccc;padding:12px 0}strong{flex:1;min-width:150px}
        button,input{font:inherit;padding:8px;border:1px solid #888;border-radius:5px}
        button{background:#211e20;color:white;cursor:pointer}input{width:95px}
        .guide{flex:1 0 100%;font-size:14px;line-height:1.8;color:#403b36}
        .guide span,.guide b{display:inline-block;margin-right:18px}
        .guide span:first-of-type{color:#205d45;font-weight:600}
        summary{cursor:pointer;text-decoration:underline;text-underline-offset:3px}
        table{width:100%;text-align:left;border-collapse:collapse;font-size:clamp(12px,3vw,14px)}
        th,td{padding:4px;border-bottom:1px solid #ddd5c7}
        .warn{color:#943e20;flex-basis:100%}form{scroll-margin:12px}
        </style>
        <p>CELESTIAL HUE / OWNER ONLY / TEST MODE</p><h1>Digital editions</h1>
        <a href="/gallery?test=1">Open test gallery</a> &nbsp; <a href="#orders">Order history</a>
        <p>Set a USD price to offer the uploaded file. Clear the price and save to remove it.</p>
        <h2>Print resolution</h2>
        <p>Maximum uncropped sizes in inches, width × height. Aim for 360 PPI or use 300 PPI for a larger print.
        These estimates use the download's pixels. Check sharpness separately at full zoom.</p>"""
        for i, title, filename in works:
            try:
                guide = print_guide(*image_size(file_path(filename)))
            except (HTTPException, OSError, ValueError, SyntaxError, Image.DecompressionBombError):
                guide = '<strong class="warn">Resolution unavailable. Check the original before listing.</strong>'
            price = f"{prices[i]/100:.2f}" if i in prices else ""
            html += f"""<form id="a{i}" method=post action="/digital/offer/{i}">
            <img loading=lazy width=52 src="/api/gallery-artworks/{i}/image?width=320" alt="">
            <strong>{escape(title)} #{i}</strong><label>$ <input type=number name=price
            step=.01 min=.50 max=999999.99 value="{price}"></label><button>Save</button>{guide}</form>"""
        html += '<h2 id="orders">Test orders · UTC</h2>'
        for o in orders:
            status = "Download requested" if o["downloaded"] else "Paid" if o["paid"] else "Unpaid"
            html += (f'<p>{o["date"]} · {escape(o["title"])} · ${o["cents"]/100:.2f} · {status}'
                     f'<br><small>{escape(o["payment"] or o["id"])}</small></p>')
        response = HTMLResponse(html)
        # A new browser receives an independent, signed, expiring capability.
        stamp = str(int(time.time()) + 86400) + '.' + secrets.token_hex(24)
        try:
            browser(request)
        except HTTPException:
            response.set_cookie(COOKIE, stamp+"."+sign(stamp), secure=True, httponly=True,
                                samesite="lax", max_age=86400)
        return response

    @router.post("/offer/{art}", dependencies=[Depends(owner)])
    def offer(request: Request, art: int, price: str = Form("")):
        require(request.headers.get("origin") == SITE)
        if not price:
            with shop() as db:
                db.execute("DELETE FROM offers WHERE art=?", (art,))
        else:
            import re
            require(re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,2})?", price), 400)
            cents = int(Decimal(price)*100)
            require(cents >= 50, 400)
            with closing(connect()) as db:
                row = db.execute(f"SELECT filename FROM artworks WHERE id=? AND {VISIBLE}", (art,)).fetchone()
            require(row, 404)
            name = row[0]
            sha = digest(original(name))
            with shop() as db:
                db.execute("INSERT OR REPLACE INTO offers VALUES(?,?,?,?)", (art,name,sha,cents))
        return RedirectResponse(f"/digital/manage#a{art}", 303)

    @router.get("/prices")
    def prices(request: Request):
        browser(request)
        with shop() as db:
            return dict(db.execute("SELECT art,cents FROM offers").fetchall())

    @router.post("/checkout/{art}")
    def checkout(request: Request, art: int, expected: int = Form(...)):
        who = browser(request)
        require(request.headers.get("origin") == SITE)
        with closing(connect()) as db:
            work = db.execute(f"SELECT title,filename FROM artworks WHERE id=? AND {VISIBLE}", (art,)).fetchone()
        with shop() as db:
            offer = db.execute("SELECT * FROM offers WHERE art=?", (art,)).fetchone()
            require(work and offer and offer["cents"] == expected and work[1] == offer["file"]
                    and digest(original(work[1])) == offer["hash"], 409)
            db.execute("BEGIN IMMEDIATE")
            now = int(time.time())
            prior = db.execute("""SELECT id FROM orders WHERE browser=? AND art=? AND hash=?
                AND cents=? AND paid IS NULL AND created>?""",
                (who,art,offer["hash"],expected,now-900)).fetchone()
            oid = prior[0] if prior else secrets.token_hex(20)
            if not prior:
                db.execute("""INSERT INTO orders(id,art,title,file,hash,cents,browser,created)
                    VALUES(?,?,?,?,?,?,?,?)""", (oid,art,work[0],work[1],offer["hash"],expected,who,now))
        session = stripe(oid, {
            "mode":"payment", "allowed_payment_method_types[0]":"card", "client_reference_id":oid,
            "line_items[0][quantity]":"1", "line_items[0][price_data][currency]":"usd",
            "line_items[0][price_data][unit_amount]":str(expected),
            "line_items[0][price_data][product_data][name]":"Digital edition - "+work[0][:180],
            "success_url":SITE+"/digital/receipt/"+oid, "cancel_url":SITE+"/gallery?test=1"})
        require(session["livemode"] is False and session["id"].startswith("cs_test_")
                and session["url"].startswith("https://checkout.stripe.com/"), 502)
        with shop() as db:
            db.execute("UPDATE orders SET session=? WHERE id=?", (session["id"],oid))
        return RedirectResponse(session["url"], 303)

    def settle(sid):
        with shop() as db:
            o = db.execute("SELECT * FROM orders WHERE session=?", (sid,)).fetchone()
        if not o or o["paid"]:
            return
        s = stripe(sid)
        require(s["id"] == sid and s["livemode"] is False and s["mode"] == "payment"
                and s["client_reference_id"] == o["id"] and s["currency"] == "usd"
                and s["amount_total"] == o["cents"], 409)
        if s["status"] == "complete" and s["payment_status"] == "paid" and s.get("payment_intent"):
            with shop() as db:
                db.execute("""UPDATE orders SET paid=?,payment=? WHERE session=? AND paid IS NULL""",
                           (int(time.time()),s["payment_intent"],sid))

    @router.post("/webhook")
    async def webhook(request: Request):
        body = await request.body()
        parts = [x.strip().partition("=") for x in request.headers.get("stripe-signature","").split(",")]
        stamp = next((v for k,_,v in parts if k=="t"), "")
        require(stamp.isascii() and stamp.isdigit() and len(stamp)<=11 and abs(time.time()-int(stamp))<=300,400)
        sig = hmac.new(settings()[1].encode(),stamp.encode()+b"."+body,"sha256").hexdigest()
        require(any(k=="v1" and v.isascii() and hmac.compare_digest(sig,v) for k,_,v in parts),400)
        event = json.loads(body)
        if event.get("livemode") is False and event.get("type") == "checkout.session.completed":
            from starlette.concurrency import run_in_threadpool
            await run_in_threadpool(settle,event["data"]["object"]["id"])
        return {"received":True}

    def lookup(request, oid):
        with shop() as db:
            row = db.execute("SELECT * FROM orders WHERE id=? AND browser=?", (oid,browser(request))).fetchone()
        require(row and row["session"],404)
        return row

    @router.get("/receipt/{oid}")
    def receipt(request: Request, oid: str):
        settle(lookup(request,oid)["session"])
        o = lookup(request,oid)
        if not o["paid"]:
            return HTMLResponse("Payment pending. Refresh to check again.",202)
        require(time.time()-o["paid"] < 86400, 410)
        return HTMLResponse(f"""<!doctype html><html lang="en"><meta charset="utf-8">
          <meta name="viewport" content="width=device-width, initial-scale=1">
          <title>Download artwork | Celestial Hue</title>
          <style>body{{max-width:34rem;margin:10vh auto;padding:1.5rem;background:#faf6ef;
          color:#201c16;font:1rem/1.55 system-ui}}h1{{font:2.1rem Georgia}}
          a{{color:inherit}}a[download]{{display:inline-block;background:#231e18;color:white;
          padding:1rem 1.5rem;border-radius:.35rem;text-decoration:none;font-weight:bold}}</style>
          <main>CELESTIAL HUE &middot; TEST PAYMENT VERIFIED
          <h1>{escape(o["title"])}</h1>
          <a download href="/digital/file/{oid}">Download artwork</a>
          <p>If the file does not appear in Downloads, check your browser's download panel.
          You can retry here during this test session without paying again.</p>
          <a href="/gallery?test=1">Return to gallery</a></main></html>""",
          headers={"Cache-Control":"private, no-store","Referrer-Policy":"no-referrer"})

    @router.get("/file/{oid}")
    def download(request: Request, oid: str):
        o = lookup(request,oid)
        require(o["paid"] and time.time()-o["paid"] < 86400)
        content = original(o["file"])
        require(digest(content) == o["hash"],409)
        with shop() as db:
            db.execute("UPDATE orders SET downloaded=coalesce(downloaded,?) WHERE id=?", (int(time.time()),oid))
        name = f'Celestial-Hue-{o["art"]}{Path(o["file"]).suffix}'
        mime = {".jpg":"image/jpeg", ".jpeg":"image/jpeg", ".png":"image/png",
                ".webp":"image/webp"}[Path(name).suffix.lower()]
        return Response(content,media_type=mime,headers={
            "Content-Disposition":f'attachment; filename="{name}"',"Cache-Control":"private, no-store"})
    return router
