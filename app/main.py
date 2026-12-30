import asyncio, base64, binascii, hashlib, hmac, ipaddress, json, os, re, secrets, time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
import httpx
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.formparsers import MultiPartParser
from . import billing, exports, store
from .content import PAGES, UI, SAMPLES
from .engine import check as engine, docs, kosit, semantic

HERE = Path(__file__).parent
BASE = os.environ.get("BASE_URL", "http://localhost:8000")
OLD = {h for h in os.environ.get("OLD_HOSTS", "").split(",") if h}  # earlier addresses: pages move to BASE, API calls and forms keep working there
GADS = {"id": os.environ.get("GOOGLE_ADS_ID", "").strip(), "check": os.environ.get("GOOGLE_ADS_CHECK_LABEL", "").strip(), "purchase": os.environ.get("GOOGLE_ADS_PURCHASE_LABEL", "").strip()}
SECRET = os.environ.get("LICENCE_SECRET") or secrets.token_hex(32)
os.environ.setdefault("LICENCE_SECRET", SECRET)
STATS = os.environ.get("STATS_TOKEN", "")
FREE_PER_DAY, SAMPLE_PER_DAY, FREE_GLOBAL = 5, 40, 3000
VER = hashlib.sha256(b"".join((HERE / "static" / f).read_bytes() for f in ("app.css", "app.js", "og-de.png", "og-en.png"))).hexdigest()[:10]
MAX_BODY = 12 * 1024 * 1024
MultiPartParser.spool_max_size = MAX_BODY + 1024 * 1024  # uploads never roll over to a temporary file on disk
BOT = re.compile(r"bot|crawl|spider|slurp|preview|headless|curl|wget|python|monitor|uptime|scan|facebookexternal|lighthouse", re.I)
ENGINE = re.compile(r"https?://(?:[\w-]+\.)*(google|bing|duckduckgo|ecosia|startpage|qwant|yahoo)\.[a-z.]{2,6}(?:/|$)", re.I)  # which search engine a visit came from, counted without any identifier
SOCIAL_X = re.compile(r"https?://(?:[\w-]+\.)*(?:t\.co|x\.com|twitter\.com)(?:/|$)", re.I)  # visits from X / t.co, counted as plain daily totals without identifiers
_checks = asyncio.Semaphore(8)


@asynccontextmanager
async def life(app):
    await asyncio.to_thread(store.init); ts = [asyncio.create_task(reconcile()), asyncio.create_task(expire()), asyncio.create_task(kosit.serve())]; yield; [t.cancel() for t in ts]


app = FastAPI(lifespan=life, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
tpl = Jinja2Templates(directory=HERE / "templates")
tpl.env.filters["faqld"] = lambda items: {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in items]}
tpl.env.filters["n"] = lambda x, lang: f"{x:,}".replace(",", "." if lang == "de" else ",")
tpl.env.trim_blocks = tpl.env.lstrip_blocks = True


async def reconcile():
    """Finish paid sessions whose browser never came back from Stripe."""
    while True:
        await asyncio.sleep(600)
        try:
            d = await billing.call("GET", "checkout/sessions", {"status": "complete", "created[gte]": int(time.time()) - 7200, "limit": 100})
            for s in d["data"]:
                if s.get("metadata", {}).get("app") == "belegsieb":
                    r = await billing.finish(s["id"])
                    if r and r[2]: await ev("paid", r[1], r[3])
        except Exception: pass


async def expire():
    """Delete the counters of all earlier days: at start and then every hour. Oldest possible entry: 25 hours."""
    while True:
        try: await asyncio.to_thread(store.purge_rate, datetime.fromtimestamp(time.time(), timezone.utc).strftime("%Y-%m-%d"))
        except Exception as e: print(json.dumps({"event": "expire_error", "type": type(e).__name__}), flush=True)
        await asyncio.sleep(3600)


def day(): return datetime.now(timezone.utc).strftime("%Y-%m-%d")
def is_internal(req): return is_test(req) or req.cookies.get("bs_internal") == "1" or req.headers.get("x-bs-internal") == "1"
TEST = hmac.new(SECRET.encode(), b"test-limits", hashlib.sha256).hexdigest()[:32]
def is_test(req): return hmac.compare_digest(req.headers.get("x-bs-test", "").encode(), TEST.encode())
async def ev(name, detail="", internal=False):
    try: await asyncio.to_thread(store.event, day(), name, detail, internal)
    except Exception: pass


