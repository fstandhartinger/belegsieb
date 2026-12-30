"""Fast tests without network: the model is replaced by a stub, Stripe by canned answers."""
import base64, io, json, os, re, sys, time
from pathlib import Path
import pytest
from html import unescape
os.environ.pop("DATABASE_URL", None); os.environ.update(LICENCE_SECRET="test-secret", STATS_TOKEN="stat", BASE_URL="http://testserver")
ROOT = Path(__file__).parents[2]; sys.path.insert(0, str(ROOT))
from fastapi.testclient import TestClient
from app import billing, exports, main, store
from app.content import PAGES, SAMPLES
from app.engine import docs, fields, kosit, semantic

UA = {"user-agent": "Mozilla/5.0 Chrome/130"}
SETS = [json.loads(l) for l in (ROOT / "tests/eval/data/set2_blind.jsonl").open()]
GOOD = next(c["text"] for c in SETS if not c["expect"] and "Rechnung" in c["text"])

@pytest.fixture(autouse=True)
def model(monkeypatch):
    async def ask(text, q):
        return {k: {"type": "choice", "choice": "invoice" if k == "doc_type" else "taxed", "confidence": .99, "probabilities": {}} if k in semantic.CHOICE else {"type": "noul", "noul": .02 if k in ("bank_change", "holder_differs") else .98} for k in q}
    monkeypatch.setattr(semantic, "ask", ask)
    async def serve(): pass
    async def validate(raw, profile, kind=""):
        bad = b"BuyerReference" not in raw and "xrechnung" in (profile or "")
        return {"name": kosit.label(profile, kind), "profile": profile, "state": "fail" if bad else "pass", "scope": "full", "schema": True, "errors": int(bad), "warnings": 0, "items": [{"code": "BR-DE-15", "level": "error", "text": "x", "de": "y", "where": "", "n": 1}] if bad else [], "rules": kosit.RULES}
    monkeypatch.setattr(kosit, "serve", serve); monkeypatch.setattr(kosit, "validate", validate)

@pytest.fixture
def c():
    with TestClient(main.app, headers=UA) as x: yield x

def ip(n): return {"x-forwarded-for": f"198.51.100.{n}"}

def test_pages_seo(c):
    titles, descs = set(), set()
    for p in PAGES.values():
        if not p.get("path"): continue
        r = c.get(p["path"], headers={"accept-language": "en"}); h = r.text; assert r.status_code == 200, p["path"]
        if p.get("noindex"): continue
        t = unescape(re.search(r"<title>(.*?)</title>", h)[1]); d = unescape(re.search(r'name="description" content="(.*?)"', h)[1])
        assert t not in titles and d not in descs and len(t) <= 70 and (len(d) <= 170 and len(d) >= 70 or "E-Rechnung-Kontrolle" in t or p["path"].strip("/").split("/")[-1] in ("impressum","imprint","datenschutz","privacy","agb","terms")), (p["path"], len(t), len(d)); titles.add(t); descs.add(d)
        assert h.count("<h1") == 1 and f'rel="canonical" href="http://testserver{p["path"]}"' in h, p["path"]
        for j in re.findall(r'<script type="application/ld\+json">(.*?)</script>', h, re.S): json.loads(j)
        assert "style=" not in h and not re.search(r"<script(?![^>]*(src=|ld\+json|application/json))", h), p["path"]
        for u in re.findall(r'href="(/[^"#?]*)', h): assert c.get(u, follow_redirects=True).status_code == 200, (p["path"], u)
        for u in re.findall(r'content="http://testserver(/static/[^"?]+)', h): assert (ROOT / "app" / u[1:]).exists(), u
    s = c.get("/sitemap.xml").text
    for p in PAGES.values():
        if p.get("path"): assert (f"<loc>http://testserver{p['path']}</loc>" in s) != bool(p.get("noindex")), p["path"]
    assert "Sitemap:" in c.get("/robots.txt").text and c.get("/nope").status_code == 404

@pytest.mark.parametrize("lang", ["de", "en"])
def test_samples(c, lang):
    for k, s in SAMPLES[lang].items():
        r = c.post("/api/check?lang=" + lang, json={"sample": k}).json(); assert (r["verdict"] != "clean") == bool(s["bad"]) or s["bad"], (k, r["verdict"])

