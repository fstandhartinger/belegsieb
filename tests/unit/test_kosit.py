"""Format check: reports recorded from the real validator 1.6.3 (28 Dec 2026), and the comparison of XML and PDF."""
import asyncio, sys
from pathlib import Path
import httpx, pytest
ROOT = Path(__file__).parents[2]; sys.path[:0] = [str(ROOT), str(Path(__file__).parent)]
import test_einvoice as E
from app.engine import check, docs, kosit

rep = lambda n: (ROOT / f"tests/data/kosit-{n}.xml").read_bytes()

def ask(monkeypatch, report, profile, raw=b"<x/>"):
    sent = []
    def handler(r): sent.append(r.content); return httpx.Response(406, content=report) if report else httpx.Response(503, text="no")
    monkeypatch.setattr(kosit, "_client", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    return asyncio.run(kosit.validate(raw, profile)), sent

def test_reports(monkeypatch):
    f, _ = ask(monkeypatch, rep("rules"), kosit.XR); codes = {i["code"]: i for i in f["items"]}
    assert (f["state"], f["schema"], f["scope"], f["errors"], f["warnings"], f["name"]) == ("fail", True, "full", 7, 1, "XRechnung 3.0") and codes["BR-DE-15"]["de"].startswith("Die Käuferreferenz") and "Q{" not in codes["BR-CO-04"]["where"]
    f, _ = ask(monkeypatch, rep("schema"), kosit.EN); assert f["state"] == "fail" and f["schema"] is False and f["items"][0]["code"] == "XML-Schema"
    assert ask(monkeypatch, rep("noscenario"), kosit.EN)[0]["state"] == "none"
    assert ask(monkeypatch, None, kosit.EN)[0]["state"] == "down"

def test_scope(monkeypatch):
    b = kosit.EN + "#compliant#urn:factur-x.eu:1p0:basic"
    f, sent = ask(monkeypatch, rep("rules"), b, f"<ID>{b}</ID>".encode()); assert f["scope"] == "core" and sent == [f"<ID>{kosit.EN}</ID>".encode()] and f["name"].endswith("BASIC")
    for p, st in ((kosit.EN + "#conformant#urn:factur-x.eu:1p0:extended", "none"), ("urn:factur-x.eu:1p0:minimum", "notinvoice"), ("urn:factur-x.eu:1p0:basicwl", "notinvoice"), (None, "none")):
        f, sent = ask(monkeypatch, rep("rules"), p); assert f["state"] == st and not sent

def rows(form, xml=None, name="a.xml"):
    async def go():
        d = await docs.load(name, xml or E.cii().encode()); return await check.check(d["text"], d["xml"], d["kind"], d["ocr"], "de", use_model=False, form=form)
    r = asyncio.run(go()); return r, {x["key"]: x for x in r["findings"]}

def test_finding_and_view():
    base = {"name": "XRechnung 3.0", "scope": "full", "schema": True, "errors": 2, "warnings": 0, "items": [{"code": "BR-DE-15", "level": "error"}]}
    assert rows({**base, "state": "fail"})[1]["format"]["status"] == "warn" and rows({**base, "state": "fail", "schema": False})[1]["format"]["status"] == "fail" and rows({**base, "state": "pass"})[1]["format"]["status"] == "ok"
    v = rows({**base, "state": "pass"})[0]["view"]; assert v["seller"]["name"] == "Müller Bürotechnik GmbH" and v["lines"][0]["total"] == "1240.00" and v["gross"] == "1475.60" and v["notes"] == []
    for s in ("old", "nothing", "broken"): r, k = rows({"state": s}, E.pdf(None), "a.pdf"); assert k["format"]["status"] == {"old": "warn", "nothing": "info", "broken": "fail"}[s] and r["format"] is None and r["view"] is None

def test_other_number_in_pdf_is_no_contradiction(monkeypatch):
    monkeypatch.setattr(E, "TEXT", ["Rechnungsnummer: 549910" if t.startswith("Rechnungsnummer") else t for t in E.TEXT] + ["Beleg RE-77"]); assert rows(None, E.pdf(E.cii()), "a.pdf")[1]["xml"]["status"] == "ok"
    monkeypatch.setattr(E, "TEXT", [t for t in E.TEXT if t != "Beleg RE-77"] + ["Beleg RE-771"]); assert rows(None, E.pdf(E.cii()), "a.pdf")[1]["xml"]["status"] == "fail"

def test_exempt_and_damaged():
    x = E.cii(tax="0.00", gross="1240.00").replace("<ram:CategoryCode>S</ram:CategoryCode><ram:RateApplicablePercent>19<", "<ram:ExemptionReason>Steuerfrei nach § 4 UStG</ram:ExemptionReason><ram:CategoryCode>E</ram:CategoryCode><ram:RateApplicablePercent>0<")
    k = rows(None, x.encode())[1]; assert k["vat"]["status"] == "ok" and "§ 4 UStG" in k["vat"]["message"] and "rate" not in k
    with pytest.raises(docs.DocError) as e: rows(None, E.cii().encode()[:-40])
    assert e.value.code == "xml_broken"
    assert asyncio.run(docs.load("a.pdf", E.pdf(E.cii()[:-40])))["broken"]