def visitor(req):
    """Keyed daily hash of the address; the key input changes every day, rows older than yesterday are deleted."""
    ip = (req.headers.get("x-forwarded-for") or (req.client.host if req.client else "0")).split(",")[-1].strip()
    try:
        a = ipaddress.ip_address(ip)
        if a.version == 6: ip = str(ipaddress.ip_network(ip + "/64", strict=False))
    except ValueError: ip = "unknown"
    return hmac.new(SECRET.encode(), f"ip:{day()}:{ip}".encode(), hashlib.sha256).hexdigest()[:32]


@app.middleware("http")
async def guard(req: Request, call_next):
    if OLD and req.headers.get("host") in OLD and req.method in ("GET", "HEAD") and not req.url.path.startswith(("/api/", "/static/", "/healthz")):
        # the return from the payment page moves too, so that the login cookie is set on the new address
        back = req.url.path.startswith("/billing/")
        return RedirectResponse(BASE + req.url.path + ("?" + req.url.query if req.url.query else ""), 307 if back else 301, headers={"Cache-Control": "no-store"} if back else None)
    n = req.headers.get("content-length")
    if req.method in ("POST", "PUT") and (not n or not n.isdigit() or int(n) > MAX_BODY):
        return JSONResponse({"error": {"code": "too_big", "message": "Max. 8 MB / 8 MB maximum."}}, 413)
    if req.method == "POST" and not req.url.path.startswith("/api/v1/"):
        o = req.headers.get("origin")
        if (o and o != "null" and o.rstrip("/") not in {BASE, *("https://" + h for h in OLD)}) or req.headers.get("sec-fetch-site") in ("cross-site",): return JSONResponse({"error": {"code": "origin", "message": "Cross-site request refused."}}, 403)
    r = await call_next(req)
    h = r.headers
    h["X-Content-Type-Options"], h["Referrer-Policy"], h["X-Frame-Options"] = "nosniff", "strict-origin-when-cross-origin", "DENY"
    h["Strict-Transport-Security"] = "max-age=31536000"
    h["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    g = " https://www.googletagmanager.com https://www.googleadservices.com https://googleads.g.doubleclick.net https://ad.doubleclick.net https://pagead2.googlesyndication.com https://www.google.com https://www.google.de" if GADS["id"] else ""
    h["Content-Security-Policy"] = f"default-src 'none'; script-src 'self'{g}; style-src 'self'; img-src 'self' data:{g}; connect-src 'self'{g}; font-src 'self'; form-action 'self' https://checkout.stripe.com https://billing.stripe.com; base-uri 'none'; frame-ancestors 'none'; manifest-src 'self'"
    if req.url.path.startswith("/static/"): h["Cache-Control"] = "public, max-age=31536000, immutable" if req.query_params.get("v") else "public, max-age=3600"
    elif "cache-control" not in h: h["Cache-Control"] = "no-store" if req.url.path.startswith(("/api", "/billing", "/account", "/app", "/de/app")) else "public, max-age=300"
    return r


def page(req, name, lang, status=200, **kw):
    p = PAGES.get(name, {})
    ctx = {"t": UI[lang], "lang": lang, "p": p, "name": name, "base": BASE, "v": VER, "gads": GADS, "path": p.get("path", req.url.path), "alts": p.get("alts", {}), "samples": [{"id": k, "name": s["name"], "hint": s["hint"], "bad": s["bad"]} for k, s in SAMPLES[lang].items() if s.get("set") == p.get("samples")],
           "noindex": p.get("noindex", False), "other_url": p.get("alts", {}).get(UI[lang]["other"][1]) or (UI["en" if lang == "de" else "de"]["app"] if name == "app" else "/account?lang=" + UI[lang]["other"][1] if name == "account" else UI["en" if lang == "de" else "de"]["home"]), "year": datetime.now().year, "free": FREE_PER_DAY, **kw}
    return tpl.TemplateResponse(req, p.get("template", name + ".html"), ctx, status_code=status)


async def lic(req):
    a = req.headers.get("authorization", "")
    return await billing.licence(a[7:].strip() if a.lower().startswith("bearer ") else req.cookies.get("bs_key", ""))


def register(name, p):
    async def view(req: Request):
        if req.query_params.get("internal") == "1":
            r = RedirectResponse(req.url.path, 302); r.set_cookie("bs_internal", "1", max_age=31536000, httponly=True, secure=BASE.startswith("https"), samesite="lax"); return r
        if name == "home_en" and req.query_params.get("lang") != "en":
            if re.search(r"(?:^|,)\s*de\b", req.headers.get("accept-language", ""), re.I) and not (req.headers.get("referer") or "").startswith(BASE):
                q = ("?" + req.url.query) if req.url.query else ""
                return RedirectResponse("/de" + q, 302, headers={"Vary": "Accept-Language, Referer", "Cache-Control": "private, no-store"})
        if not BOT.search(req.headers.get("user-agent", "bot")) and req.method == "GET": 
            asyncio.create_task(ev("view", p["path"], is_internal(req)))
            e = ENGINE.match(req.headers.get("referer", ""))
            if e: asyncio.create_task(ev("search", e[1].lower() + " " + p["path"], is_internal(req)))
            if req.query_params.get("twclid"): asyncio.create_task(ev("ref", "x_ad " + p["path"], is_internal(req)))
            elif SOCIAL_X.match(req.headers.get("referer", "")) or req.query_params.get("utm_source", "").lower() in ("x", "twitter"):
                asyncio.create_task(ev("ref", "x " + p["path"], is_internal(req)))
            utm = re.sub(r"[^a-zA-Z0-9_-]", "", req.query_params.get("utm_campaign", ""))[:40]
            if utm: asyncio.create_task(ev("utm", utm + " " + p["path"], is_internal(req)))
        r = page(req, name, p["lang"])
        if name == "home_en": r.headers["Vary"] = "Accept-Language, Referer"; r.headers["Cache-Control"] = "private, max-age=0"
        return r
    app.add_api_route(p["path"], view, methods=["GET", "HEAD"], response_class=HTMLResponse, name=name)


for _n, _p in PAGES.items():
    if _p.get("path"): register(_n, _p)


# ---------------------------------------------------------------- checks
MSG = {"too_big": ("Die Datei ist größer als 8 MB.", "The file is larger than 8 MB."), "empty": ("Bitte eine Rechnung hochladen oder Text einfügen.", "Please upload an invoice or paste its text."), "timeout": ("Die Datei konnte nicht rechtzeitig gelesen werden. Bitte als PDF mit Textebene oder als Text versuchen.", "The file could not be read in time. Please try a PDF with a text layer or paste the text."),
       "pdf_broken": ("Dieses PDF ist beschädigt und lässt sich nicht öffnen.", "This PDF is damaged and cannot be opened."), "pages": ("Das PDF hat mehr als 50 Seiten. Bitte nur die Rechnung ohne Anlagen hochladen.", "The PDF has more than 50 pages. Please upload the invoice without its attachments."), "pdf_locked": ("Dieses PDF ist passwortgeschützt. Bitte ohne Kennwort speichern.", "This PDF is password protected. Please save it without a password."),
       "no_text": ("Auf dem Beleg war kein lesbarer Text. Bitte schärfer scannen (300 dpi) oder den Text einfügen.", "No readable text on the document. Please scan it more sharply (300 dpi) or paste the text."), "unreadable": ("Das Bild lässt sich nicht lesen.", "The image cannot be read."), "xml_unknown": ("Diese XML-Datei ist keine XRechnung, ZUGFeRD- oder Peppol-Rechnung.", "This XML file is not an XRechnung, ZUGFeRD or Peppol invoice."),
       "xml_broken": ("Diese XML-Datei ist beschädigt und lässt sich nicht lesen. Bitte beim Absender neu anfordern.", "This XML file is damaged and cannot be read. Please ask the sender for a new one."),
       "type": ("Dateityp nicht unterstützt. Möglich sind PDF, XML, JPG, PNG, WebP, TXT und JSON.", "Unsupported file type. PDF, XML, JPG, PNG, WebP, TXT and JSON work."), "short": ("Das ist zu wenig Text für eine Rechnung.", "That is too little text for an invoice."), "json": ("Das JSON ist ungültig.", "The JSON is invalid."),
       "free_limit": ("Ihre 5 kostenlosen Prüfungen für heute sind verbraucht. Mit E-Rechnung-Kontrolle Starter prüfen Sie 1.000 Rechnungen im Monat für 29 € netto.", "You have used today's 5 free checks. E-Rechnung-Kontrolle Starter covers 1,000 invoices a month for €29 net."), "sample_limit": ("Genug Beispiele für heute. Laden Sie eine eigene Rechnung hoch.", "That is enough samples for today. Upload an invoice of your own."),
       "busy": ("Gerade ist viel los. Bitte in ein paar Minuten noch einmal versuchen.", "It is busy right now. Please try again in a few minutes."), "quota": ("Das Monatskontingent ist verbraucht. Sie können im Konto den größeren Plan wählen.", "Your monthly quota is used up. You can switch to the larger plan in your account."), "auth": ("Der Zugangsschlüssel ist ungültig oder das Abo ist beendet.", "The access key is invalid or the subscription has ended."),
       "plan": ("Diese Funktion gehört zu einem bezahlten Plan.", "This feature is part of a paid plan."), "server": ("Unerwarteter Fehler. Die Prüfung wurde nicht gezählt.", "Unexpected error. The check was not counted.")}


def err(code, lang, status): return JSONResponse({"error": {"code": code, "message": MSG[code][0 if lang == "de" else 1]}}, status)


def clean_profile(p):
    if not isinstance(p, dict): return {}
    s = lambda v, n=120: str(v)[:n] if v not in (None, "") else None
    sup = [{"name": s(x.get("name")), "iban": s(x.get("iban"), 40)} for x in (p.get("suppliers") or [])[:2000] if isinstance(x, dict)] if isinstance(p.get("suppliers"), list) else []
    return {"recipient": s(p.get("recipient")), "max_amount": s(p.get("max_amount"), 20), "known_iban": s(p.get("known_iban"), 40), "suppliers": sup}


async def run_check(body, lang, files=None):
    """body: {text | file_base64+filename, captured, profile}"""
    ext, name, prof = body.get("captured"), str(body.get("filename") or "")[:160], clean_profile(body.get("profile"))
    if isinstance(ext, str) and ext.strip():
        try: ext = json.loads(ext)
        except ValueError: raise docs.DocError("json")
    if isinstance(ext, list): ext = ext[0] if ext else None
    if not isinstance(ext, dict): ext = None
    if files is not None: data = files
    elif body.get("file_base64"):
        try: data = base64.b64decode(str(body["file_base64"]).split(",")[-1], validate=True)
        except (binascii.Error, ValueError): raise docs.DocError("type")
    else:
        t = str(body.get("text") or "")
        if t.lstrip()[:1] == "{":
            try: j = json.loads(t)
            except ValueError: raise docs.DocError("json")
            if isinstance(j, dict) and (j.get("text") or j.get("source_text") or j.get("ocr_text")): t = str(j.get("text") or j.get("source_text") or j.get("ocr_text")); ext = ext or j.get("captured") or j.get("fields") or {k: v for k, v in j.items() if engine.captured({k: v})}
        data = t.encode()
    if data.lstrip()[:1] == b"{" and files is not None or name.lower().endswith(".json"):
        try: j = json.loads(data)
        except ValueError: raise docs.DocError("json")
        if isinstance(j, dict) and (j.get("text") or j.get("source_text") or j.get("ocr_text")): data = str(j.get("text") or j.get("source_text") or j.get("ocr_text")).encode(); ext = ext or j.get("captured") or j.get("fields")
    d = await docs.load(name, data)
    if len(re.sub(r"\s", "", d["text"])) < 40 and not d["xml"]: raise docs.DocError("short")
    if len(d["text"]) > 200000: d["text"], d["gap"] = d["text"][:200000], d.get("gap") or "long"
    form = await kosit.validate(d["raw"], d["xml"]["profile"], d["kind"]) if d["xml"] else {"state": "old" if d.get("old") else "broken" if d.get("broken") else "nothing"} if d["kind"] == "pdf" else None
    r = await engine.check(d["text"], d["xml"], d["kind"], d["ocr"], lang, prof, ext, gap=d.get("gap"), form=form)
    r["name"] = name or None
    return r


async def read_body(req):
    ct = req.headers.get("content-type", "")
    if ct.startswith("multipart/"):
        form = await req.form(max_files=1, max_fields=12)
        b = {k: v for k, v in form.items() if isinstance(v, str)}
        for k in ("profile", "captured"):
            if b.get(k):
                try: b[k] = json.loads(b[k])
                except ValueError: raise docs.DocError("json")
        up = form.get("file")
        data = None
        if up is not None and not isinstance(up, str): data = await up.read(); b["filename"] = up.filename
        return b, data
    try: b = json.loads(await req.body())
    except ValueError: raise docs.DocError("json")
    if not isinstance(b, dict): raise docs.DocError("json")
    return b, None


@app.post("/api/check")
@app.post("/api/v1/check")
async def api_check(req: Request):
    lang, api = "de" if req.query_params.get("lang", "de") == "de" else "en", req.url.path.startswith("/api/v1/")
    try: body, data = await read_body(req)
    except docs.DocError as e: return err(e.code, lang, 400)
    if body.get("lang") in ("de", "en"): lang = body["lang"]
    internal, d, L = is_internal(req), day(), await lic(req)
    if api and not L: return err("auth", lang, 401)
    sample = None if api else SAMPLES[lang].get(str(body.get("sample") or ""))
    undo = lambda: None
    if sample:
        body, data = {"text": sample.get("text"), "filename": sample["name"], "profile": sample.get("profile"), "captured": sample.get("captured")}, (HERE / "samples" / sample["file"]).read_bytes() if sample.get("file") else None
        v = visitor(req)
        if await asyncio.to_thread(store.bump, "s:" + v, d, 1000 if is_test(req) else SAMPLE_PER_DAY) is None: return err("sample_limit", lang, 429)
    elif L:
        n = await asyncio.to_thread(store.use, L["sub"], L["start"], L["limit"])
        if n is None: return err("quota", lang, 429)
        L["used"] = n; undo = lambda: store.unuse(L["sub"], L["start"])
    else:
        if body.get("profile") and not {k for k, x in clean_profile(body["profile"]).items() if x} <= {"known_iban"}: body["profile"] = {"known_iban": clean_profile(body["profile"])["known_iban"]}
        v = visitor(req)
        if await asyncio.to_thread(store.bump, "f:" + v, d, 1000 if is_test(req) else FREE_PER_DAY) is None:
            await ev("limit", "", internal); return err("free_limit", lang, 429)
        if await asyncio.to_thread(store.bump, "global", d, FREE_GLOBAL) is None: await asyncio.to_thread(store.unbump, "f:" + v, d); return err("busy", lang, 503)
        undo = lambda: store.unbump("f:" + v, d)
    try:
        async with _checks: r = await asyncio.wait_for(run_check(body, lang, data), 110)
    except docs.DocError as e:
        await asyncio.to_thread(undo); return err(e.code, lang, 400)
    except asyncio.TimeoutError:
        await asyncio.to_thread(undo); return err("timeout", lang, 504)
    except Exception as e:
        await asyncio.to_thread(undo); print(json.dumps({"event": "check_error", "type": type(e).__name__}), flush=True); return err("server", lang, 500)
    if not r["model_ok"] and not sample:
        await asyncio.to_thread(undo)
        if L: L["used"] -= 1
    await ev("sample" if sample else "check", ("paid " if L else "free ") + r["kind"] + " " + r["verdict"], internal or bool(L and L["internal"]))
    r["sample"] = bool(sample)
    if sample and sample.get("text"): r["text"] = sample["text"]
    if L: r["quota"] = {"used": L["used"], "limit": L["limit"]}
    elif not sample: r["quota"] = {"used": (await asyncio.to_thread(store.run, "SELECT n FROM rate WHERE bucket=%s AND day=%s", "f:" + v, d, one=True) or (0,))[0], "limit": FREE_PER_DAY}
    return JSONResponse(r)


@app.post("/api/export/{kind}")
async def export(kind: str, req: Request):
    try: b = json.loads(await req.body()); rows = b["rows"]; assert isinstance(rows, list) and 0 < len(rows) <= 1000 and all(isinstance(r, dict) for r in rows)
    except Exception: return err("json", "de", 400)
    lang = "de" if b.get("lang") == "de" else "en"
    if kind == "csv":
        await ev("export", "csv", is_internal(req))
        return Response(exports.review_csv(rows, lang), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="e-rechnung-kontrolle-pruefliste.csv"' if lang == "de" else 'attachment; filename="e-rechnung-kontrolle-review-list.csv"'})
    if kind == "datev":
        if not await lic(req): return err("plan", lang, 402)
        try: out = exports.datev(rows, b.get("datev") or {})
        except exports.ExportError as e: return JSONResponse({"error": {"code": "export", "message": str(e)}}, 400)
        await ev("export", "datev", is_internal(req))
        return Response(out, media_type="text/csv; charset=windows-1252", headers={"Content-Disposition": 'attachment; filename="EXTF_Buchungsstapel_E-Rechnung-Kontrolle.csv"'})
    return err("json", lang, 404)


# ---------------------------------------------------------------- billing and account
@app.post("/billing/checkout")
async def checkout(req: Request):
    f = await req.form(); lang = "de" if f.get("lang") == "de" else "en"; plan = f.get("plan")
    if plan not in billing.PLANS or f.get("accept") != "1": return page(req, "problem", lang, 400, msg=UI[lang]["need_accept"])
    if await asyncio.to_thread(store.bump, "c:" + visitor(req), day(), 1000 if is_test(req) else 20) is None: return page(req, "problem", lang, 429, msg=MSG["busy"][0 if lang == "de" else 1])
    internal = is_internal(req)
    try: url = await billing.checkout(plan, lang, internal)
    except (billing.StripeError, httpx.HTTPError) as e:
        print(json.dumps({"event": "checkout_error", "type": str(e)[:120]}), flush=True); return page(req, "problem", lang, 502, msg=UI[lang]["checkout_down"])
    await ev("checkout", plan, internal)
    return RedirectResponse(url, 303)


def signed_in(url, key):
    r = RedirectResponse(url, 303); r.set_cookie("bs_key", key, max_age=34560000, httponly=True, secure=BASE.startswith("https"), samesite="lax"); r.headers["Cache-Control"] = "no-store"; return r


@app.get("/billing/done")
async def done(req: Request, session_id: str = "", lang: str = "de"):
    lang = "de" if lang == "de" else "en"
    try: r = await billing.finish(session_id)
    except (billing.StripeError, httpx.HTTPError): r = None
    if not r: return page(req, "problem", lang, 400, msg=UI[lang]["session_bad"])
    if r[2]: await ev("paid", r[1], r[3])
    q = f"/account?welcome=1&lang={lang}"
    if r[2] and not r[3]:
        q += f"&pv={billing.PLANS[r[1]]['price']}&ptx={hashlib.sha256(session_id.encode()).hexdigest()[:16]}"
    return signed_in(q, r[0])


@app.get("/account")
async def account(req: Request, lang: str = "de", welcome: str = "", pv: str = "", ptx: str = ""):
    lang = "de" if lang == "de" else "en"; L = await lic(req)
    pconv = {"value": pv, "tx": re.sub(r"[^a-f0-9]", "", ptx)[:16]} if (welcome == "1" and L and pv in ("29", "99") and ptx) else None
    return page(req, "account", lang, L=L, key=req.cookies.get("bs_key") if L else None, welcome=welcome == "1" and L, pconv=pconv, end=datetime.fromtimestamp(L["end"], timezone.utc).strftime("%d.%m.%Y" if lang == "de" else "%d %b %Y") if L else None, failed=None)


@app.post("/account/login")
async def login(req: Request):
    f = await req.form(); lang = "de" if f.get("lang") == "de" else "en"
    if req.headers.get("host") in OLD: return page(req, "problem", lang, 409, msg=("E-Rechnung-Kontrolle hat eine neue Adresse. Bitte melden Sie sich dort an: " if lang == "de" else "E-Rechnung-Kontrolle has a new address. Please sign in there: ") + BASE + "/account?lang=" + lang)
    if await asyncio.to_thread(store.bump, "l:" + visitor(req), day(), 15) is None: return page(req, "problem", lang, 429, msg=MSG["busy"][0 if lang == "de" else 1])
    key, email, num = str(f.get("key") or "").strip(), str(f.get("email") or "").strip(), str(f.get("invoice") or "").strip().upper()
    try:
        if key: key = key if await billing.licence(key) else None
        elif email and re.fullmatch(r"[A-Z0-9]{4,20}-[0-9]{3,8}", num): key = await billing.recover(email, num)
    except (billing.StripeError, httpx.HTTPError): key = None
    if not key: return page(req, "account", lang, 400, L=None, key=None, welcome=False, failed=UI[lang]["login_failed"])
    return signed_in("/account?lang=" + lang, key)


@app.post("/account/logout")
async def logout(req: Request):
    r = RedirectResponse("/account", 303); r.delete_cookie("bs_key"); return r


@app.post("/account/portal")
async def portal(req: Request):
    f = await req.form(); lang = "de" if f.get("lang") == "de" else "en"; L = await lic(req)
    if not L: return RedirectResponse("/account?lang=" + lang, 303)
    try: return RedirectResponse(await billing.portal(L["customer"], lang), 303)
    except (billing.StripeError, httpx.HTTPError): return page(req, "problem", lang, 502, msg=UI[lang]["checkout_down"])


async def workspace(req, lang):
    L = await lic(req)
    return page(req, "app", lang, L=L)
@app.get("/de/app")
async def app_de(req: Request): return await workspace(req, "de")
@app.get("/app")
async def app_en(req: Request): return await workspace(req, "en")


# ---------------------------------------------------------------- plumbing
@app.get("/healthz")
async def healthz():
    try: await asyncio.to_thread(store.run, "SELECT 1", one=True)
    except Exception: return JSONResponse({"ok": False}, 503)
    return {"ok": True, "format_check": await kosit.ready(), "model_key": bool(os.environ.get("DM_API_KEY")), "stripe": bool(os.environ.get("STRIPE_SECRET_KEY")), "db": "postgres" if store.URL else "memory", "rev": os.environ.get("SOURCE_COMMIT", "")[:12]}


@app.get("/stats")
async def stats(req: Request):
    if not STATS or not hmac.compare_digest(req.headers.get("authorization", "").encode(), ("Bearer " + STATS).encode()): return PlainTextResponse("not found", 404)
    rows = await asyncio.to_thread(store.run, "SELECT day,event,detail,internal,n FROM funnel ORDER BY day,event,detail", all=True)
    return {"rows": [dict(zip(("day", "event", "detail", "internal", "n"), r)) for r in rows]}


@app.get("/robots.txt", response_class=PlainTextResponse)
async def robots(): return f"User-agent: *\nAllow: /\nDisallow: /api/\nDisallow: /account\nDisallow: /billing/\n\nSitemap: {BASE}/sitemap.xml\n"


@app.get("/sitemap.xml")
async def sitemap():
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">']
    for p in PAGES.values():
        if p.get("path") and not p.get("noindex"):
            alts = "".join(f'<xhtml:link rel="alternate" hreflang="{l}" href="{BASE}{u}"/>' for l, u in p.get("alts", {}).items())
            out.append(f"<url><loc>{BASE}{p['path']}</loc><lastmod>{p.get('updated', '2026-12-28')}</lastmod>{alts}</url>")
    return Response("\n".join(out + ["</urlset>"]), media_type="application/xml")


INDEXNOW = "da280e218da10e220691e6e32f73e373"  # public by design: proves that the notification comes from this site
@app.get(f"/{INDEXNOW}.txt", response_class=PlainTextResponse)
async def indexnow(): return INDEXNOW


@app.get("/llms.txt", response_class=PlainTextResponse)
async def llms():
    return "# E-Rechnung-Kontrolle\n\n> Checks incoming invoices before they are posted or paid: arithmetic, mandatory content under section 14 of the German VAT act, IBAN changes, and XML against PDF for e-invoices. Free check without an account; EUR 29 and EUR 99 per month net.\n\n" + "\n".join(f"- [{p['title']}]({BASE}{p['path']}): {p['desc']}" for p in PAGES.values() if p.get("path") and not p.get("noindex"))


@app.get("/favicon.ico")
async def fav(): return RedirectResponse("/static/icon.svg", 301)


@app.exception_handler(404)
async def nf(req, exc):
    lang = "de" if req.url.path.startswith("/de") else "en"
    if req.url.path.startswith("/api"): return JSONResponse({"error": {"code": "not_found", "message": "Not found."}}, 404)
    return page(req, "problem", lang, 404, msg=UI[lang]["nf"])


@app.exception_handler(Exception)
async def boom(req, exc):
    print(json.dumps({"event": "error", "type": type(exc).__name__, "path": req.url.path[:80]}), flush=True)
    return JSONResponse({"error": {"code": "server", "message": MSG["server"][1]}}, 500)