def test_limit_and_refund(c):
    for i in range(5): assert c.post("/api/check", json={"text": GOOD}, headers=ip(1)).json()["quota"]["used"] == i + 1
    r = c.post("/api/check", json={"text": GOOD}, headers={**ip(1), "x-bs-internal": "1"}); assert r.status_code == 429 and "29" in r.json()["error"]["message"]
    for _ in range(7): assert c.post("/api/check", json={"text": "kurz"}, headers=ip(2)).json()["error"]["code"] == "short"
    assert c.post("/api/check", json={"text": GOOD}, headers=ip(2)).json()["quota"]["used"] == 1
    assert c.post("/api/check", json={"text": GOOD}, headers={"x-forwarded-for": "9.9.9.9, 198.51.100.1"}).status_code == 429  # spoofed first hop

@pytest.mark.parametrize("name,data,code", [("a.pdf", b"%PDF-1.4 broken", "pdf_broken"), ("a.exe", b"MZ\0\0\0\0", "type"), ("a.xml", b"<a><b/></a>", "xml_unknown"), ("a.xml", b'<!DOCTYPE x [<!ENTITY a "b">]><x>&a;</x>', None), ("a.png", b"\x89PNG\r\n\x1a\nxxx", "unreadable"), ("a.json", b"{", "json"), ("a.txt", b"", "empty")])
def test_bad_files(c, name, data, code):
    r = c.post("/api/check", files={"file": (name, data)}, headers=ip(3)); assert r.status_code == 400 and (code is None or r.json()["error"]["code"] == code), r.text

def test_origin_and_size(c):
    assert c.post("/api/check", json={"text": GOOD}, headers={"origin": "https://evil.example"}).status_code == 403
    assert c.post("/api/check", content=b"x" * (13 << 20)).status_code == 413

def test_captured_and_known_iban(c):
    r = c.post("/api/check", json={"text": GOOD, "captured": {"gross": "1.00", "iban": "DE00"}, "profile": {"known_iban": "DE89370400440532013000"}}, headers=ip(4)).json()
    k = {x["key"]: x["status"] for x in r["findings"]}; assert k["f_gross"] == "fail" and k["iban_known"] == "fail"

def test_api_needs_key(c):
    assert c.post("/api/v1/check", json={"text": GOOD}).status_code == 401 and c.post("/api/export/datev", json={"rows": [{}]}).status_code == 402

def test_billing_flow(c, monkeypatch):
    now = int(time.time()); sub = {"id": "sub_1", "customer": "cus_1", "status": "active", "created": now, "metadata": {"app": "belegsieb", "plan": "kanzlei"}, "latest_invoice": "in_1", "items": {"data": [{"price": {"lookup_key": "belegsieb_kanzlei_monthly"}, "current_period_start": now, "current_period_end": now + 2592000}]}}
    ses = {"id": "cs_live_1", "status": "complete", "created": now, "metadata": {"app": "belegsieb", "plan": "kanzlei"}, "subscription": sub}; seen = []
    async def call(m, p, d=None):
        seen.append((m, p, d))
        if p == "prices": return {"data": [{"id": "price_1"}]}
        if p == "checkout/sessions": return {"url": "https://checkout.stripe.com/x"}
        if p.startswith("checkout/sessions/"): return ses
        if p.startswith("subscriptions/"): return sub
        if p == "customers": return {"data": [{"id": "cus_1"}] if d["email"].lower() == "a@b.de" else []}
        if p == "invoices": return {"data": [{"number": "ABCD1234-0001", "customer_email": "A@b.de", "subscription": "sub_1"}]}
        if p == "invoices/search": return {"data": [{"number": "ABCD1234-0001", "customer_email": "A@b.de", "subscription": "sub_1"}]}
        if p == "billing_portal/sessions": return {"url": "https://billing.stripe.com/x"}
        raise billing.StripeError("x")
    monkeypatch.setattr(billing, "call", call)
    assert c.post("/billing/checkout", data={"plan": "starter", "lang": "de"}).status_code == 400
    assert c.post("/billing/checkout", data={"plan": "starter", "lang": "de", "accept": "1"}, follow_redirects=False).headers["location"].startswith("https://checkout")
    r = c.get("/billing/done?session_id=cs_live_1&lang=de", follow_redirects=False); assert r.status_code == 303; key = c.cookies["bs_key"]
    h = c.get("/account?lang=de").text; assert key in h and "Kanzlei" in h
    a = {"authorization": "Bearer " + key}; r = c.post("/api/v1/check", json={"text": GOOD}, headers=a).json(); assert r["quota"] == {"used": 1, "limit": 5000}
    out = c.post("/api/export/datev", json={"rows": [r], "datev": {"berater": 1001, "mandant": 1, "konto": 3400, "gegenkonto": 70000}}, headers=a); assert out.status_code == 200, out.text
    L = out.content.decode("cp1252").split("\r\n"); assert L[0].startswith('"EXTF";700;21;"Buchungsstapel";13;') and len(L[0].split(";")) == 31 and all(len(x.split(";")) == 125 for x in L[1:3])
    c.cookies.clear(); assert c.post("/account/login", data={"email": "a@b.de", "invoice": "ABCD1234-0001", "lang": "de"}, follow_redirects=False).status_code == 303 and c.cookies["bs_key"] == key
    c.cookies.clear(); assert c.post("/account/login", data={"email": "x@b.de", "invoice": "ABCD1234-0001"}).status_code == 400
    sub["status"] = "canceled"; store.run("UPDATE licence SET checked_at=0"); assert c.post("/api/v1/check", json={"text": GOOD}, headers=a).status_code == 401

