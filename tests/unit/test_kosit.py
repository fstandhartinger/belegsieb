"""Format check: reports recorded from the real validator 1.6.3 (28 Dec 2026), and the comparison of XML and PDF."""
import asyncio, sys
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
    ("skonto", "skonto", (), ["Endpreis nach Skonto 985,36 EUR"], {}), ("gross", "open", (), ["Zahlbetrag nach Abzug der Anzahlung 985,36 EUR"], {}), ("gross", "open", (), ["Bitte überweisen Sie ohne Abzug 985,36 EUR"], {}),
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
Bei Zahlung bis 02.12.2026 gewähren wir 2 % Skonto: 867,65 EUR
Skontobetrag 17,71 EUR
Zahlbetrag bei Skonto 867,65 EUR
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
Bei Überweisung bis 05.12.2026 mit 3 % Skonto: 858,80 EUR
Abzgl. 3 % Skonto 26,56 EUR = 858,80 EUR
Zahlbetrag nach Skonto 858,80 EUR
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
    for p, v in (("2", "867,65"), ("3", "858,80"), ("2,5", "863,23"), ("3,00", "858,80")):
        fine += [x.format(p=p, v=v) for x in ("Bei Zahlung binnen 10 Tagen {p} % Skonto: Zahlbetrag {v} EUR", "Zahlbar bis 05.12.2026 mit {p} % Skonto: {v} EUR", "Bis 05.12.2026 abzgl. {p} % Skonto zu zahlen {v} EUR", "{p} % Skonto bis 05.12.2026\nZahlbetrag {v} EUR",
                                              "Zahlbetrag {v} EUR bei {p} % Skonto", "Endpreis nach {p} % Skonto {v} EUR", "Überweisen Sie bis 05.12. unter Abzug von {p} % Skonto {v} EUR")]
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

def test_cash_discount():
    bad = lambda *l: "skonto" in roles((), l) or "open" in roles((), l).values() or "diff" in roles((), l).values()
    wrong = ["Bei Zahlung binnen 10 Tagen 2 % Skonto: Zahlbetrag " + x + " EUR" for x in ("880,00", "870,00", "867,66", "867,64", "885,36", "17,71")] + ["2 % Skonto: Abzug " + x + " EUR" for x in ("10,00", "17,70", "17,72", "141,36", "744,00")]
    wrong += ["Bei Zahlung binnen 10 Tagen 15 % Skonto: Zahlbetrag 870,00 EUR", "Endpreis nach 2 % Skonto 800,00 EUR", "3 % Skonto auf Warenwert 700,00 EUR = 14,00 EUR"]
    assert [l for l in wrong if not bad(l)] == [] and bad("Versicherungssumme 44000,00 EUR", "Bei Zahlung binnen 10 Tagen 2 % Skonto: Zahlbetrag 880,00 EUR") and bad("2 % Skonto bis 05.12.2026", "Zahlbetrag 870,00 EUR")
    fine = ["Bei Zahlung binnen 10 Tagen 2 % Skonto: Zahlbetrag 867,65 EUR", "2 % Skonto: Abzug 17,71 EUR", "15 % Skonto: Zahlbetrag 752,56 EUR", "2 % Skonto auf Warenwert 700,00 EUR = 14,00 EUR", "2 % Skonto auf 744,00 EUR: 14,88 EUR", "Skontofähiger Betrag 885,36 EUR", "Skontofähiger Betrag 700,00 EUR", "Skontobetrag 17,71 EUR", "3 % Skonto bis 05.12.2026: 858,80 EUR, 2 % bis 12.12.2026: 867,65 EUR", "Skonto 2,00 % 17,71 EUR", "Zahlbar bis 05.12.2026 mit 2% Skonto 867,65 EUR oder bis 25.12.2026 netto 885,36 EUR"]
    assert [l for l in fine if bad(l)] == []

def test_cash_discount_message(monkeypatch):
    r = pdfrow(monkeypatch, more=["2 % Skonto: Abzug 10,00 EUR"]); assert r["status"] == "warn" and "29,51" in r["message"] and "Brutto" not in r["message"]

