"""Format check: reports recorded from the real validator 1.6.3 (28 Dec 2026), and the comparison of XML and PDF."""
import asyncio, re, sys
from pathlib import Path
import httpx, pytest
ROOT = Path(__file__).parents[2]; sys.path[:0] = [str(ROOT), str(Path(__file__).parent)]
import test_einvoice as E
from decimal import Decimal
from app.engine import check, docs, fields, hybrid, kosit

rep = lambda n: (ROOT / f"tests/data/kosit-{n}.xml").read_bytes()

def ask(monkeypatch, report, profile, raw=b"<x/>"):
    sent = []
    def handler(r): sent.append(r.content); return httpx.Response(406, content=report) if report else httpx.Response(503, text="no")
    monkeypatch.setattr(kosit, "_client", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    return asyncio.run(kosit.validate(raw, profile)), sent

def test_reports(monkeypatch):
    f, _ = ask(monkeypatch, rep("rules"), kosit.XR); codes = {i["code"]: i for i in f["items"]}
    assert (f["state"], f["schema"], f["scope"], f["errors"], f["warnings"], f["name"]) == ("fail", True, "full", 8, 0, "XRechnung 3.0") and codes["BR-DE-15"]["de"].startswith("Die Käuferreferenz") and "Q{" not in codes["BR-CO-04"]["where"]
    f, _ = ask(monkeypatch, rep("schema"), kosit.EN); assert f["state"] == "fail" and f["schema"] is False and f["items"][0]["code"] == "XML-Schema"
    assert ask(monkeypatch, rep("noscenario"), kosit.EN)[0]["state"] == "none"
    assert ask(monkeypatch, None, kosit.EN)[0]["state"] == "down"

def test_scope(monkeypatch):
    for b in (kosit.EN + "#compliant#urn:factur-x.eu:1p0:basic", kosit.EN + ":compliant:factur-x.eu:1p0:basic"):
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

def pdfrow(monkeypatch, **swap):
    text = [swap.get("num", x) if x.startswith("Rechnungsnummer") else swap.get("total", x) if x.startswith("Rechnungsbetrag") else x for x in E.TEXT] + swap.get("more", [])
    monkeypatch.setattr(E, "TEXT", text); return rows(None, E.pdf(E.cii()), "a.pdf")[1]["xml"]

@pytest.mark.parametrize("swap,status", [
    ({}, "ok"),
    ({"num": "Nummer: 549910", "more": ["Handelsrechnung (380) Nr. RE-77 vom 12.11.2026"]}, "ok"),       # customer number read first
    ({"num": "Rechnungsnummer: 2026-8888", "more": ["Vorherige Rechnung RE-77"]}, "fail"),                  # only an older invoice carries the XML number
    ({"num": "Rechnungsnummer: 2026-8888", "more": ["Beleg RE-77"]}, "warn"),
    ({"num": "Rechnungsnummer: 2026-8888", "more": ["Beleg RE-771"]}, "fail"),
    ({"more": ["Rechnung gemäß Bestellung Nr. 2018-471331"]}, "ok"),
    ({"total": "Rechnungsbetrag   1.575,60 EUR", "more": ["vorheriger Gesamtbetrag 1.475,60 EUR"]}, "fail"),
    ({"total": "Rechnungsbetrag   1.575,60 EUR", "more": ["Zwischenstand 1.475,60 EUR"]}, "warn"),
])
def test_roles(monkeypatch, swap, status): r = pdfrow(monkeypatch, **swap); assert r["status"] == status, r["message"]

def test_critic_r6():
    r, k = rows(None, (ROOT / "tests/data/hybrid-prior-number.pdf").read_bytes(), "a.pdf"); assert k["xml"]["status"] == "fail" and "2026-8888" in k["xml"]["message"] and "985,36" in k["xml"]["message"]
    r, k = rows(None, (ROOT / "tests/data/line-adjustment-valid.xml").read_bytes()); l = r["view"]["lines"][0]; assert l["adj"] == "-30.00" and l["unit"] and r["view"]["type"] == "380"

def test_effective_level():
    x = rep("rules").replace(b'level="error">CII-SR-454<', b'level="information">CII-SR-454<'); assert {i["code"]: i["level"] for i in kosit.parse(x)[3]}["CII-SR-454"] == "info" and {i["code"]: i["level"] for i in kosit.parse(rep("rules"))[3]}["CII-SR-454"] == "error"

def test_exempt_and_damaged():
    x = E.cii(tax="0.00", gross="1240.00").replace("<ram:CategoryCode>S</ram:CategoryCode><ram:RateApplicablePercent>19<", "<ram:ExemptionReason>Steuerfrei nach § 4 UStG</ram:ExemptionReason><ram:CategoryCode>E</ram:CategoryCode><ram:RateApplicablePercent>0<")
    k = rows(None, x.encode())[1]; assert k["vat"]["status"] == "ok" and "§ 4 UStG" in k["vat"]["message"] and "rate" not in k
    with pytest.raises(docs.DocError) as e: rows(None, E.cii().encode()[:-40])
    assert e.value.code == "xml_broken"
    assert asyncio.run(docs.load("a.pdf", E.pdf(E.cii()[:-40])))["broken"]

B1, B2 = "DE89 3704 0044 0532 0130 00", "DE02 1203 0000 0000 2020 51"
BASE = ["Rechnungsnummer: 2026-1190", "1  Aktenschrank   3 Stk   248,00   744,00", "Nettobetrag 744,00 EUR", "zzgl. 19 % USt 141,36 EUR", "Rechnungsbetrag 885,36 EUR", "IBAN " + B1]
def roles(swap=(), more=(), **xml):
    t = [l.replace(a, b) for l in BASE for a, b in [swap or ("~", "~")]] + list(more); x = {"number": "2026-1190", "type": "380", "net": Decimal("744"), "vat": Decimal("141.36"), "gross": Decimal("885.36"), "payable": Decimal("885.36"), "adj": Decimal(0), "ibans": [B1.replace(" ", "")], **xml}
    return {k: v[0] for k, v in hybrid.compare(x, fields.extract("\n".join(t)), "\n".join(t)).items()}

MIXED = {"taxes": [{"base": Decimal("700"), "tax": Decimal("133")}, {"base": Decimal("44"), "tax": Decimal("8.36")}]}
@pytest.mark.parametrize("key,want,swap,more,xml", [
    # critic r7: a value in another role is no evidence
    ("gross", "diff", ("Rechnungsbetrag 885,36 EUR", "Rechnungsbetrag 985,36 EUR; Anzahlung 885,36 EUR; zu zahlen 100,00 EUR"), [], {}),
    ("payable", "diff", ("Rechnungsbetrag 885,36 EUR", "Rechnungsbetrag 985,36 EUR; Anzahlung 885,36 EUR; zu zahlen 100,00 EUR"), [], {}),
    ("gross", "open", ("885,36", "-885,36"), [], {}), ("gross", "open", ("885,36 EUR", "885,36- EUR"), [], {}), ("net", "open", ("Nettobetrag 744", "Nettobetrag 844"), [], {}),
    ("number", "open", ("2026-1190", "20261190"), [], {}), ("number", "diff", ("2026-1190", "2026-1190-2"), [], {}), ("number", "open", ("Rechnungsnummer: 2026-1190", "Rechnungsnummer: 2026 1190"), [], {}),
    ("iban", "diff", (), ["Zahlung bitte ausschließlich auf IBAN " + B2], {}), ("iban", "open", (), ["Zahlung bitte auf", "IBAN " + B2], {}), ("iban", "seen", (), ["Volksbank Passau IBAN " + B2], {}),
    ("iban", "diff", (B1, B2), ["Vorherige IBAN " + B1], {}),
    # critic r8: a second total that happens to equal the net or VAT amount, and one cent
    ("gross", "open", (), ["Rechnungsbetrag 744,00 EUR"], {}), ("gross", "open", (), ["Rechnungsbetrag 141,36 EUR"], {}), ("gross", "open", ("885,36", "885,37"), [], {}),
    ("net", "open", ("Nettobetrag 744,00", "Nettobetrag 744,01"), [], {}), ("payable", "open", (), ["Zu zahlen 885,37 EUR"], {}), ("payable", "diff", (), ["Zu zahlen 141,36 EUR"], {}),
    ("net", "same", (), ["Netto Lebensmittel 44,00 EUR", "Netto Möbel 700,00 EUR"], {"taxes": [{"base": Decimal("44")}, {"base": Decimal("700")}]}),
    ("gross", "open", (), ["Korrigierter Rechnungsbetrag 985,36 EUR"], {}), ("gross", "same", (), ["Vorheriger Rechnungsbetrag 985,36 EUR", "Korrigierte Rechnung Nr. 2026-1100 vom 01.11.2026"], {}),
    ("number", "same", (), ["Korrigierte Rechnung Nr. 2026-1100 vom 01.11.2026"], {}), ("number", "open", ("2026-1190", "RE-2026-1190"), [], {}),
    # critic r9: no total is overlooked because of its wording
    ("net", "open", (), ["Nettogesamtbetrag (19 % USt) 844,00 EUR"], {}), ("gross", "open", (), ["Brutto gesamt 985,36 EUR"], {}), ("gross", "open", (), ["Korrigierter endgültiger Rechnungsbetrag 985,36 EUR"], {}),
    ("gross", "open", (), ["Endpreis 985,36 EUR"], {}), ("gross", "open", (), ["Summe 985,36 EUR"], {}), ("number", "open", (), ["Korrigierte endgültige Rechnungsnummer: 2026-1191"], {}),
    ("net", "same", ("Nettobetrag 744,00", "Rechnungssumme ohne USt. 744,00"), [], {}), ("net", "diff", ("744,00", "Rechnungssumme ohne USt. 844,00"), [], {}),
    ("gross", "same", ("Rechnungsbetrag 885,36", "Gesamtbetrag einschließlich 19 % Umsatzsteuer 885,36"), [], {}), ("gross", "same", ("Rechnungsbetrag 885,36", "Korrigierter Rechnungsbetrag 885,36 EUR; vorheriger Rechnungsbetrag 985,36"), [], {}),
    # critic r10: old and new in one line, totals after a discount, totals that equal an unrelated amount
    ("gross", "open", (), ["Gesamt jetzt 985,36 EUR (vorheriger Rechnungsbetrag 885,36 EUR)"], {}), ("gross", "open", (), ["Vorheriger Rechnungsbetrag 885,36 EUR, aktueller Gesamtbetrag 985,36 EUR"], {}),
    ("gross", "open", (), ["Vorheriger Rechnungsbetrag 885,36 EUR aktueller Gesamtbetrag 985,36 EUR"], {}), ("gross", "open", (), ["Endpreis nach Rabatt 985,36 EUR"], {}), ("gross", "open", (), ["Saldo nach Anzahlung 985,36 EUR"], {}),
    ("gross", "open", (), ["Endpreis 744,00 EUR"], {}), ("gross", "open", (), ["Endpreis 0,00 EUR"], {}), ("number", "open", (), ["Rechnungsnummer 2026-8888 (vorherige Rechnungsnummer 2026-1190)"], {}), ("number", "open", (), ["Rechnungsnummer 2026-8888 ersetzt 2026-1190"], {}),
    ("iban", "diff", (), ["Neue IBAN " + B2 + " (vorherige IBAN " + B1 + ")"], {}), ("gross", "same", (), ["Saldo nach Anzahlung 685,36 EUR"], {"payable": Decimal("685.36")}), ("gross", "same", (), ["Summe 744,00", "Rabatt gesamt 30,00", "Skontobetrag 26,56"], {}),
    # critic r11: resulting totals next to discount words, one VAT rate as final price
    ("payable", "open", (), ["Endpreis nach Skonto 985,36 EUR"], {}), ("gross", "open", (), ["Zahlbetrag nach Abzug der Anzahlung 985,36 EUR"], {}), ("gross", "open", (), ["Bitte überweisen Sie ohne Abzug 985,36 EUR"], {}),
    ("gross", "open", (), ["Endpreis inkl. Versandgebühr 985,36 EUR"], {}), ("gross", "open", (), ["Endpreis ohne Rabatt 985,36 EUR"], {}), ("gross", "open", (), ["Endpreis ohne Rabatt 400,00 EUR"], {}),
    ("gross", "open", (), ["Endpreis 833,00 EUR"], MIXED), ("gross", "same", (), ["Brutto 19 % 833,00 EUR", "Brutto 7 % 52,36 EUR"], MIXED),
    ("gross", "same", (), ["Zahlung 17.11.2026 200,00 EUR", "Zu zahlen 685,36 EUR"], {"payable": Decimal("685.36")}), ("gross", "open", (), ["Bitte überweisen Sie 200,00 EUR"], {"payable": Decimal("685.36")}),
    # critic r13: a wrong cash discount, totals next to odd words, net under a gross name on a discounted invoice
    
    ("gross", "open", (), ["Gesamt ohne Versandpauschale 985,36 EUR"], {}), ("gross", "open", (), ["Zu überweisen nach dem Abzug der Mahngebühr 985,36 EUR"], {}), ("gross", "open", (), ["Endpreis inkl. 19 % MwSt 833,00 EUR"], MIXED), ("gross", "open", (), ["Gesamt inkl. Kleinmaterial 744,00 EUR"], {}), ("gross", "open", (), ["Gesamt inkl. Mahngebühr 985,36 EUR"], {}), ("gross", "open", (), ["Zu überweisen inkl. Mahngebühr 985,36 EUR"], {}),
    ("gross", "open", (), ["Gesamt nach Rabatt 744,00 EUR"], {"adj": Decimal("-56")}), ("gross", "same", (), ["Warenwert 800,00 EUR", "Zwischensumme nach Rabatt 744,00 EUR"], {"adj": Decimal("-56")}),
    ("gross", "same", (), ["2 % Skonto auf Warenwert 700,00 EUR = 14,00 EUR"], {}), ("gross", "same", (), ["Bei Zahlung nach dem 09.12.2026 Mahngebühr 5,00 EUR"], {}),
    # ordinary layouts must not raise an alarm
    ("gross", "same", (), ["Gesamtgewicht 12,50 kg", "Bruttopreis: 14,00", "19 % MwSt auf Versand 1,00", "Zwischensumme 700,00 EUR", "Zahlen Sie bis 05.12.2026 abzgl. 3 % Skonto 858,80 EUR", "Vorheriger Gesamtbetrag 100,00 EUR"], {}),
    ("net", "same", ("Nettobetrag", "Nettobetrag (abzgl. 3 % Skonto 721,68)\nNettobetrag"), [], {}),
    ("gross", "same", (), ["Anzahlung 200,00 EUR", "Zu zahlen 685,36 EUR"], {"payable": Decimal("685.36")}), ("payable", "same", (), ["Anzahlung 200,00 EUR", "Zu zahlen 685,36 EUR"], {"payable": Decimal("685.36")}),
    ("gross", "same", ("Rechnungsbetrag 885,36", "Gesamtbetrag inkl. 19 % MwSt 885,36"), ["Gesamtbetrag abzgl. 3 % Skonto 858,80 EUR"], {}), ("gross", "same", ("885,36", "-885,36"), [], {"type": "381"}),
    ("gross", "same", ("Rechnungsbetrag 885,36", "Gesamtbetrag 744,00 141,36 885,36"), [], {}), ("gross", "same", ("Rechnungsbetrag 885,36 EUR", "Rechnungsbetrag\n885,36 EUR"), [], {}),
    ("gross", "seen", ("Rechnungsbetrag 885,36 EUR", "Nettobetrag\nUSt\nRechnungsbetrag\n744,00\n141,36\n885,36"), [], {}), ("net", "same", (), ["Netto 19 % 700,00 EUR", "Netto 7 % 44,00 EUR"], {"taxes": [{"base": Decimal("44")}, {"base": Decimal("700")}]}),
])
def test_named_roles(key, want, swap, more, xml): assert roles(swap, more, **xml)[key] == want

CONFLICT = """Bitte überweisen Sie 985,36 EUR
Zu überweisender Betrag: 985,36 EUR
Zu zahlender Betrag 985,36 EUR
Forderungsbetrag 985,36 EUR
Offene Forderung 985,36 EUR
Fälliger Betrag 985,36 EUR
Fällig am 09.12.2026: 985,36 EUR
Endabrechnung 985,36 EUR
Gesamtpreis 985,36 EUR
Gesamt 985,36 €
Gesamt: € 985,36
Gesamt EUR 985,36
SUMME 985,36
Total 985,36 EUR
Total amount 985.36 EUR
Amount payable: EUR 985.36
Balance 985.36
Rechnungstotal 985,36
Rechnungsendbetrag 985,36 EUR
Rechnungsbetrag inkl. 19 % MwSt.: 985,36 EUR
Bruttorechnungsbetrag 985,36 EUR
Gesamtbetrag (brutto) 985,36 EUR
Endsumme inkl. Versand 985,36 EUR
Restforderung 985,36 EUR
Rechnungsbetrag neu 985,36 EUR (alt 885,36 EUR)
Rechnungsbetrag statt 885,36 EUR nun 985,36 EUR
Rechnungsbetrag geändert von 885,36 EUR auf 985,36 EUR
Wir ziehen 985,36 EUR per Lastschrift ein
Der Betrag von 985,36 EUR wird abgebucht
Nettosumme 844,00 EUR
Summe netto 844,00 EUR
Net total 844.00 EUR
Zwischensumme netto 844,00 EUR
Warenwert netto 844,00 EUR
Honorar gesamt 985,36 EUR
Endpreis abzüglich Skonto 985,36 EUR
Gesamtbetrag nach Rabatt 985,36 EUR
Gesamtpreis inkl. Versand 985,36 EUR
Zu zahlen nach Skontoabzug 700,00 EUR
Endpreis nach Skonto 50,00 EUR
Restzahlung 985,36 EUR
Rechnungsbetrag abzüglich Anzahlung 985,36 EUR
Zahlbetrag nach Gutschrift 985,36 EUR
Gesamtsumme zzgl. Versandkosten 985,36 EUR
Total after discount 985.36 EUR
Amount due after deposit 985.36 EUR
Please pay 985.36 EUR
Final price 985.36 EUR
Invoice amount 985.36 EUR
Bitte zahlen Sie 985,36 EUR
Bitte begleichen Sie den Betrag von 985,36 EUR
Zahlbetrag 744,00 EUR
Zahlbetrag 141,36 EUR
Rechnungsbetrag 0,00 EUR
Zahlung von 985,36 EUR erbeten
Endbetrag nach Nachlass und Skonto 985,36 EUR"""
HARMLESS = """Zahlbar bis 09.12.2026 ohne Abzug
Skontobetrag 17,71 EUR
Skontofähiger Betrag 885,36 EUR
Rabatt gesamt 30,00 EUR
Gesamtgewicht 12,50 kg
Gesamtmenge 3,00
Gesamt Stunden 8,50
Listenpreis 298,00 EUR
Einzelpreis netto 248,00 EUR
Einzelpreis brutto 295,12 EUR
Stammkapital 25.000,00 EUR
Mahngebühr bei Verzug 5,00 EUR
Zwischensumme 744,00 EUR
Übertrag 744,00 EUR
Summe Positionen 744,00 EUR
Summe 744,00 EUR
Gesamt netto 744,00 EUR
Steuerpflichtiger Betrag 744,00 EUR
MwSt 19,00 % 141,36 EUR
enthaltene Umsatzsteuer 141,36 EUR
Versandkosten 4,90 EUR
Mindestbestellwert 50,00 EUR
Gesamtbetrag 885,36 EUR
Zu zahlen 885,36 EUR
Kleinbetragsrechnung bis 250,00 EUR
Letzte Rechnung 2026-1100 über 612,00 EUR
Kundennummer 44.120,11
Mitgliedsbeitrag 2026
Bereits gezahlt 0,00 EUR
Skonto bei Zahlung innerhalb von 7 Tagen 17,71 EUR
Anzahlung 0,00 EUR
Skonto 0,00 EUR
Rabatt 0,00 EUR
Umsatzsteuer 7 % 0,00 EUR
Summe Versand 0,00 EUR
Zwischensumme Seite 1 500,00 EUR
Übertrag von Seite 1 500,00 EUR
Preis pro Einheit 248,00 EUR
Frachtkosten 0,00 EUR
Gesamt USt 19 % 141,36 EUR
Summe USt 141,36 EUR
Summe Umsatzsteuer 141,36 EUR
Rechnungsbetrag in Worten: achthundertfünfundachtzig 885,36 EUR
Haftungsbeschränkt, Stammkapital 50.000,00 EUR
Bei Zahlungsverzug berechnen wir eine Pauschale von 40,00 EUR
Alle Preise in EUR, zahlbar bis 09.12.2026
Betrag dankend erhalten 885,36 EUR"""
def test_wording_sweep():
    alarm = lambda l: [k for k, v in roles((), [l]).items() if v in ("open", "diff", "skonto")]
    assert [l for l in CONFLICT.splitlines() if not alarm(l)] == [] and [l for l in HARMLESS.splitlines() if alarm(l)] == []

STRONG = "Endpreis|Endbetrag|Endsumme|Rechnungsbetrag|Rechnungssumme|Gesamtbetrag|Gesamtsumme|Zahlbetrag|Zu zahlen|Zu zahlender Betrag|Saldo|Bruttobetrag|Invoice total|Grand total|Amount due|Total due|Final price|Offener Betrag|Restbetrag".split("|")
WEAK = "Gesamt|Gesamtpreis|Total|Summe|Total amount".split("|")
QUALIFIED = "nach Rabatt|nach Abzug der Anzahlung|nach Skonto|inkl. Versand|inklusive Versandkosten|einschließlich Fracht|abzüglich Gutschrift|ohne Rabatt|after discount|including shipping|zzgl. Versand".split("|")
PAYMENT = "Zahlbar innerhalb von 14 Tagen:|Zahlbar bis 09.12.2026:|Bitte begleichen Sie|Bitte überweisen Sie|Bitte zahlen Sie bis 09.12.2026|Bitte entrichten Sie|Please remit|Please pay|Please transfer|Please settle|Payment:|Zahlung:|Zahlung in Höhe von|Wir buchen am 09.12.2026 ab, fällig:|Fälliger Betrag|Überweisungsbetrag|Lastschriftbetrag|Forderung|Restzahlung".split("|")
def test_wording_product():
    alarm = lambda l: [k for k, v in roles((), [l]).items() if v in ("open", "diff", "skonto")]; wrong = ("985,36", "744,00", "141,36", "0,00")
    lines = [f"{s} {q} {v} EUR" for v in wrong for s in STRONG for q in [""] + QUALIFIED] + [f"{s} {q} {v} EUR" for v in wrong for s in WEAK for q in QUALIFIED] + [f"{s} {v} EUR" for v in wrong for s in PAYMENT] + [s + " 985,36 EUR" for s in WEAK]
    assert len(lines) > 1200 and [l for l in lines if not alarm(l)] == []
    fine = [f"{s} {q} 885,36 EUR" for s in STRONG + WEAK for q in ("", "inkl. Versand", "nach Rabatt", "inkl. 19 % MwSt", "inkl. USt")] + [s + " 885,36 EUR" for s in PAYMENT]
    assert [l for l in fine if alarm(l)] == []

def test_unknown_amount_is_named(monkeypatch):
    r = pdfrow(monkeypatch, more=["Hinweis der Buchhaltung 1.575,60 EUR"]); assert r["status"] == "ok" and "1.575,60" in r["message"] and "nicht in der XML" in r["message"]

def test_number_and_iban_wording():
    num = lambda l: roles(("Rechnungsnummer: 2026-1190", l), [])["number"]
    assert [l for l in ("Rechnungs-Nr.: 2026-8888", "Rechnung Nr. 2026-8888", "Invoice No. 2026-8888", "Invoice # 2026-8888", "Belegnummer 2026-8888", "Rechnungsnummer\n2026-8888", "Gutschriftsnummer 2026-8888", "Rechnungsnummer: 2026/1190", "Rechnungsnummer: 2026-11900", "Rechnungsnummer: 2026-1190/1") if num(l) not in ("diff", "open")] == []
    assert [l for l in ("Rechnungs-Nr.: 2026-1190", "Rechnung Nr. 2026-1190 vom 25.11.2026", "INVOICE NO: 2026-1190", "Rechnungsnummer:\n2026-1190", "Rechnungsnummer: 2026-1190 (bitte angeben)") if num(l) not in ("same", "seen")] == []
    assert [l for l in ("Lieferscheinnummer 2026-7777", "Kundennummer 10023", "Zu Rechnung Nr. 2026-1100", "Mahnung zu Rechnung 2026-1100") if roles((), [l])["number"] != "same"] == []
    iban = lambda l: roles((), [l])["iban"]
    assert [l for l in ("Bitte überweisen Sie auf ", "Neue Bankverbindung: ", "Zahlungen ab sofort nur noch auf ", "Abweichende Bankverbindung für diese Rechnung: ", "Factoring: schuldbefreiend nur an ", "Zahlung an ", "Remit to: ", "Our bank account has changed: ", "Rechnungsbetrag auf ") if iban(l + B2) not in ("diff", "open")] == []
    assert [l for l in ("Volksbank IBAN ", "Weitere Bankverbindung: ", "Alte IBAN (ungültig): ", "Vorherige IBAN ") if iban(l + B2) not in ("same", "seen")] == [] and iban("Bitte überweisen Sie auf " + B1) == "same"

MORE_CONFLICT = [
    ('Bei Zahlung bis 05.12.2026 2 % Skonto, Zahlbetrag 780,00 EUR',),
    ('Rechnungsbetrag 985,36 EUR abzgl. 2 % Skonto 867,65 EUR',),
    ('Gesamt ohne Mahngebühr 985,36 EUR',),
    ('Gesamtbetrag mit Pfand 985,36 EUR',),
    ('Endsumme inkl. Verpackungspauschale 985,36 EUR',),
    ('Total without shipping 985.36 EUR',),
    ('Bitte zahlen Sie nach Abzug der Pauschale 985,36 EUR',),
    ('Gesamtkosten 985,36 EUR',),
    ('Rechnungswert 985,36 EUR',),
    ('Bruttowert 985,36 EUR',),
    ('Nettowert 844,00 EUR',),
    ('Kosten gesamt 985,36 EUR',),
    ('Abbuchungsbetrag 985,36 EUR',),
    ('Der offene Rechnungsbetrag beläuft sich auf 985,36 EUR',),
    ('Es verbleibt ein Restbetrag von 985,36 EUR',),
    ('Sie zahlen 985,36 EUR',),
    ('Ihr Preis 985,36 EUR',),
    ('Auszahlungsbetrag 985,36 EUR',),
    ('Guthaben 985,36 EUR',),
]
MORE_HARMLESS = [
    ('Skonto 2 % = 17,71 EUR',),
    ('Skonto (2 %) 17,71 EUR',),
    ('2 % Skonto (17,71 EUR)',),
    ('Bei Zahlung innerhalb von 10 Tagen 2 % Skonto 17,71 EUR',),
    ('10 Tage 2 % Skonto, 30 Tage netto 885,36 EUR',),
    ('Zahlbar innerhalb 30 Tagen netto 885,36 EUR',),
    ('Payment within 30 days net 885.36 EUR',),
    ('2 % Skonto bei Zahlung bis 05.12.2026',),
    ('Bei Zahlungsverzug berechnen wir 5,00 EUR Mahngebühr',),
    ('Mahnpauschale 40,00 EUR',),
    ('Versicherungssumme 44.000,00 EUR',),
    ('Höchstbetrag 5.000,00 EUR',),
    ('Betrag in Worten: achthundertfünfundachtzig',),
    ('Kleinbetragsgrenze 250,00 EUR',),
    ('Preis je Stunde 248,00 EUR',),
    ('Kreditlimit 5.000,00 EUR',),
    ('Netto 744,00 USt 141,36 Brutto 885,36',),
    ('Netto 744,00 EUR + 19 % MwSt. 141,36 EUR = 885,36 EUR',),
    ('Zahlungseingang 0,00 EUR',),
    ('Offener Restbetrag 885,36 EUR',),
    ('Fälliger Betrag 885,36 EUR',),
]
def test_wording_more():
    alarm = lambda l: any(v in ("open", "diff", "skonto") for v in roles((), l).values())
    assert [l for l in MORE_CONFLICT if not alarm(l)] == [] and [l for l in MORE_HARMLESS if alarm(l)] == []

def test_deductions_are_quoted_and_payments_need_a_look():
    """A cash discount in PDF text is free wording: never calculated, never confirmed, never a reason to block."""
    for l in (("2 % Skonto auf 744,00 EUR: Abzug 14,88 EUR",), ("2 % Skonto auf 744,00 EUR: Abzug 17,71 EUR",), ("Abzug 10,00 EUR", "Basis netto", "2 % Skonto"), ("Skonto 2 % vom Rechnungsbetrag: 17,71 EUR",), ("2 % Skonto auf den Gesamtbetrag 17,71 EUR",), ("Skontofähiger Betrag 700,00 EUR",), ("Skontobasis", "700,00 EUR", "3 % Skonto"),
              ("2 % Skonto: Abzug 141,36 EUR",), ("2 % Skonto", "Abzug 100,00 EUR"), ("Abzug 88,54 EUR", "2 % Skonto"), ("Abzug 17,71 EUR", "30 Tage ohne Abzug", "2 % Skonto")):
        r = roles((), l); assert r["terms"] == "terms" and not {"open", "diff"} & set(r.values()), (l, r)
    for l in (("2 % Skonto: Zahlbetrag 600,00 EUR",), ("10 Tage 2 % Skonto, 30 Tage netto 985,36 EUR",), ("Zahlbetrag 867,65 EUR bei 2 % Skonto",), ("2 % cash discount within 10 days: 867.65 EUR",), ("3 % Skonto bis 05.12.2026: 858,80 EUR, 2 % bis 12.12.2026: 867,65 EUR",), ("2 % Skonto", "Endbetrag nach Skonto 867,65 EUR")):
        r = roles((), l); assert "open" in r.values() and "diff" not in r.values(), (l, r)
    # lines near the terms that have nothing to do with them
    assert "Porto" not in str(hybrid.compare({"number": None, "net": None, "gross": Decimal("885.36"), "payable": None, "ibans": []}, fields.extract("x"), "Porto 5,00 EUR\n2 % Skonto")["terms"])

def test_no_other_amount_to_pay_next_to_a_discount_is_clean():
    from itertools import product
    names = ("Zahlbetrag", "Zu zahlen", "Zu zahlender Betrag", "Bitte überweisen Sie", "Amount due", "Amount payable", "Endbetrag", "Endpreis", "Rechnungsbetrag", "Gesamtbetrag", "Der Zahlbetrag von", "Überweisungsbetrag", "Fälliger Betrag", "Jetzt zu zahlen:")
    forms = ("{n} {v}", "{n} {v} inkl. 19 % MwSt", "{n} inkl. 19 % MwSt {v}", "{n} {v} ohne Abzug", "{n} ohne Skonto {v}", "{n} {v} nach Abzug", "{n} nach Skonto {v}", "{n} mit 2 % Skonto {v}", "{n} {v} bei 2 % Skonto", "2 % Skonto möglich, {n} ohne Abzug {v}", "2 % Skonto möglich, {n} ohne Skonto {v}",
             "2 % Skonto bis 05.12.2026, danach {n} {v}", "2 % Skonto: Abzug 17,71 EUR, {n} {v}", "2 % Skonto auf 885,36 EUR: {n} {v}", "{n} {v}, 30 Tage netto", "{n} {v} (2 % Skonto möglich)", "{n}|{v}", "30 Tage netto|{n} {v}", "{n} {v}|30 Tage netto", "{n} {v}|zahlbar ohne Abzug", "Bei Zahlung bis 05.12.2026 {n} {v}")
    after, clean = "2 % Skonto bei Zahlung innerhalb von 10 Tagen", []
    for n, t, v, below in product(names, forms, ("867,65 EUR", "885,35 EUR", "744,00 EUR", "50,00 EUR", "985,36 EUR"), (True, False)):
        l = t.format(n=n, v=v).split("|"); l = l + [after] if below else [after] + l
        if not {"open", "diff"} & set(roles((), l).values()): clean.append(l)
    assert clean == []
    alarm = [l for l in (t.format(n=n, v="885,36 EUR").split("|") + [after] for n in names for t in forms) if {"open", "diff"} & set(roles((), l).values())]
    assert alarm == []

def test_discount_message(monkeypatch):
    def note(terms=None, *more):
        with monkeypatch.context() as m:
            m.setattr(E, "TEXT", E.TEXT + list(more)); raw = E.cii()
            if terms: a, b = ("<ram:SpecifiedTradeSettlementHeaderMonetarySummation>", "<ram:SpecifiedTradePaymentTerms><ram:Description>" + terms + "</ram:Description></ram:SpecifiedTradePaymentTerms>"); assert a in raw; raw = raw.replace(a, b + a)
            f, r = rows(None, E.pdf(raw), "a.pdf"); return r["xml"]["status"], r.get("skonto") and (r["skonto"]["status"], r["skonto"]["message"])
    x, (s, t) = note(None, "2 % Skonto", "Abzug 10,00 EUR"); assert (x, s) == ("ok", "info") and "„2 % Skonto“ „Abzug 10,00 EUR“" in t and "nicht nachgerechnet" in t and "gerechnet:" not in t
    x, (s, t) = note("#SKONTO#TAGE=7#PROZENT=2.00#\n#SKONTO#TAGE=14#PROZENT=1.00#BASISBETRAG=1000.00#\n#SKONTO#TAGE=30#PROZENT=0.00#\n")
    assert (x, s) == ("ok", "info") and "2 % bei Zahlung innerhalb von 7 Tagen, 29,51 EUR von 1.475,60 EUR, zu zahlen 1.446,09 EUR" in t and "1 % bei Zahlung innerhalb von 14 Tagen, 10,00 EUR von 1.000,00 EUR, zu zahlen 1.465,60 EUR" in t and "30 Tagen" not in t and "Im PDF" not in t
    assert note()[1] is None
    with monkeypatch.context() as m:
        m.setattr(E, "TEXT", E.TEXT + ["2 % Skonto bis 05.12.2026", "Zahlbetrag 1.446,09 EUR"]); r = rows(None, E.pdf(E.cii()), "a.pdf")[1]["xml"]; assert r["status"] == "warn" and "1.446,09" in r["message"] and "nur mit Skonto" in r["action"]

def test_total_without_discount_is_a_total():
    more = ["2 % Skonto bei Zahlung innerhalb von 10 Tagen"]; line = lambda t: roles(("Rechnungsbetrag 885,36 EUR", t), more)
    for t in ("Rechnungsbetrag ohne Skonto {}", "Rechnungsbetrag vor Skonto {}", "Gesamtbetrag ohne Skonto: {}", "Rechnungsbetrag (ohne Skonto) {}", "Rechnungsbetrag vor Abzug von 2 % Skonto {}", "Rechnungsbetrag vor Skontoabzug {}", "Bruttobetrag ohne Abzug von Skonto {}", "Rechnungsbetrag {} ohne Skonto",
              "Rechnungsbetrag {} (vor Skonto)", "Rechnungsbetrag (Skonto nicht abgezogen) {}", "Invoice total before cash discount {}", "Invoice total {} without early payment discount", "Endbetrag, Skonto noch nicht berücksichtigt {}"):
        assert line(t.format("885,36 EUR"))["gross"] == "same", t
        assert line(t.format("867,65 EUR"))["gross"] == "diff", t
        assert line(t.format("885,35 EUR"))["gross"] in ("open", "diff"), t
    for t in ("Zahlbetrag ohne Skonto {}", "Ohne Skonto: {}", "Zahlbetrag {} ohne Skonto", "2 % Skonto bis 05.12.2026|Zahlbar bis 25.12.2026 ohne Abzug {}", "2 % Skonto bis 05.12.2026|Zahlbetrag in voller Höhe {}", "2 % Skonto bis 05.12.2026, ohne Skonto {}"):
        assert not {"open", "diff"} & set(roles((), t.format("885,36 EUR").split("|")).values()), t
        assert {"open", "diff"} & set(roles((), t.format("867,60 EUR").split("|") + more).values()), t

def test_full_payment_words_around_the_amount():
    after = ["2 % Skonto bei Zahlung innerhalb von 10 Tagen"]; bad = lambda t, more=after: bool({"open", "diff"} & set(roles((), t.split("|") + more).values()))
    for t in ("Zahlbetrag {} ohne Abzug", "Zahlbetrag {} in voller Höhe", "Zahlbetrag {}, zahlbar bis 25.12.2026 ohne Abzug", "Zahlbetrag {} (ohne jeden Abzug)", "Zahlbetrag {}, 30 Tage netto", "Zahlbetrag {}|Zahlbar bis 25.12.2026 ohne Abzug", "Zahlbar innerhalb von 30 Tagen ohne Abzug|Zahlbetrag {}",
              "Amount due {} without deduction", "Amount payable {} in full", "Zu zahlen {} abzugsfrei", "Zahlbetrag ohne Abzug {}", "Zahlbetrag {} rein netto", "Bitte überweisen Sie {} ohne Abzüge", "Zahlbetrag {} (ohne Skontoabzug)"):
        assert not bad(t.format("885,36 EUR")), t
        for x in ("867,65 EUR", "885,35 EUR", "985,36 EUR"): assert bad(t.format(x)), (t, x)

def test_bases_and_wrapped_deductions_are_no_payments():
    ok = lambda *l: (r := roles((), l)).get("terms") == "terms" and not {"open", "diff"} & set(r.values()); T = "2 % Skonto bei Zahlung innerhalb von 10 Tagen"
    for l in (("2 % Skonto auf eine Skontobasis von 1000,00 EUR",), (T, "Skontobasis 1000,00 EUR"), ("Skontofähiger Betrag 1000,00 EUR", T), ("2 % Skonto auf 1000,00 EUR",), ("Skonto 2 % (Basis netto): 14,88 EUR",), ("Skonto 2 % (Basis netto): 17,71 EUR",), ("Skonto 2 % (Skontobasis: Nettobetrag) = 14,88 EUR",), ("Skonto 2 % netto: 14,88 EUR",),
              ("2 % Skonto (Basis: Rechnungsbetrag): 17,71 EUR",), ("2 % Skonto", "Bei Zahlung innerhalb von 10 Tagen", "- 17,71 EUR"), ("2 % Skonto", "Bei Zahlung innerhalb von 10 Tagen", "17,71 EUR"), ("2 % Skonto", "-17,71"), ("Skontobetrag", "17,71 EUR", T)): assert ok(*l), (l, roles((), l))
    for l in ((T, "Zahlbetrag netto 744,00 EUR"), ("2 % Skonto (Basis netto), Zahlbetrag 870,48 EUR",), (T, "Zahlbetrag", "867,65 EUR"), ("Skontobasis 1000,00 EUR, Zahlbetrag 867,65 EUR", T), ("2 % Skonto", "Bei Zahlung innerhalb von 10 Tagen", "867,65 EUR")): assert "open" in roles((), l).values(), l
    assert "Bei Zahlung" in " ".join(hybrid.compare({"number": None, "net": None, "gross": Decimal("885.36"), "payable": None, "ibans": []}, fields.extract("x"), "2 % Skonto\nBei Zahlung innerhalb von 10 Tagen\n- 17,71 EUR")["terms"][2])
    assert "payable" not in roles((), ("885,35 EUR", T)) and roles((), ("885,35 EUR", T))["extra"] == "extra"       # an amount without any name is only mentioned

def test_net_beside_a_payment_name_explains_nothing():
    names = ("Restbetrag", "Offener Betrag", "Zahlbar", "Zu bezahlen", "Zahlbetrag", "Zu zahlen", "Zu zahlender Betrag", "Bitte überweisen Sie", "Fälliger Betrag", "Überweisungsbetrag", "Forderung", "Saldo", "Amount due", "Amount payable", "Outstanding balance", "Bitte begleichen Sie", "Jetzt zu zahlen:", "Lastschriftbetrag", "Abbuchungsbetrag", "Restzahlung")
    for n in names:
        for t in ("{n} netto {v}", "{n} (netto) {v}", "{n} ohne MwSt. {v}", "Netto {n} {v}", "{n} {v}"):
            for more in ((), ("2 % Skonto bei Zahlung innerhalb von 10 Tagen",)):
                f = lambda v: {"open", "diff"} & set(roles((), (t.format(n=n, v=v),) + more).values()); assert f("744,00 EUR") and not f("885,36 EUR"), (n, t, more)
    for t in ("Rechnungsbetrag netto 744,00 EUR", "Nettobetrag 744,00 EUR", "Summe 744,00 EUR", "Warenwert netto 744,00 EUR", "Gesamt netto 744,00 EUR", "Zahlbar innerhalb von 30 Tagen netto"): assert not {"open", "diff"} & set(roles((), (t,)).values()), t

def test_more_bases_and_deductions():
    T = ("20 % Skonto", "Bei Zahlung innerhalb von 10 Tagen")
    for l in (("2 % Skonto, Basis: 1000,00 EUR",), ("Berechnungsbasis für 2 % Skonto: 1000,00 EUR",), ("Berechnungsgrundlage 1000,00 EUR", *T), (*T, "- 177,07 EUR"), (*T, "177,07- EUR"), (*T, "177,07 EUR Abzug"), (*T, "177,07 EUR Ersparnis"), (*T, "Abzug 177,07 EUR")):
        r = hybrid.compare({"number": None, "net": Decimal("744"), "gross": Decimal("885.36"), "payable": Decimal("885.36"), "ibans": []}, fields.extract("x"), "\n".join(l))
        assert not {"open", "diff"} & {v[0] for v in r.values()} and next(x for x in l if re.search(r",\d\d", x)) in r["terms"][2], (l, r)
    assert "open" in roles((), ("2 % Skonto, Basis: 1000,00 EUR, Zahlbetrag 867,65 EUR",)).values() and "open" in roles((), (*T, "Zahlbetrag -177,07 EUR")).values()

def test_names_behind_the_amount():
    bad = lambda *l, **x: {"open", "diff"} & set(roles((), l, **x).values()); S = "2 % Skonto"; T = "2 % Skonto bei Zahlung innerhalb von 10 Tagen"
    for t in ("{v} EUR Rechnungsbetrag", "{v} EUR zu zahlen", "{v} € zahlbar", "Bitte {v} EUR überweisen", "Bitte {v} EUR bis zum 31.01.2027 auf unser Konto überweisen", "Wir bitten Sie, den Betrag von {v} EUR zu begleichen", "Nach Abzug der Anzahlung sind {v} EUR zu zahlen", "Sie haben noch {v} EUR zu bezahlen",
              "{v} EUR Gesamtbetrag", "{v} EUR (Zahlbetrag)", "{v} EUR offener Betrag", "{v} EUR fällig am 31.01.2027", "Es sind {v} EUR fällig", "EUR {v} due", "{v} EUR amount due", "EUR {v} to be paid by 31 January", "{v} EUR werden abgebucht", "Der Betrag {v} EUR wird abgebucht", "Nettobetrag {v} EUR zu zahlen", "{v} EUR zu zahlen, 2 % Skonto = 17,71 EUR", "{v} EUR Restbetrag", "{v} EUR bis 31.01.2027 ohne Abzug", "Wir berechnen Ihnen {v} EUR rein netto", "{v} EUR, 30 Tage netto", "{v} EUR, zahlbar bis 31.01.2027"):
        for more in ((), (S,), (T,)):
            for v in ("744,00", "885,35", "867,65"): assert bad(*more, t.format(v=v)), (t, v, more)
            assert not bad(*more, t.format(v="885,36")), (t, more)
    assert bad("Wir bitten Sie, 744,00 EUR bis zum 31.01.2027", "auf unser Konto zu überweisen")
    for l in (("Nettobetrag 744,00 EUR Zahlbetrag 885,36 EUR",), ("Nettobetrag 744,00 EUR, zahlbar bis 31.01.2027",), ("MwSt. 141,36 EUR Zahlbar bis 31.01.2027",), ("744,00 EUR Nettobetrag",), ("744,00 EUR Netto 141,36 EUR MwSt. 885,36 EUR Rechnungsbetrag",), ("2 % Skonto = 17,71 EUR bei sofortiger Zahlung",), ("17,71 EUR Skonto, wenn Sie bis 10.01.2027 überweisen",),
              ("2 % Skonto (17,71 EUR) vom Rechnungsbetrag",), ("2 % Skonto auf 885,36 EUR Rechnungsbetrag",), (S, "Berechnungsbasis netto", "1000,00 EUR"), (S, "Berechnungsbasis Rechnungsbetrag: 1000,00 EUR"), ("20 % Skonto", "Abzug bei Zahlung innerhalb von 10 Tagen: -177,07 EUR"), ("20 % Skonto", "Abzug bei Zahlung innerhalb von 10 Tagen: 177,07 EUR"), (S, "Abzug, wenn Sie bis 10.01.2027 zahlen: 17,71 EUR"), ("20 % Skonto", "Bei Zahlung innerhalb von 10 Tagen", "885,36 EUR Abzug")):
        r = roles((), l); assert not {"open", "diff"} & set(r.values()), (l, r)
    assert not {"open", "diff"} & set(roles((), ("Versand 244,00 EUR", "bitte überweisen Sie den Betrag innerhalb von 14 Tagen")).values())