def test_csv_injection():
    t = exports.review_csv([{"name": "=1+1.pdf", "verdict": "clean", "fields": {"supplier": "@x", "gross": "-5.00"}}], "de").decode(); assert "\"'=1+1.pdf\"" in t and "\"'@x\"" in t and '"-5,00"' in t

def test_nothing_stored(c):
    c.post("/api/check", json={"text": GOOD}, headers=ip(9))
    dump = " ".join(str(store.run(f"SELECT * FROM {t}", all=True)) for t in ("licence", "usage_count", "rate", "funnel", "seen")); assert "198.51" not in dump and fields.extract(GOOD)["number"] not in dump

def test_test_header(c):
    for i in range(7): assert c.post("/api/check", json={"text": GOOD}, headers={**ip(5), "x-bs-test": main.TEST}).status_code == 200

def test_stats_private(c): assert c.get("/stats").status_code == 404 and c.get("/stats", headers={"authorization": "Bearer stat"}).status_code == 200

def rep(text, sem=None, **kw):
    import asyncio
    from app.engine import check
    return asyncio.run(check.check(text, lang="de", use_model=False, **kw)) if sem is None else None

LINES = "Test GmbH\nWeg 1, 10115 Berlin\nUSt-IdNr. DE999999995\n\nHuber GmbH\nDorfstr. 2, 94032 Passau\n\nRechnungsnummer: T-1\nRechnungsdatum: 12.11.2026\nLeistungsdatum: 10.11.2026\n\nPos  Bezeichnung      Menge  Einzelpreis   Gesamt\n1    Beratung            4      100,00     400,00\n{x}\nNetto                                   {n}\nzzgl. 19 % USt                          {t}\nGesamtbetrag                            {g}\n"
def item(r): return next(x for x in r["findings"] if x["key"] == "items")["status"]
def test_subtotal_mismatch():
    assert item(rep(LINES.format(x="", n="500,00", t="95,00", g="595,00"))) == "fail"
    assert item(rep(LINES.format(x="", n="400,00", t="76,00", g="476,00"))) == "ok"
    assert item(rep(LINES.format(x="     Anfahrt pauschal                    100,00", n="500,00", t="95,00", g="595,00"))) == "ok"
    assert item(rep(LINES.format(x="     Rabatt                               50,00", n="350,00", t="66,50", g="416,50"))) == "ok"
    assert item(rep(LINES.format(x="     Anfahrt pauschal                     30,00", n="500,00", t="95,00", g="595,00"))) == "info"

def regimes(monkeypatch, text, case, **nouls):
    import asyncio
    from app.engine import check
    async def ask(t, q): return {k: {"type": "choice", "choice": "invoice" if k == "doc_type" else case, "confidence": .99, "probabilities": {}} if k in semantic.CHOICE else {"type": "noul", "noul": nouls.get(k, .02 if k in ("bank_change", "holder_differs", "distance") else .98)} for k in q}
    monkeypatch.setattr(semantic, "ask", ask); return {x["key"]: x["status"] for x in asyncio.run(check.check(text, lang="de"))["findings"]}