MORE_CONFLICT = [
    ('2% cash discount if paid within 10 days: 880.00 EUR',),
    ('Skonto 2 % = 10,00 EUR',),
    ('Skonto (2 %) 10,00 EUR',),
    ('2 % Skonto (10,00 EUR)',),
    ('abzgl. 2 % Skonto 10,00 EUR',),
    ('Bei Zahlung bis 05.12.2026 2 % Skonto, Zahlbetrag 800,00 EUR',),
    ('Zahlbetrag bei 2 % Skonto', '880,00 EUR'),
    ('2 % Skonto', '10,00 EUR'),
    ('Skontobetrag 2 %: 10,00 EUR',),
    ('Zahlbetrag abzgl. 2 % Skonto: 880,00 EUR',),
    ('Zahlbar in 10 Tagen mit 2 % Skonto = 880,00 EUR',),
    ('Rechnungsbetrag 985,36 EUR abzgl. 2 % Skonto 867,65 EUR',),
    ('Rechnungsbetrag 885,36 EUR abzgl. 2 % Skonto 880,00 EUR',),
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
    ('2% cash discount if paid within 10 days: 867.65 EUR',),
    ('Skonto 2 % = 17,71 EUR',),
    ('Skonto (2 %) 17,71 EUR',),
    ('2 % Skonto (17,71 EUR)',),
    ('Rechnungsbetrag 885,36 EUR abzgl. 2 % Skonto 867,65 EUR',),
    ('Zahlbetrag bei 2 % Skonto', '867,65 EUR'),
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

def test_cash_discount_binding(monkeypatch):
    st = lambda *l: {v for v in roles((), l).values() if v in ("open", "diff", "skonto")}
    wrong = [("2 % Skonto auf 744,00 EUR: Abzug 17,71 EUR",), ("Bei Zahlung binnen 5 Tagen 2 % Skonto: Zahlbetrag 867,65 EUR", "Bei Zahlung binnen 10 Tagen 3 % Skonto: Zahlbetrag 867,65 EUR"), ("2 % Skonto auf 744,00 EUR", "Abzug 10,00 EUR"), ("2 % Skonto", "Abzug 10,00 EUR"),
             ("Skonto: Abzug 141,36 EUR",), ("Skonto", "Abzug 141,36 EUR"), ("10 Tage 2 % Skonto, 30 Tage netto 985,36 EUR",), ("Zahlbar innerhalb 30 Tagen netto 985,36 EUR",), ("Net 30 days 985.36 EUR",), ("3 % Skonto bis 05.12.2026: 858,80 EUR, 2 % bis 12.12.2026: 858,80 EUR",), ("2 % Skonto 17,71 EUR, Zahlbetrag 880,00 EUR",), ("2 % Skonto auf 985,36 EUR",)]
    fine = [("2 % Skonto auf 744,00 EUR: Abzug 14,88 EUR",), ("Bei Zahlung binnen 5 Tagen 3 % Skonto: Zahlbetrag 858,80 EUR", "Bei Zahlung binnen 10 Tagen 2 % Skonto: Zahlbetrag 867,65 EUR"), ("2 % Skonto auf 744,00 EUR", "Abzug 14,88 EUR"), ("2 % Skonto", "Abzug 17,71 EUR"), ("Skonto: Abzug 17,71 EUR",),
            ("10 Tage 2 % Skonto, 30 Tage netto 885,36 EUR",), ("Net 30 days 885.36 EUR",), ("2 % Skonto 17,71 EUR, Zahlbetrag 867,65 EUR",), ("Rechnungsbetrag 885,36 EUR, bei Zahlung bis 05.12.2026 2 % Skonto",), ("Bei Zahlung bis 05.12.2026 abzüglich 2 % Skonto von 17,71 EUR",), ("10 Tage 2 % Skonto (17,71 EUR), 30 Tage netto",), ("2 % Skonto auf 744,00 EUR: Abzug 14,88 EUR, Zahlbetrag 870,48 EUR",)]
    assert [l for l in wrong if not st(*l)] == [] and [l for l in fine if st(*l)] == []
    r = pdfrow(monkeypatch, more=["10 Tage 2 % Skonto, 30 Tage netto 1.575,60 EUR"]); assert r["status"] != "ok" and "Skonto" not in r["message"] and "1.575,60" in r["message"]

PAYABLE = ['Bei Zahlung binnen 10 Tagen {p} % Skonto: Zahlbetrag {x} EUR','Zahlbar bis 05.12.2026 abzüglich {p} % Skonto: {x} EUR','Bis 05.12.2026 mit {p} % Skonto {x} EUR','Zahlbetrag bei {p} % Skonto {x} EUR','{p} % Skonto bis 05.12.2026|Zahlbetrag {x} EUR','Zahlbetrag {x} EUR bei {p} % Skonto','{p}% Skonto innerhalb von 10 Tagen = {x} EUR','Rechnungsbetrag abzgl. {p} % Skonto {x} EUR','{p} % cash discount within 10 days, amount payable {x} EUR','Skonto {p} %, zu zahlen {x} EUR']
SAVING = ['{p} % Skonto: Abzug {x} EUR','Skonto {p} % = {x} EUR','Skonto ({p} %) {x} EUR','{p} % Skonto|Abzug {x} EUR','Skontobetrag {p} %: {x} EUR','abzgl. {p} % Skonto {x} EUR','{p} % Skonto auf 885,36 EUR = {x} EUR','Skontobetrag {x} EUR ({p} %)']
def test_cash_discount_product():
    show = lambda x: f"{x:.2f}".replace(".", ","); g = Decimal("885.36"); missed, false = [], []
    alarm = lambda t, p, x: any(v in ("open", "diff", "skonto") for v in roles((), t.format(p=p, x=show(x)).split("|")).values())
    for p in ("1", "2", "2,5", "3,00", "10"):
        save = (g * Decimal(p.replace(",", ".")) / 100).quantize(Decimal("0.01"), "ROUND_HALF_UP")
        for texts, right in ((PAYABLE, g - save), (SAVING, save)):
            missed += [(t, p, d) for t in texts for d in ("0.01", "-0.01", "5", "100", "-7.31") if right + Decimal(d) > 0 and not alarm(t, p, right + Decimal(d))]; false += [(t, p) for t in texts if alarm(t, p, right)]
    assert missed == [] and false == []

BLOCKS = ['{p} % Skonto auf {b} EUR: Abzug {s} EUR','{p} % Skonto auf {b} EUR: Zahlbetrag {z} EUR','Abzug {s} EUR ({p} % Skonto auf {b} EUR)','Zahlbetrag {z} EUR ({p} % Skonto auf {b} EUR)','Skontobetrag {s} EUR ({p} % auf {b} EUR)','{s} EUR Skonto ({p} % von {b} EUR)',
 'Skontobasis {b} EUR|{p} % Skonto: Abzug {s} EUR','Skontofähiger Betrag {b} EUR|{p} % Skonto: Zahlbetrag {z} EUR','Skontobasis: {b} EUR|{p} % Skonto|Abzug {s} EUR','Skontobasis {b} EUR, {p} % Skonto, Abzug {s} EUR',
 '{p} % Skonto auf {b} EUR|Abzug {s} EUR','{p} % Skonto auf {b} EUR|Bei Zahlung innerhalb von 10 Tagen|Abzug {s} EUR','{p} % Skonto auf {b} EUR|Zahlbar bis 05.12.2026|Abzug: {s} EUR','{p} % Skonto auf {b} EUR|Abzug {s} EUR|Zahlbetrag {z} EUR','Bei Zahlung bis 05.12.2026|{p} % Skonto auf {b} EUR = {s} EUR','{p} % Skonto auf {b} EUR: Abzug {s} EUR, Zahlbetrag {z} EUR','Skonto {p} % auf {b} EUR: {s} EUR']
BLOCKS_TOTAL = ['{p} % Skonto|Bei Zahlung innerhalb von 10 Tagen|Abzug {s} EUR','{p} % Skonto|Bei Zahlung innerhalb von 10 Tagen|Zahlbetrag {z} EUR','{p} % Skonto bis 05.12.2026|Abzug {s} EUR','Zahlungsbedingungen:|10 Tage {p} % Skonto, 30 Tage netto|Skontobetrag {s} EUR','Abzug {s} EUR ({p} % Skonto)','{p} % Skonto|Abzug {s} EUR|Zahlbetrag {z} EUR']
def test_cash_discount_blocks():
    show = lambda x: f"{x:.2f}".replace(".", ","); g = Decimal("885.36"); missed, false = [], []
    for p in ("1", "2,5", "3,00"):
        for b in (g, Decimal("744.00")):
            share = lambda v: (v * Decimal(p.replace(",", ".")) / 100).quantize(Decimal("0.01"), "ROUND_HALF_UP"); s = share(b); z = g - s
            for t in BLOCKS + (BLOCKS_TOTAL if b == g else []):
                alarm = lambda s, z: any(v in ("open", "diff", "skonto") for v in roles((), t.format(p=p, b=show(b), s=show(s), z=show(z)).split("|")).values())
                if alarm(s, z): false.append(t)
                wrong = [(s + d, z) for d in (Decimal("0.01"), Decimal(6)) if "{s}" in t] + [(s, z + d) for d in (Decimal("-0.01"), Decimal(6)) if "{z}" in t] + ([(share(g), z)] if b != g and "{s}" in t else []) + ([(s, b - s)] if b != g and "{z}" in t else [])
                missed += [(t, w) for w in wrong if not alarm(*w)]
    assert missed == [] and false == []

def test_other_deduction_below_terms():
    assert roles((), ["Zahlbar innerhalb 30 Tagen netto bis 04.07.2018, 3% Skonto innerhalb 10 Tagen bis 15.06.2018", "Zu- und Abschläge", "Abschlag Sondernachlass 10,00 19 % UST"]).get("skonto") is None

def test_cash_discount_lines_in_any_order(monkeypatch):
    from itertools import permutations
    bad = lambda l: any(v in ("open", "diff", "skonto") for v in roles((), l).values()); missed, false = [], []
    for basis, save in ((None, "17,71"), ("Skontobasis 744,00 EUR", "14,88"), ("2 % Skonto vom Nettobetrag 744,00 EUR", "14,88")):
        for head in permutations([x for x in (basis, None if basis and "%" in basis else "2 % Skonto", "Bei Zahlung innerhalb von 10 Tagen") if x]):
            for name in ("Abzug", "Abzugsbetrag", "abzgl.", "Skontobetrag", "Ersparnis", "minus"):
                if bad(list(head) + [f"{name} {save} EUR"]): false.append((head, name))
                missed += [(head, name, x) for x in ("10,00", "17,71" if basis else "17,72") if not bad(list(head) + [f"{name} {x} EUR"])]
    assert missed == [] and false == []
    r = pdfrow(monkeypatch, more=["2 % Skonto", "Bei Zahlung innerhalb von 10 Tagen", "- 10,00 EUR"]); assert r["status"] == "warn" and "nicht sicher nachrechnen" in r["message"] and "Brutto" not in r["message"]
    assert "skonto" not in roles((), ["2 % Skonto innerhalb von 10 Tagen", "Zusätzlicher Kulanznachlass", "Abzug 10,00 EUR"])

def test_cash_discount_offers(monkeypatch):
    bad = lambda *l: any(v in ("open", "diff", "skonto") for v in roles((), l).values()); missed, false = [], []
    A, B = ("2 % Skonto auf 885,36 EUR", "17,71", "14,88"), ("2 % Skonto, Skontobasis 744,00 EUR", "14,88", "17,71")
    C3, D3 = ("3 % Skonto auf 885,36 EUR", "26,56", "22,32"), ("3 % Skonto, Skontobasis 744,00 EUR", "22,32", "26,56")
    for first in (A, B):
        for second in (C3, D3):
            for link in ("Alternativ: ", "Alternativ ", "oder ", ""):
                for join in ((lambda h, x: [h, f"Abzug {x} EUR"]), (lambda h, x: [h + f": Abzug {x} EUR"])):
                    for k, (x, y) in enumerate(((1, 1), (2, 1), (1, 2))):
                        l = join(first[0], first[x]) + join(link + second[0], second[y])
                        if k == 0 and bad(*l): false.append(l)
                        if k and not bad(*l): missed.append(l)
    for name in ("Skontobasis", "Skontofähiger Betrag", "Bemessungsgrundlage", "Skontobasis:"):
        for value in ("744,00 EUR", "EUR 744,00", "744,00"):
            for rest in (("2 % Skonto", "Abzug {} EUR"), ("2 % Skonto: Abzug {} EUR",), ("Skonto 2 %", "Skontobetrag {} EUR")):
                l = [name, value] + list(rest)
                if bad(*[x.format("14,88") for x in l]): false.append(l)
                if not bad(*[x.format("17,71") for x in l]): missed.append(l)
    for name in ("Abzugsbetrag", "Abzug", "Skontobetrag", "Skonto", "Ersparnis"):
        for terms in ("2 % Skonto bei Zahlung innerhalb von 10 Tagen", "Bei Zahlung innerhalb von 10 Tagen 2 % Skonto") + (("2 % bei Zahlung innerhalb von 10 Tagen",) if "Skonto" in name else ()):
            if bad(f"{name} 17,71 EUR", terms): false.append((name, terms))
            if not bad(f"{name} 10,00 EUR", terms): missed.append((name, terms))
    for t in ("Skonto 2 % vom Nettobetrag: Abzug {} EUR", "2 % Skonto vom Nettobetrag, Abzug {} EUR", "Skonto 2 % auf den Nettobetrag: Ersparnis {} EUR"):
        if bad(t.format("14,88")): false.append(t)
        if not bad(t.format("17,71")): missed.append(t)
    assert missed == [] and false == []
    assert not bad("Treuerabatt", "Abzug 10,00 EUR", "2 % Skonto bei Zahlung innerhalb von 10 Tagen") and not bad("Skonto 2 % vom Rechnungsbetrag: Abzug 17,71 EUR")

def test_cash_discount_is_never_silent(monkeypatch):
    def note(*more):
        with monkeypatch.context() as m:
            m.setattr(E, "TEXT", E.TEXT + list(more)); r = rows(None, E.pdf(E.cii()), "a.pdf")[1].get("skonto"); return r and (r["status"], r["message"])
    s, m = note("2 % Skonto", "Abzug 29,51 EUR"); assert s == "info" and "2 % auf 1.475,60 EUR: 29,51 EUR passt" in m
    assert "nicht nachgerechnet: 20,00 EUR" in note("Skontobetrag 20,00 EUR")[1] and "Ein Betrag dazu wurde nicht" in note("2 % Skonto innerhalb von 10 Tagen")[1]
    assert note() is None

OFFERS = ["{p} % Skonto auf {b} EUR: Abzug {s} EUR", "Abzug {s} EUR ({p} % Skonto auf {b} EUR)", "{p} % Skonto, Skontobasis {b} EUR: Abzug {s} EUR", "Abzug {s} EUR|{p} % Skonto auf {b} EUR", "{p} % Skonto auf {b} EUR|Abzug {s} EUR", "Skontobetrag {s} EUR|{p} % auf {b} EUR", "Skontobasis|{b} EUR|{p} % Skonto: Abzug {s} EUR"]
def test_two_offers_in_any_layout():
    from itertools import product
    bad = lambda t: any(v in ("open", "diff", "skonto") for v in roles((), t.split("|")).values()); sums = {"885,36": ("17,71", "26,56"), "744,00": ("14,88", "22,32")}; missed, false = [], []
    for one, two, join, b1, b2 in product(OFFERS, OFFERS, (" oder ", " Variante 2: ", " ", ", ", "|Alternativ: ", "|Variante 2: ", "|"), sums, sums):
        if "|" not in join and "|" in one + two: continue
        l = lambda x, y: one.format(p=2, b=b1, s=x) + join + two.format(p=3, b=b2, s=y); x, y = sums[b1][0], sums[b2][1]
        if bad(l(x, y)): false.append(l(x, y))
        missed += [t for t in (l("14,88" if x == "17,71" else "17,71", y), l(x, "22,32" if y == "26,56" else "26,56")) if not bad(t)]
    assert missed == [] and false == []
    assert hybrid.compare({"number": None, "net": None, "gross": Decimal("885.36"), "payable": None, "ibans": []}, fields.extract("x"), "Reparatur: Abzug 10,00 EUR\n2 % Skonto")["terms"][2] == [(Decimal("10.00"), None, None)]

def test_amount_to_pay_above_its_terms():
    bad = lambda *l: any(v in ("open", "diff", "skonto") for v in roles((), l).values()); T = "{} % Skonto bei Zahlung innerhalb von 10 Tagen"
    for head in ((), ("5 Tage 2 % Skonto", "Skontobetrag 17,71 EUR"), ("Zahlbetrag 867,65 EUR", T.format(2))):
        for link in ("", "Alternativ: ", "oder "): assert not bad(*head, link + "Zahlbetrag 858,80 EUR", T.format(3)) and bad(*head, link + "Zahlbetrag 858,81 EUR", T.format(3)) and (bad(*head, link + "Zahlbetrag 867,65 EUR", T.format(3)) or len(head) == 2 and "Tage 2" in head[0] and not link)
    assert not bad("Zahlbetrag 885,36 EUR", T.format(2)) and bad("Rechnungsbetrag 867,65 EUR", T.format(2))

NET_WORDS = ['vom Rechnungsbetrag netto','vom Rechnungsbetrag (netto)','vom Netto-Rechnungsbetrag','auf den Nettobetrag','auf den Nettowarenwert','auf Netto','auf den Betrag ohne MwSt.','vom Rechnungsbetrag ohne Umsatzsteuer','auf den Gesamtbetrag vor Steuern','vom Betrag exkl. USt','auf den Rechnungsbetrag zzgl. MwSt.','of the net amount','on the amount excluding VAT','auf den Warenwert','auf die Nettosumme','vom Gesamtbetrag netto','auf Nettobasis','(Skontobasis: Nettobetrag)','(Basis netto)']
GROSS_WORDS = ['vom Rechnungsbetrag','auf den Gesamtbetrag','vom Bruttobetrag','auf die Rechnungssumme','vom Endbetrag','auf den Rechnungsbetrag inkl. MwSt.','of the invoice total','on the total amount','','auf den Zahlbetrag','vom Rechnungsbetrag brutto','innerhalb von 10 Tagen']
SAVE_FORMS = ['2 % Skonto {n}|Abzug {s} EUR','2 % Skonto {n}: Abzug {s} EUR','Skonto 2 % {n}: {s} EUR','2 % Skonto {n}|bei Zahlung innerhalb von 10 Tagen|Abzug {s} EUR','Abzug {s} EUR|2 % Skonto {n}','Skontobetrag {s} EUR (2 % {n})','2 % Skonto {n} = {s} EUR']
PAY_FORMS = ['Zahlbetrag {s} EUR|2 % Skonto {n}','Zu zahlen: {s} EUR|Bei Zahlung innerhalb von 10 Tagen|2 % Skonto {n}','Alternativ: Zahlbetrag {s} EUR|2 % Skonto {n} bei Zahlung innerhalb von 10 Tagen','2 % Skonto {n}|Zahlbetrag {s} EUR','2 % Skonto {n}: Zahlbetrag {s} EUR','Zahlbetrag {s} EUR (2 % Skonto {n})','2 % Skonto {n}, zu zahlen {s} EUR','Zahlbetrag nach Abzug von 2 % Skonto {n}: {s} EUR','2 % Skonto {n}|Zahlbar bis 05.12.2026: {s} EUR']
def test_base_named_in_words():
    bad = lambda t, n, s: any(v in ("open", "diff", "skonto") for v in roles((), t.format(n=n, s=s).split("|")).values()); missed, false = [], []
    for words, forms, right, wrong in ((NET_WORDS, SAVE_FORMS, "14,88", ["17,71"]), (GROSS_WORDS, SAVE_FORMS, "17,71", ["14,88"]), (NET_WORDS, PAY_FORMS, "870,48", ["867,65", "729,12"]), (GROSS_WORDS, PAY_FORMS, "867,65", ["870,48"])):
        for n in words:
            for t in forms: false += [(t, n)] if bad(t, n, right) else []; missed += [(t, n, w) for w in wrong if not bad(t, n, w)]
    assert missed == [] and false == []

def test_unknown_base_is_not_confirmed():
    for n in ("auf den Lohnanteil", "auf Materialkosten", "(netto)", "auf den Rechnungsbetrag ohne Versandkosten", "vom Gesamtbetrag abzüglich Fremdleistungen"):
        t = f"2 % Skonto {n}\nAbzug 17,71 EUR"
        assert hybrid.compare({"number": None, "net": Decimal("744"), "gross": Decimal("885.36"), "payable": None, "ibans": []}, fields.extract("x"), t)["terms"][2] == [(Decimal("17.71"), None, None)]

def test_two_offers_with_different_bases():
    bad = lambda t: any(v in ("open", "diff", "skonto") for v in roles((), t.split("|")).values())
    for t in ("2 % Skonto auf den Nettobetrag|Abzug 14,88 EUR|3 % Skonto vom Rechnungsbetrag|Zahlbetrag {}", "Abzug 14,88 EUR (2 % Skonto auf den Nettobetrag)|3 % Skonto vom Rechnungsbetrag|Zahlbetrag {}"):
        assert not bad(t.format("858,80 EUR")) and bad(t.format("863,04 EUR"))
    t = "2 % Skonto auf den Nettobetrag: Abzug 14,88 EUR, Abzug {} EUR (3 % Skonto vom Rechnungsbetrag)"; assert not bad(t.format("26,56")) and bad(t.format("22,32"))
