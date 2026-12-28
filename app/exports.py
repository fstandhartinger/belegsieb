"""CSV exports. DATEV format as published on developer.datev.de (header 700, category 21, version 13), read on 28 Dec 2026."""
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

COLS = (["Umsatz (ohne Soll/Haben-Kz)", "Soll/Haben-Kennzeichen", "WKZ Umsatz", "Kurs", "Basis-Umsatz", "WKZ Basis-Umsatz", "Konto", "Gegenkonto (ohne BU-Schlüssel)", "BU-Schlüssel", "Belegdatum", "Belegfeld 1", "Belegfeld 2", "Skonto", "Buchungstext", "Postensperre", "Diverse Adressnummer", "Geschäftspartnerbank", "Sachverhalt", "Zinssperre", "Beleglink"]
        + [x for i in range(1, 9) for x in (f"Beleginfo - Art {i}", f"Beleginfo - Inhalt {i}")] + ["KOST1 - Kostenstelle", "KOST2 - Kostenstelle", "Kost-Menge", "EU-Land u. UStID (Bestimmung)", "EU-Steuersatz (Bestimmung)", "Abw. Versteuerungsart", "Sachverhalt L+L", "Funktionsergänzung L+L", "BU 49 Hauptfunktionstyp", "BU 49 Hauptfunktionsnummer", "BU 49 Funktionsergänzung"]
        + [x for i in range(1, 21) for x in (f"Zusatzinformation - Art {i}", f"Zusatzinformation- Inhalt {i}")] + ["Stück", "Gewicht", "Zahlweise", "Forderungsart", "Veranlagungsjahr", "Zugeordnete Fälligkeit", "Skontotyp", "Auftragsnummer", "Buchungstyp", "USt-Schlüssel (Anzahlungen)", "EU-Land (Anzahlungen)", "Sachverhalt L+L (Anzahlungen)", "EU-Steuersatz (Anzahlungen)", "Erlöskonto (Anzahlungen)", "Herkunft-Kz", "Buchungs GUID", "KOST-Datum", "SEPA-Mandatsreferenz", "Skontosperre", "Gesellschaftername", "Beteiligtennummer", "Identifikationsnummer", "Zeichnernummer", "Postensperre bis", "Bezeichnung SoBil-Sachverhalt", "Kennzeichen SoBil-Buchung", "Festschreibung", "Leistungsdatum", "Datum Zuord. Steuerperiode", "Fälligkeit", "Generalumkehr (GU)", "Steuersatz", "Land", "Abrechnungsreferenz", "BVV-Position", "EU-Land u. UStID (Ursprung)", "EU-Steuersatz (Ursprung)", "Abw. Skontokonto"])
assert len(COLS) == 125


class ExportError(Exception): pass


def _d(s): return Decimal(str(s))
def _de(x): return f"{x:.2f}".replace(".", ",")
def cell(s):
    s = re.sub(r"[\r\n\t]+", " ", str(s if s is not None else ""))
    return "'" + s if s and s[0] in "=+-@" and not re.fullmatch(r"-?[\d.,]+", s) else s
def quote(s): return '"' + str(s).replace('"', '""') + '"'


def review_csv(rows, lang):
    de = lang == "de"
    head = ["Datei", "Ergebnis", "Lieferant", "USt-IdNr.", "Rechnungsnummer", "Rechnungsdatum", "Leistungsdatum", "Fällig", "Netto", "USt", "Brutto", "Währung", "IBAN", "Ausnahmen"] if de else ["File", "Result", "Supplier", "VAT ID", "Invoice number", "Invoice date", "Date of supply", "Due", "Net", "VAT", "Gross", "Currency", "IBAN", "Exceptions"]
    V = {"block": ("Nicht buchen", "Do not post"), "review": ("Prüfen", "Review"), "clean": ("Ohne Ausnahme", "No exception")}
    def dt(s):
        try: d = date.fromisoformat(s)
        except (TypeError, ValueError): return ""
        return d.strftime("%d.%m.%Y") if de else s
    def am(s):
        try: return _de(_d(s)) if de else f"{_d(s):.2f}"
        except (InvalidOperation, TypeError): return ""
    out = [";".join(quote(h) for h in head)]
    for r in rows:
        f = r.get("fields") or {}
        ex = " | ".join(f"{x.get('label')}: {x.get('message')}" for x in r.get("findings", []) if x.get("status") in ("fail", "warn"))
        vals = [r.get("name"), V.get(r.get("verdict"), ("", ""))[0 if de else 1], f.get("supplier"), f.get("vat_id"), f.get("number"), dt(f.get("date")), dt(f.get("service_date")), dt(f.get("due")), am(f.get("net")), am(f.get("vat")), am(f.get("gross")), f.get("currency"), f.get("iban"), ex]
        out.append(";".join(quote(cell(v)) for v in vals))
    return ("\ufeff" + "\r\n".join(out) + "\r\n").encode("utf-8")