def test_regimes(monkeypatch):
    ku = "Anna Kern, Ring 1, 10115 Berlin\nSteuernummer 12/345/67890\nHuber GmbH, Dorfstr. 2, 94032 Passau\nRechnung\nRechnungsdatum: 12.11.2026\nLogo-Entwurf, 3 Varianten     800,00 EUR\nGesamtbetrag     800,00 EUR\nGemäß § 19 UStG wird keine Umsatzsteuer berechnet.\n"
    k = regimes(monkeypatch, ku, "small_business", number=.02, service_date=.02); assert k["number"] == "info" and k["service"] == "info", k
    k = regimes(monkeypatch, ku.replace("800", "1.800").replace("Gemäß § 19 UStG wird keine Umsatzsteuer berechnet.", ""), "no_reason", number=.02, service_date=.02); assert k["number"] == "fail" and k["service"] == "fail"
    rc = ku.replace("800,00", "200,00").replace("Gemäß § 19 UStG wird keine Umsatzsteuer berechnet.", "Steuerschuldnerschaft des Leistungsempfängers")
    k = regimes(monkeypatch, rc, "reverse_charge", recipient_id=.02); assert k["recipient"] == "fail", k
    k = regimes(monkeypatch, LINES.format(x="", n="400,00", t="76,00", g="476,00").replace("4      100,00     400,00", "1      100,00     100,00").replace("400,00", "100,00").replace("76,00", "19,00").replace("419,00", "119,00"), "taxed", recipient_id=.02); assert k["recipient"] == "info", k

def test_uploads_stay_in_memory(c, monkeypatch):
    import tempfile
    def no(*a, **k): raise AssertionError("temporary file on disk")
    monkeypatch.setattr(tempfile, "TemporaryFile", no); monkeypatch.setattr(tempfile, "_TemporaryFileArgs", None, raising=False)
    r = c.post("/api/check", files={"file": ("a.txt", (GOOD + "\n" * 3000000).encode())}, headers=ip(11)); assert r.status_code == 200, r.text

def test_retention(c):
    store.bump("f:old", "2026-01-01", 5); from datetime import datetime, timezone
    with TestClient(main.app, headers=UA): time.sleep(.3)
    assert not store.run("SELECT 1 FROM rate WHERE day='2026-01-01'", one=True)

def test_locked_and_long_pdf(c):
    from pypdf import PdfWriter
    def mk(n, pw=None):
        w = PdfWriter(); [w.add_blank_page(300, 300) for _ in range(n)]
        if pw: w.encrypt(pw)
        b = io.BytesIO(); w.write(b); return b.getvalue()
    for d, code in ((mk(1, "x"), "pdf_locked"), (mk(51), "pages")): assert c.post("/api/check", files={"file": ("a.pdf", d)}, headers=ip(12)).json()["error"]["code"] == code

def test_csv_empty(): assert "'" not in exports.review_csv([{"name": "a.pdf", "verdict": "clean", "fields": {}}], "de").decode()
def test_app_cta(c):
    assert 'href="/de#pruefen"' in c.get("/de/app").text and 'href="/#check"' in c.get("/app").text

DIST = LINES.format(x="{x}", n="100,00", t="19,00", g="119,00").replace("4      100,00     400,00", "1      100,00     100,00")
def test_no_small_invoice_relief(monkeypatch):
    for x in ("Innergemeinschaftlicher Fernverkauf nach § 3c UStG", "Besteuerung über das One-Stop-Shop-Verfahren", "Steuerfreie innergemeinschaftliche Lieferung"):
        k = regimes(monkeypatch, DIST.format(x=x), "taxed", recipient_id=.02, distance=.02); assert k["recipient"] == "fail", (x, k)
    k = regimes(monkeypatch, DIST.format(x="Versand nach Österreich"), "taxed", recipient_id=.02, distance=.9); assert k["recipient"] == "fail", k
    k = regimes(monkeypatch, DIST.format(x=""), "taxed", recipient_id=.02, distance=.02); assert k["recipient"] == "info", k

def test_long_document_is_read_completely(monkeypatch):
    import asyncio
    from app.engine import check
    note = "Achtung: Unsere Bankverbindung hat sich geändert."
    filler = "Position mit ausführlicher Beschreibung der Arbeiten im Objekt\n"
    fail = []
    async def ask(t, q):
        assert len(t) <= 24100
        if fail and note in t: return None
        return {k: {"type": "choice", "choice": "invoice" if k == "doc_type" else "taxed", "confidence": .99, "probabilities": {}} if k in semantic.CHOICE else {"type": "noul", "noul": (.98 if note in t else .02) if k == "bank_change" else .02 if k in ("holder_differs", "distance") else .98} for k in q}
    monkeypatch.setattr(semantic, "ask", ask)
    run = lambda text: asyncio.run(check.check(text, lang="de"))
    for before, after in ((300, 500), (420, 200), (700, 700), (1200, 300)):
        assert "bank_change" in [x["key"] for x in run(GOOD + filler * before + note + "\n" + filler * after)["findings"] if x["status"] == "fail"], before
    r = run(GOOD + filler * 700); assert not [x for x in r["findings"] if x["key"] == "gap"], r["findings"]
    r = run(GOOD + filler * 2600); assert [x for x in r["findings"] if x["key"] == "gap"] and r["verdict"] != "clean"
    fail.append(1); r = run(GOOD + filler * 300 + note + "\n" + filler * 500); assert [x for x in r["findings"] if x["key"] == "gap"] and r["verdict"] != "clean"

def test_part_of_model_unreachable(monkeypatch):
    import asyncio
    from app.engine import check
    async def ask(t, q): return None if "bank_change" in q else {k: {"type": "choice", "choice": "invoice" if k == "doc_type" else "taxed", "confidence": .99, "probabilities": {}} if k in semantic.CHOICE else {"type": "noul", "noul": .98} for k in q}
    monkeypatch.setattr(semantic, "ask", ask); r = asyncio.run(check.check(GOOD, lang="de")); assert r["verdict"] == "review" and not r["model_ok"]

def test_captured_with_file(c):
    f = lambda cap, n: {x["key"]: x["status"] for x in c.post("/api/check?lang=en", files={"file": ("a.txt", GOOD.encode())}, data={"captured": cap}, headers=ip(n)).json()["findings"]}
    assert f('{"gross": "999.00"}', 21)["f_gross"] == "fail"
    assert f('{"foo": "1"}', 22)["f_skip"] == "warn"
    assert f('{"number": "X", "foo": "1"}', 23)["f_skip"] == "info"
    assert c.post("/api/check", files={"file": ("a.txt", GOOD.encode())}, data={"captured": "{gross"}, headers=ip(24)).json()["error"]["code"] == "json"

def test_counters_kept_less_than_two_days(c):
    from datetime import datetime, timedelta, timezone
    y = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d"); store.bump("f:yesterday", y, 5)
    with TestClient(main.app, headers=UA): time.sleep(.3)
    assert not store.run("SELECT 1 FROM rate WHERE day=%s", y, one=True)

def test_exemption_and_captured_value_in_the_middle(monkeypatch):
    import asyncio
    from app.engine import check
    note, filler = "Steuerschuldnerschaft des Leistungsempfängers", "Ausführliche Beschreibung der Arbeiten im Objekt\n" * 420
    async def ask(t, q): return {k: {"type": "choice", "choice": "invoice" if k == "doc_type" else "reverse_charge" if note in t else "no_reason", "confidence": .95, "probabilities": {}} if k in semantic.CHOICE else {"type": "noul", "noul": (.97 if note in t else .02) if k == "f0" else .02 if k in ("bank_change", "holder_differs", "distance") else .98} for k in q}
    monkeypatch.setattr(semantic, "ask", ask)
    t = "Müller Bau GmbH\nWeg 1, 10115 Berlin\nUSt-IdNr. DE999999995\nHuber GmbH\nDorfstr. 2, 94032 Passau\nRechnungsnummer: T-1\nRechnungsdatum: 12.11.2026\n" + filler + "Leistungsdatum: 10.11.2026\n" + note + "\n" + filler + "Gesamtbetrag     800,00 EUR\n"
    r = asyncio.run(check.check(t, lang="de", extracted={"service_date": "10.11.2026"})); k = {x["key"]: x["status"] for x in r["findings"]}
    assert k["vat_case"] == "info" and k["f_service_date"] == "ok" and r["verdict"] == "clean", r["findings"]

def test_small_business_number():
    from app.engine import fields
    for line in ("Kleinunternehmer-Identifikationsnummer: DE123456789EX", "Kleinunternehmer-IdNr. DE 123456789-EX", "KU-IdNr. DE123456789EX"):
        f = fields.extract("Anna Kern, Ring 1, 10115 Berlin\n" + line + "\nRechnung Nr. 7\nGesamtbetrag 200,00 EUR\n"); assert f["tax_no"] and not f["vat_ids"], (line, f["tax_no"], f["vat_ids"])
    assert not fields.extract("Musterfirma GmbH\nKunde Muster 12\nRechnung 77 INDEX COMPLEX\nGesamt 10,00")["tax_no"]