def datev(rows, p, now=None):
    now = now or datetime.now()
    num = lambda k, lo, hi, name: _num(p.get(k), lo, hi, name)
    berater, mandant = num("berater", 1001, 9999999, "Beraternummer"), num("mandant", 1, 99999, "Mandantennummer")
    konto, gegen = num("konto", 1, 999999999, "Aufwandskonto"), num("gegenkonto", 1, 999999999, "Kreditorenkonto")
    length = num("kontolaenge", 4, 8, "Sachkontenlänge") if p.get("kontolaenge") else max(4, len(str(konto)))
    if len(str(konto)) > length: raise ExportError("Aufwandskonto ist länger als die Sachkontenlänge")
    if len(str(gegen)) > length + 1: raise ExportError("Kreditorenkonto darf höchstens eine Stelle länger sein als die Sachkontenlänge")
    lines, ds = [], []
    for r in rows:
        f = r.get("fields") or {}
        try: d = date.fromisoformat(f["date"]); gross = _d(f["gross"])
        except (KeyError, TypeError, ValueError, InvalidOperation): raise ExportError(f"{r.get('name') or 'Beleg'}: Datum oder Bruttobetrag fehlt")
        if gross == 0: continue
        ds.append(d)
        cur = re.sub(r"[^A-Z]", "", (f.get("currency") or "EUR").upper())[:3] or "EUR"
        if cur != "EUR": raise ExportError(f"{r.get('name') or 'Beleg'}: nur EUR-Belege können in den Buchungsstapel ({cur})")
        parts = [(gross, f.get("rate"))]
        tx = f.get("taxes") or []
        if len(tx) > 1 and all(t.get("base") for t in tx):
            sp = [(_d(t["base"]) + _d(t["tax"]), t["rate"]) for t in tx]
            if abs(sum(x for x, _ in sp) - gross) <= Decimal("0.02"): parts = sp
        for amt, rate in parts:
            row = [""] * 125
            credit = (amt < 0) != (r.get("doc_type") == "credit_note")
            row[0], row[1], row[2] = _de(abs(amt)), quote("H" if credit else "S"), quote(cur)
            row[6], row[7] = str(konto), str(gegen)
            bu = p.get("bu19") if str(rate) == "19" else p.get("bu7") if str(rate) == "7" else ""
            row[8] = quote(re.sub(r"\D", "", str(bu or "")).zfill(4)[-4:]) if bu else '""'
            row[9] = d.strftime("%d%m")
            row[10] = quote(re.sub(r"[^A-Za-z0-9_$&%*+\-/]", "", f.get("number") or "")[:36])
            row[13] = quote(re.sub(r'["\r\n;]', " ", f.get("supplier") or "")[:60])
            row[113] = "0"
            lines.append(";".join(row))
    if not lines: raise ExportError("Keine Belege ausgewählt")
    wj = p.get("wj") or ""
    try: start = date.fromisoformat(wj) if wj else date(min(ds).year, 1, 1)
    except ValueError: raise ExportError("Wirtschaftsjahresbeginn ist kein gültiges Datum")
    end = date(start.year + 1, start.month, min(start.day, 28)) if start.day > 28 else start.replace(year=start.year + 1)
    if any(not start <= d < end for d in ds): raise ExportError("Alle Belege einer Datei müssen im selben Wirtschaftsjahr liegen")
    h = ['"EXTF"', "700", "21", '"Buchungsstapel"', "13", now.strftime("%Y%m%d%H%M%S") + "000", "", '"RE"', '""', '""', str(berater), str(mandant), start.strftime("%Y%m%d"), str(length), min(ds).strftime("%Y%m%d"), max(ds).strftime("%Y%m%d"),
         quote("Eingangsrechnungen " + min(ds).strftime("%m-%Y")), '""', "1", "0", "0", '"EUR"', "", '""', "", "", '""', "", "", '""', '""']
    assert len(h) == 31
    return ("\r\n".join([";".join(h), ";".join(COLS)] + lines) + "\r\n").encode("cp1252", "replace")


def _num(v, lo, hi, name):
    s = str(v or "").strip()
    if not s.isdigit() or not lo <= int(s) <= hi: raise ExportError(f"{name} fehlt oder ist ungültig ({lo} bis {hi})")
    return int(s)