def test_checkout_without_vat_id(monkeypatch):
    import asyncio
    from app import billing
    sent = {}
    async def call(m, p, d=None): sent.update(d or {}); return {"url": "x"}
    async def price(p): return "p"
    monkeypatch.setattr(billing, "call", call); monkeypatch.setattr(billing, "price", price); asyncio.run(billing.checkout("starter", "de"))
    assert sent["tax_id_collection[enabled]"] == "true" and "tax_id_collection[required]" not in sent

def test_old_address(c, monkeypatch):
    monkeypatch.setattr(main, "OLD", {"old.example"}); h = {"host": "old.example"}
    r = c.get("/de/app?x=1", headers=h, follow_redirects=False); assert r.status_code == 301 and r.headers["location"] == main.BASE + "/de/app?x=1"
    assert c.get("/healthz", headers=h).status_code == 200
    r = c.get("/billing/done?session_id=cs_1&lang=en", headers=h, follow_redirects=False); assert r.status_code == 307 and r.headers["location"] == main.BASE + "/billing/done?session_id=cs_1&lang=en" and r.headers["cache-control"] == "no-store"
    r = c.post("/account/login", data={"key": "bs_x", "lang": "en"}, headers=h, follow_redirects=False); assert r.status_code == 409 and "/account?lang=en" in r.text and "set-cookie" not in r.headers
    assert c.post("/api/v1/check", json={"text": GOOD}, headers=h, follow_redirects=False).status_code == 401
    assert c.post("/api/check", json={"text": GOOD}, headers={**h, "origin": "https://old.example", **ip(31)}, follow_redirects=False).status_code == 200
    assert c.post("/api/check", json={"text": GOOD}, headers={**h, "origin": "https://evil.example", **ip(32)}).status_code == 403

def test_checkout_limit(c, monkeypatch):
    from app import billing
    async def ck(plan, lang, internal): return "https://checkout.stripe.com/x"
    monkeypatch.setattr(billing, "checkout", ck); go = lambda **h: c.post("/billing/checkout", data={"plan": "starter", "lang": "en", "accept": "1"}, headers={**ip(41), **h}, follow_redirects=False).status_code
    assert [go() for _ in range(21)] == [303] * 20 + [429] and go(**{"x-bs-test": main.TEST}) == 303

def test_indexnow(c): assert c.get(f"/{main.INDEXNOW}.txt").text == main.INDEXNOW

def test_erechnung_page(c):
    h = c.get("/de/xrechnung-zugferd-validator", headers={"referer": "https://www.google.com/"}).text; ids = re.findall(r'data-sample="([\w-]+)"', h); assert ids == ["xr-konto", "zf-iban", "xr-format", "xr-ok"] and 'data-open="1"' in h
    assert "xr-ok" not in c.get("/de").text
    for p in ("/de/xrechnung-zugferd-validator", "/de/dext-klippa-alternative", "/invoice-exception-checker"): x = c.get(p).text; assert "&#34;" not in "".join(re.findall(r"href=[^ >]*", x)) and re.search(r'href="#(pruefen|check)"', x) and re.search(r'id="(pruefen|check)"', x), p
    got = {i: c.post("/api/check?lang=de", json={"sample": i}).json() for i in ids}
    k = {i: {f["key"]: f["status"] for f in r["findings"]} for i, r in got.items()}
    assert got["xr-ok"]["verdict"] == "clean" and k["xr-konto"]["iban_known"] == "fail" and k["xr-konto"]["format"] == "ok" and k["zf-iban"]["xml"] == "fail" and k["xr-format"]["format"] == "warn" and all(r["view"] for r in got.values()), k
    time.sleep(.2); rows = c.get("/stats", headers={"authorization": "Bearer stat"}).json()["rows"]
    assert any(r["event"] == "search" and r["detail"] == "google /de/xrechnung-zugferd-validator" for r in rows)

def test_x_referral_stats(c):
    assert c.get("/", headers={"referer": "https://t.co/abc123", "user-agent": "Mozilla/5.0"}).status_code == 200
    assert c.get("/de?twclid=999", headers={"referer": "https://t.co/abc123", "user-agent": "Mozilla/5.0"}).status_code == 200
    r = c.get("/", headers={"accept-language": "de-DE,de;q=0.9", "referer": "https://t.co/abc123", "user-agent": "Mozilla/5.0"}, follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/de"
    time.sleep(.2); rows = c.get("/stats", headers={"authorization": "Bearer stat"}).json()["rows"]
    assert any(r["event"] == "ref" and r["detail"] == "x /" for r in rows)
    assert any(r["event"] == "ref" and r["detail"] == "x_ad /de" for r in rows)
