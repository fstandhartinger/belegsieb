"""Combine arithmetic, formal rules and model probabilities into one list of findings.
status: ok | warn | fail | info.  source: rule | model | both"""
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
import re
from . import hybrid
from .fields import iban_ok, money, dates

C = Decimal("0.01")
HI, LO = 0.70, 0.30     # model probability bands, set from the labelled test set (tests/eval)
D = lambda *x: {Decimal(str(v)) for v in x} | {Decimal(0)}
RATES = {"DE": D(19, 7, 16, 5), "AT": D(20, 13, 10, 19), "CH": D(8.1, 2.6, 3.8), "GB": D(20, 5)}
# other countries: standard and reduced rates incl. recent changes, used for plausibility only (never a hard error)
SOFT = {"BE": D(21, 12, 6), "BG": D(20, 9), "HR": D(25, 13, 5), "CY": D(19, 9, 5, 3), "CZ": D(21, 12), "DK": D(25), "EE": D(24, 22, 13, 9, 5), "FI": D(25.5, 14, 13.5, 10), "FR": D(20, 10, 5.5, 2.1), "EL": D(24, 13, 6), "HU": D(27, 18, 5), "IE": D(23, 13.5, 9, 4.8), "IT": D(22, 10, 5, 4),
        "LV": D(21, 12, 5), "LT": D(21, 12, 9, 5), "LU": D(17, 14, 8, 3), "MT": D(18, 12, 7, 5), "NL": D(21, 9), "PL": D(23, 8, 5), "PT": D(23, 13, 6), "RO": D(21, 19, 11, 9, 5), "SK": D(23, 20, 19, 10, 5), "SI": D(22, 9.5, 5), "ES": D(21, 10, 4), "SE": D(25, 12, 6), "NO": D(25, 15, 12)}


def q(x): return x.quantize(C, ROUND_HALF_UP)


def fmt(x, lang, cur=None):
    s = f"{q(x):,.2f}"
    if lang == "de": s = s.replace(",", "\0").replace(".", ",").replace("\0", ".")
    return s + (" " + cur if cur else "")


def fd(d, lang): return d.strftime("%d.%m.%Y") if lang == "de" else f"{d.day} {d.strftime('%b %Y')}"


def norm(s): return re.sub(r"[^a-z0-9]", "", (s or "").lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss"))


LAB = {"f_skip": ("Erfasste Werte", "Captured values"), "gap": ("Vollständigkeit", "Completeness"), "doc": ("Belegart", "Document type"), "supplier": ("Lieferant: Name und Anschrift", "Supplier name and address"), "recipient": ("Rechnungsempfänger: Name und Anschrift", "Recipient name and address"),
       "tax_id": ("Steuernummer / USt-IdNr.", "VAT ID / tax number"), "number": ("Rechnungsnummer", "Invoice number"), "date": ("Rechnungsdatum", "Invoice date"), "service": ("Leistungsdatum / Zeitraum", "Date of supply / period"),
       "goods": ("Leistungsbeschreibung", "Description of goods / services"), "items": ("Positionen", "Line items"), "rate": ("Steuersatz", "VAT rate"), "vat": ("Umsatzsteuerbetrag", "VAT amount"), "gross": ("Netto + USt = Brutto", "Net + VAT = gross"),
       "vat_case": ("Steuerliche Behandlung", "VAT treatment"), "iban": ("IBAN", "IBAN"), "iban_known": ("IBAN gegen Stammdaten", "IBAN against master data"), "bank_change": ("Hinweis auf geänderte Bankdaten", "Notice of changed bank details"),
       "due": ("Fälligkeit", "Due date"), "limit": ("Betragsgrenze", "Amount limit"), "format": ("E-Rechnungs-Format", "E-invoice format"), "xml": ("E-Rechnung: XML gegen PDF", "E-invoice: XML against PDF"), "skonto": ("Skonto im PDF", "Cash discount in the PDF"), "own": ("Empfänger gegen Mandant", "Recipient against client"),
       "f_supplier": ("Lieferant", "Supplier"), "f_vat_id": ("USt-IdNr.", "VAT ID"), "f_number": ("Rechnungsnummer", "Invoice number"), "f_date": ("Rechnungsdatum", "Invoice date"), "f_service_date": ("Leistungsdatum", "Date of supply"),
       "f_net": ("Netto", "Net"), "f_vat": ("USt-Betrag", "VAT amount"), "f_gross": ("Brutto", "Gross"), "f_iban": ("IBAN", "IBAN"), "f_due": ("Fälligkeit", "Due date"), "f_currency": ("Währung", "Currency")}
REF = {"doc": ("§ 14 Abs. 1", "Art. 218"), "supplier": ("§ 14 Abs. 4 Nr. 1", "Art. 226 (5)"), "recipient": ("§ 14 Abs. 4 Nr. 1", "Art. 226 (5)"), "tax_id": ("§ 14 Abs. 4 Nr. 2", "Art. 226 (3)"), "date": ("§ 14 Abs. 4 Nr. 3", "Art. 226 (1)"),
       "number": ("§ 14 Abs. 4 Nr. 4", "Art. 226 (2)"), "goods": ("§ 14 Abs. 4 Nr. 5", "Art. 226 (6)"), "service": ("§ 14 Abs. 4 Nr. 6", "Art. 226 (7)"), "rate": ("§ 14 Abs. 4 Nr. 8", "Art. 226 (9)"), "vat": ("§ 14 Abs. 4 Nr. 8", "Art. 226 (10)"),
       "gross": ("§ 14 Abs. 4 Nr. 7", "Art. 226 (8)"), "vat_case": ("§ 14 Abs. 4 Nr. 8", "Art. 226 (11)")}
DOCN = {"invoice": ("Rechnung", "Invoice"), "credit_note": ("Gutschrift / Storno", "Credit note"), "quote": ("Angebot", "Quote"), "proforma": ("Proforma / Auftragsbestätigung", "Pro forma / order confirmation"), "reminder": ("Mahnung", "Payment reminder"), "delivery_note": ("Lieferschein", "Delivery note"), "other": ("Sonstiges", "Other")}
CASEN = {"taxed": ("mit Umsatzsteuer", "VAT charged"), "small_business": ("Kleinunternehmer (§ 19 UStG)", "small-business scheme"), "reverse_charge": ("Reverse Charge (§ 13b UStG)", "reverse charge"), "intra_eu_or_export": ("innergemeinschaftlich / Ausfuhr", "intra-EU supply / export"),
         "other_exemption": ("andere Steuerbefreiung", "other exemption"), "no_reason": ("ohne Begründung steuerfrei", "no VAT, no reason given")}


class Report:
    def __init__(self, lang, regime): self.lang, self.i, self.regime, self.rows = lang, 0 if lang == "de" else 1, regime, []

    def add(self, key, status, value, de, en, source="rule", p=None, act=None, sup=None):
        ref = REF.get(key)
        self.rows.append({"key": key, "label": LAB[key][self.i], "status": status, "value": value, "message": (de, en)[self.i], "source": source, "p": None if p is None else round(p, 3),
                          "ref": None if not ref else (ref[0] + " UStG" if self.regime == "DE" else ref[1] + (" MwStSystRL" if self.lang == "de" else " VAT Directive")),
                          "action": act[self.i] if act else None, "ask": sup[self.i] if sup else None})


def evaluate(f, sem, lang="de", profile=None, xml=None, extracted=None, visible=None, today=None, ocr=False, gap=None, skipped=(), form=None):
    profile, today, i = profile or {}, today or date.today(), 0 if lang == "de" else 1
    own_ids = [v for v, _, c in f["vat_ids"] if not c]
    lands = {v[:2] for v in own_ids} or ({"DE"} if f["tax_no"] else {x[:2] for x in f["ibans"]})
    regime = "DE" if "DE" in lands and not (lands - {"DE"}) or not lands and lang == "de" else "EU"
    R, cur = Report(lang, regime), f["currency"] or "EUR"
    m = lambda x: fmt(x, lang, cur)
    P = lambda k: sem.get(k, {}).get("p")
    vc = sem.get("vat_case") or {}
    case = vc.get("choice") if (vc.get("p") or 0) >= .5 else None
    kein = regime == "DE" and (f.get("says_19") or case == "small_business") and not f["taxes"]  # § 34a UStDV: own, shorter list
    # § 33 UStDV does not apply to reverse charge, intra-Community supplies and distance sales
    small = regime == "DE" and f["gross"] is not None and abs(f["gross"]) <= 250 and not f.get("no_33") and not (P("distance") or 0) >= .5 and case not in ("reverse_charge", "intra_eu_or_export")
    KU = ("Bei Rechnungen von Kleinunternehmern nicht vorgeschrieben (§ 34a UStDV).", "Not required on invoices of small businesses (§ 34a UStDV).")
    offline = not any(k in sem for k in ("supplier_id", "service_date", "doc_type"))

    def model_row(key, k, ok, bad, unsure, act, sup, relaxed=False, value=None, why=("Bei Kleinbetragsrechnungen bis 250 € nicht erforderlich (§ 33 UStDV).", "Not required for small-amount invoices up to €250 (§ 33 UStDV).")):
        p = P(k)
        if p is None: R.add(key, "warn", value, "Die KI-Prüfung war gerade nicht erreichbar. Bitte diesen Punkt selbst ansehen.", "The AI check was not reachable just now. Please look at this point yourself.", "model"); return
        if p >= HI: R.add(key, "ok", value, *ok, "model", p)
        elif relaxed: R.add(key, "info", value, *why, "model", p)
        elif p <= LO: R.add(key, "fail", value, *bad, "model", p, act, sup)
        else: R.add(key, "warn", value, *unsure, "model", p, act, sup)

    # ---- document type
    d = sem.get("doc_type")
    if d:
        n = DOCN[d["choice"]][i]
        if d["choice"] == "invoice": R.add("doc", "ok" if d["p"] >= .5 else "warn", n, "Als Rechnung erkannt.", "Recognised as an invoice.", "model", d["p"])
        elif d["choice"] == "credit_note": R.add("doc", "warn", n, "Gutschrift oder Storno: mit umgekehrtem Vorzeichen buchen.", "Credit note or cancellation: post with the opposite sign.", "model", d["p"])
        else: R.add("doc", "fail" if d["p"] >= .6 else "warn", n, "Das ist wahrscheinlich keine Rechnung. Nicht buchen und nicht bezahlen.", "This is probably not an invoice. Do not post or pay it.", "model", d["p"], ("Originalrechnung anfordern.", "Request the actual invoice."), ("die Originalrechnung (uns liegt nur ein anderes Dokument vor)", "the actual invoice (we only received a different document)"))
    # ---- mandatory content
    model_row("supplier", "supplier_id", ("Name und vollständige Anschrift vorhanden.", "Name and full postal address are present."), ("Name oder Anschrift des Lieferanten ist unvollständig.", "The supplier's name or address is incomplete."),
              ("Name oder Anschrift des Lieferanten wirkt unvollständig.", "The supplier's name or address looks incomplete."), ("Berichtigte Rechnung anfordern.", "Request a corrected invoice."), ("Ihren vollständigen Namen mit Anschrift", "your full name and postal address"))
    model_row("recipient", "recipient_id", ("Name und vollständige Anschrift vorhanden.", "Name and full postal address are present."), ("Der Empfänger ist nicht mit vollständigem Namen und Anschrift angegeben.", "The recipient is not stated with full name and address."),
              ("Name oder Anschrift des Empfängers wirkt unvollständig.", "The recipient's name or address looks incomplete."), ("Berichtigte Rechnung anfordern, sonst ist der Vorsteuerabzug gefährdet.", "Request a corrected invoice; input VAT deduction is at risk otherwise."), ("unseren vollständigen Firmennamen mit Anschrift", "our full company name and postal address"), small)
    ids, bad = own_ids, [v for v, ok, _ in f["vat_ids"] if ok is False]
    if bad: R.add("tax_id", "fail", ", ".join(bad), "Die Prüfziffer der USt-IdNr. stimmt nicht. Die Nummer ist falsch geschrieben oder existiert nicht.", "The VAT ID fails its check digit. It is mistyped or does not exist.", act=("USt-IdNr. beim Lieferanten klären und über VIES bestätigen.", "Clarify the VAT ID with the supplier and confirm it in VIES."), sup=("Ihre korrekte USt-IdNr. (die angegebene Nummer ist ungültig)", "your correct VAT ID (the number shown is invalid)"))
    elif ids or f["tax_no"]: R.add("tax_id", "ok", ", ".join(ids) or f["tax_no"], "Vorhanden" + (", Prüfziffer stimmt." if any(ok for _, ok, _ in f["vat_ids"]) else "."), "Present" + (", check digit is correct." if any(ok for _, ok, _ in f["vat_ids"]) else "."))
    elif small: R.add("tax_id", "info", None, "Bei Kleinbetragsrechnungen bis 250 € nicht erforderlich (§ 33 UStDV).", "Not required for small-amount invoices up to €250 (§ 33 UStDV).")
    elif (P("tax_id") or 0) >= HI: R.add("tax_id", "ok", None, "Vorhanden.", "Present.", "model", P("tax_id"))
    elif P("tax_id") is not None and P("tax_id") > LO: R.add("tax_id", "warn", None, "Steuernummer oder USt-IdNr. nicht eindeutig erkennbar.", "VAT ID or tax number not clearly recognisable.", "model", P("tax_id"), ("Auf dem Beleg nachsehen.", "Look at the document."))
    else: R.add("tax_id", "fail", None, "Weder Steuernummer noch USt-IdNr. gefunden.", "No VAT ID or tax number found.", act=("Berichtigte Rechnung anfordern.", "Request a corrected invoice."), sup=("Ihre Steuernummer oder USt-IdNr.", "your VAT ID or tax number"))
    if f["number"]: R.add("number", "ok", f["number"], "Gefunden.", "Found.")
    elif small: R.add("number", "info", None, "Bei Kleinbetragsrechnungen bis 250 € nicht erforderlich (§ 33 UStDV).", "Not required for small-amount invoices up to €250 (§ 33 UStDV).")
    elif kein: R.add("number", "info", None, *KU)
    elif (P("number") or 0) >= HI: R.add("number", "ok", None, "Vorhanden.", "Present.", "model", P("number"))
    elif P("number") is not None and P("number") > LO: R.add("number", "warn", None, "Rechnungsnummer nicht eindeutig erkennbar.", "Invoice number not clearly recognisable.", "model", P("number"), ("Auf dem Beleg nachsehen.", "Look at the document."))
    else: R.add("number", "fail", None, "Keine Rechnungsnummer gefunden.", "No invoice number found.", act=("Berichtigte Rechnung anfordern.", "Request a corrected invoice."), sup=("eine fortlaufende Rechnungsnummer", "a sequential invoice number"))
    if f["bad_date"] and not f["date"]: R.add("date", "fail", None, "Das Rechnungsdatum ist kein gültiges Kalenderdatum.", "The invoice date is not a valid calendar date.", act=("Datum klären.", "Clarify the date."), sup=("ein gültiges Rechnungsdatum", "a valid invoice date"))
    elif not f["date"] and (P("date") or 0) >= HI: R.add("date", "ok", None, "Vorhanden.", "Present.", "model", P("date"))
    elif not f["date"]: R.add("date", "fail", None, "Kein Rechnungsdatum gefunden.", "No invoice date found.", act=("Berichtigte Rechnung anfordern.", "Request a corrected invoice."), sup=("das Ausstellungsdatum", "the invoice date"))
    elif f["date"] > today + timedelta(days=1): R.add("date", "fail", fd(f["date"], lang), "Das Rechnungsdatum liegt in der Zukunft.", "The invoice date is in the future.", act=("Datum klären, Buchungsperiode prüfen.", "Clarify the date and check the posting period."), sup=("das korrekte Rechnungsdatum (angegeben ist ein Datum in der Zukunft)", "the correct invoice date (the date shown is in the future)"))
    elif f["date"] < today - timedelta(days=400): R.add("date", "warn", fd(f["date"], lang), "Die Rechnung ist älter als 13 Monate. Schon gebucht?", "The invoice is more than 13 months old. Already posted?", act=("Auf doppelte Erfassung prüfen.", "Check for a duplicate."))
    else: R.add("date", "ok", fd(f["date"], lang), "Gültiges, plausibles Datum.", "Valid and plausible date.")
    ps, sv = P("service_date"), f["service"]
    svv = (fd(sv, lang) + (" – " + fd(f["service_end"], lang) if f.get("service_end") and f["service_end"] != sv else "")) if sv else f.get("service_month") or ((("= Rechnungsdatum", "= invoice date")[i]) if f["service_same"] else None)
    if sv and f["date"] and sv > f["date"] + timedelta(days=62): R.add("service", "warn", svv, "Die Leistung liegt deutlich nach dem Rechnungsdatum. Vorauszahlung oder Tippfehler?", "The supply is dated well after the invoice. Prepayment or typo?", "both" if ps is not None else "rule", ps, ("Leistungsdatum klären.", "Clarify the date of supply."))
    elif svv and (ps is None or ps > LO): R.add("service", "ok", svv, "Leistungsdatum oder Zeitraum ist angegeben.", "Date or period of supply is stated.", "both" if ps is not None else "rule", ps)
    else: model_row("service", "service_date", ("Leistungsdatum oder Zeitraum ist angegeben.", "Date or period of supply is stated."), ("Kein Leistungsdatum und kein Leistungszeitraum angegeben.", "No date or period of supply is stated."),
                    ("Unklar, ob ein Leistungsdatum angegeben ist.", "Unclear whether a date of supply is stated."), ("Fehlende Angabe ergänzen lassen. Es ist Pflicht, auch wenn es dem Rechnungsdatum entspricht.", "Have it added. It is mandatory even if it equals the invoice date."), ("das Leistungsdatum oder den Leistungszeitraum", "the date or period of supply"), small or kein, svv, **({"why": KU} if kein else {}))
    model_row("goods", "goods", ("Art und Umfang der Leistung sind konkret beschrieben.", "Type and scope of the supply are described concretely."), ("Die Leistung ist zu allgemein beschrieben.", "The description of the supply is too generic."),
              ("Die Leistungsbeschreibung ist recht knapp.", "The description of the supply is rather thin."), ("Genauere Beschreibung mit Menge oder Umfang anfordern.", "Ask for a description with quantity or scope."), ("eine konkrete Leistungsbeschreibung mit Menge oder Umfang", "a concrete description with quantity or scope"))
    # ---- arithmetic
    it = f.get("items")
    if it and it["bad"]:
        b = it["bad"][0]; exp = min((q(x * b["price"] + b.get("adj", 0)) for x in b["qs"]), key=lambda v: abs(v - b["total"]))
        R.add("items", "fail", b["desc"], f"Menge × Einzelpreis ergibt {m(exp)}, ausgewiesen sind {m(b['total'])}.", f"Quantity × unit price is {m(exp)}, but {m(b['total'])} is shown.", act=("Position klären, Differenz " + m(abs(exp - b["total"])) + ".", "Clarify the line, difference " + m(abs(exp - b["total"])) + "."), sup=(f"eine Korrektur der Position „{b['desc'][:40]}“ (Menge × Einzelpreis stimmt nicht)", f"a correction of the line “{b['desc'][:40]}” (quantity × unit price does not match)"))
    elif it and it["ok"] and it["sum"] is not None and f["net"] is not None:
        diff, tol, ex = f["net"] - it["sum"], Decimal("0.02") * max(1, it["ok"]), it.get("extra") or []
        fits = abs(diff) <= tol or f["gross"] is not None and abs(it["sum"] - f["gross"]) <= tol
        cover = bool(ex) and (abs(sum(ex) - diff) <= tol or f["gross"] is not None and abs(it["sum"] + sum(ex) - f["gross"]) <= tol)
        n = it["ok"]
        if fits or cover: R.add("items", "ok", m(it["sum"] + (0 if fits else sum(ex))), f"{n} Positionen nachgerechnet, Summe stimmt.", f"{n} line items recalculated, the sum is correct.")
        elif ex or f.get("deposit"): R.add("items", "info", m(it["sum"]), f"{n} Positionen einzeln nachgerechnet. Die Zwischensumme enthält weitere Posten und wurde nicht abgeglichen.", f"{n} line items recalculated one by one. The subtotal contains further entries and was not reconciled.")
        else: R.add("items", "fail", m(it["sum"]), f"Die Positionen ergeben {m(it['sum'])}, als Netto stehen {m(f['net'])} auf der Rechnung. Differenz {m(abs(diff))}.", f"The line items add up to {m(it['sum'])}, but the invoice shows {m(f['net'])} net. Difference {m(abs(diff))}.", act=("Fehlende oder doppelte Position klären.", "Clarify the missing or duplicate line."), sup=(f"eine Zwischensumme, die zu den Positionen passt (Summe der Positionen {m(it['sum'])}, ausgewiesen {m(f['net'])})", f"a subtotal that matches the line items (items {m(it['sum'])}, shown {m(f['net'])})"))
    taxes, net, gross, case = [t for t in f["taxes"] if t["tax"] is not None], f["net"], f["gross"], sem.get("vat_case", {}).get("choice")
    totalvat = sum((t["tax"] for t in taxes), Decimal(0)) if taxes else f["vat_total"]
    known_rates = set().union(*(RATES.get(c) or SOFT.get(c, set()) for c in lands)) if lands else RATES["DE"]
    hard = not lands or bool(lands & set(RATES))
    if taxes:
        odd = [t for t in taxes if known_rates and t["rate"] not in known_rates]
        rates = ", ".join(f"{t['rate'].normalize():f}".replace(".", "," if lang == "de" else ".") + " %" for t in taxes)
        old = regime == "DE" and any(t["rate"] in (16, 5) for t in taxes)
        if odd: R.add("rate", "fail" if hard else "warn", rates, "Diesen Umsatzsteuersatz gibt es im Land des Lieferanten nicht.", "This VAT rate does not exist in the supplier's country.", act=("Steuersatz klären.", "Clarify the VAT rate."), sup=("den korrekten Umsatzsteuersatz", "the correct VAT rate"))
        elif old: R.add("rate", "warn", rates, "16 % und 5 % galten nur im zweiten Halbjahr 2020.", "16% and 5% only applied in the second half of 2020.", act=("Leistungszeitraum prüfen.", "Check the period of supply."))
        else: R.add("rate", "ok", rates, "Gültiger Steuersatz.", "Valid VAT rate.")
        wrong = None
        for t in taxes:
            base = t["base"] if t["base"] is not None else net if len(taxes) == 1 else None
            if base is None and gross is not None and len(taxes) == 1: base = gross - t["tax"]
            if base is None: continue
            exp = q(base * t["rate"] / 100)
            if abs(exp - t["tax"]) > Decimal("0.02") + Decimal("0.005") * max(0, (it or {}).get("rows", 0)): wrong = (t, base, exp); break
        rp = lambda t: f"{t['rate'].normalize():f}".replace(".", "," if lang == "de" else ".")
        if wrong:
            t, base, exp = wrong
            R.add("vat", "fail", m(t["tax"]), f"{rp(t)} % von {m(base)} sind {m(exp)}. Ausgewiesen sind {m(t['tax'])}, also {m(abs(t['tax'] - exp))} zu {'viel' if t['tax'] > exp else 'wenig'}.", f"{rp(t)}% of {m(base)} is {m(exp)}. The invoice shows {m(t['tax'])}, which is {m(abs(t['tax'] - exp))} too {'much' if t['tax'] > exp else 'little'}.",
                  act=("Berichtigte Rechnung anfordern. Zu viel ausgewiesene Steuer ist nicht als Vorsteuer abziehbar.", "Request a corrected invoice. Overstated VAT is not deductible as input VAT."), sup=(f"den korrekten Umsatzsteuerbetrag (rechnerisch {m(exp)} statt {m(t['tax'])})", f"the correct VAT amount (calculated {m(exp)} instead of {m(t['tax'])})"))
        else: R.add("vat", "ok", m(totalvat), "Steuerbetrag nachgerechnet, stimmt.", "VAT amount recalculated and correct.")
    elif xml and totalvat == 0 and any((t["cat"] or "S") != "S" for t in xml["taxes"]):
        why = next((t["reason"] for t in xml["taxes"] if t["reason"]), None)
        R.add("vat", "ok", m(totalvat), "Keine Umsatzsteuer berechnet" + (f": {why[:160]}" if why else ", die XML nennt dafür eine steuerfreie Kategorie."), "No VAT charged" + (f": {why[:160]}" if why else ", the XML names an exempt category for this."))
    elif totalvat is not None and net:
        pct = totalvat / net * 100
        near = next((r for r in (known_rates or RATES["DE"]) if r and abs(q(net * r / 100) - totalvat) <= Decimal("0.03")), None)
        R.add("rate", "warn", None, f"Steuerbetrag ohne Steuersatz. Rechnerisch {fmt(pct, lang)} %.", f"VAT amount without a rate. Calculated {fmt(pct, lang)}%.", act=("Steuersatz muss auf der Rechnung stehen.", "The rate must be stated on the invoice."), sup=("den Umsatzsteuersatz", "the VAT rate"))
        R.add("vat", "ok" if near else "warn", m(totalvat), "Betrag passt zu einem gültigen Satz." if near else "Betrag passt zu keinem üblichen Steuersatz.", "The amount matches a valid rate." if near else "The amount does not match a usual VAT rate.")
    if net is not None and gross is not None and totalvat is not None:
        diff = q(net + totalvat - gross)
        if abs(diff) <= Decimal("0.02"): R.add("gross", "ok", m(gross), f"{m(net)} + {m(totalvat)} stimmt.", f"{m(net)} + {m(totalvat)} adds up.")
        else: R.add("gross", "fail", m(gross), f"{m(net)} + {m(totalvat)} ergibt {m(net + totalvat)}, nicht {m(gross)}.", f"{m(net)} + {m(totalvat)} is {m(net + totalvat)}, not {m(gross)}.", act=("Nicht bezahlen, bevor der Betrag geklärt ist.", "Do not pay before the amount is clarified."), sup=("eine rechnerisch richtige Gesamtsumme", "a total that adds up"))
    elif gross is None and net is None: R.add("gross", "warn", None, "Keine Beträge sicher erkannt.", "No amounts could be read reliably.", act=("Beträge von Hand prüfen.", "Check the amounts by hand."))
    elif taxes and gross is not None: R.add("gross", "ok" if not any(r["key"] == "vat" and r["status"] == "fail" for r in R.rows) else "info", m(gross), "Bruttobetrag mit enthaltener Steuer.", "Gross amount with VAT included.")
    elif gross is not None and (case and case != "taxed" or not case): R.add("gross", "info", m(gross), "Betrag ohne ausgewiesene Umsatzsteuer.", "Amount without VAT shown.")
    elif gross is None: R.add("gross", "warn", m(net), "Kein Bruttobetrag erkannt.", "No gross amount found.", act=("Gesamtbetrag von Hand prüfen.", "Check the total by hand."))
    # ---- VAT treatment
    claims = "small_business" if f.get("says_19") else "reverse_charge" if f.get("says_13b") else None
    if claims and not totalvat and case in (None, "no_reason"): sem = {**sem, "vat_case": {"choice": claims, "p": None}}; case = claims
    if claims and totalvat and case in (None, "taxed"): sem = {**sem, "vat_case": {"choice": claims, "p": None}}; case = claims
    if case:
        p, n, has = sem["vat_case"]["p"], CASEN[case][i], bool(totalvat)
        if case == "no_reason" and not has: R.add("vat_case", "fail" if p >= .5 else "warn", n, "Keine Umsatzsteuer und kein Hinweis auf eine Steuerbefreiung.", "No VAT and no reference to an exemption.", "model", p, ("Steuersatz oder Befreiungsgrund ergänzen lassen.", "Have the rate or the exemption reason added."), ("den Umsatzsteuersatz oder den Grund der Steuerbefreiung", "the VAT rate or the reason for the exemption"))
        elif case in ("small_business", "reverse_charge") and has: R.add("vat_case", "fail", n, "Der Text nennt eine Steuerbefreiung, trotzdem ist Umsatzsteuer ausgewiesen.", "The text claims an exemption, yet VAT is charged.", "rule" if p is None else "both", p, ("Nicht buchen. Die ausgewiesene Steuer ist so nicht als Vorsteuer abziehbar.", "Do not post. VAT shown like this is not deductible."), ("eine Rechnung, bei der Steuerbefreiung und Steuerausweis zusammenpassen", "an invoice in which the exemption and the VAT shown are consistent"))
        elif case == "taxed" and not has: R.add("vat_case", "info", n, "Umsatzsteuer erwähnt, Betrag nicht sicher gelesen.", "VAT is mentioned, the amount could not be read reliably.", "both", p)
        elif case == "reverse_charge": R.add("vat_case", "info", n, "Steuer schuldet der Empfänger: mit passendem Steuerschlüssel buchen.", "The recipient owes the VAT: post with the matching tax code.", "model", p)
        elif case != "no_reason": R.add("vat_case", "ok", n, "Passt zum Steuerausweis.", "Consistent with the VAT shown.", "both", p)
    # ---- payment risk
    ib, known = f["ibans"], None
    badib = [x for x in ib if not iban_ok(x)]
    pretty = lambda x: " ".join(x[k:k + 4] for k in range(0, len(x), 4))
    if badib: R.add("iban", "fail", pretty(badib[0]), "Die IBAN ist ungültig (Prüfsumme oder Länge).", "The IBAN is invalid (checksum or length).", act=("Nicht überweisen. Bankdaten über eine bekannte Telefonnummer klären.", "Do not pay. Clarify the bank details via a phone number you already know."), sup=("Ihre korrekte Bankverbindung (die IBAN ist ungültig)", "your correct bank details (the IBAN is invalid)"))
    elif len(ib) == 0: R.add("iban", "info", None, "Keine IBAN auf dem Beleg.", "No IBAN on the document.")
    else:
        de_sup = lands == {"DE"} and (own_ids or f["tax_no"])
        if de_sup and not any(x.startswith("DE") for x in ib): R.add("iban", "warn", pretty(ib[0]), "Deutscher Lieferant, aber ausländisches Konto.", "German supplier but a foreign bank account.", act=("Bankdaten über bekannten Kontakt bestätigen.", "Confirm the bank details via a known contact."))
        else: R.add("iban", "ok", ", ".join(pretty(x) for x in ib[:3]), "Prüfsumme stimmt.", "Checksum is correct.")
    sup_name = (xml or {}).get("seller", {}).get("name") if xml else None
    head = norm("\n".join((visible or "").splitlines()))
    for s in (profile.get("suppliers") or [])[:2000]:
        if s.get("iban") and s.get("name") and len(norm(s["name"])) >= 3 and (norm(s["name"]) in head or sup_name and norm(s["name"]) in norm(sup_name)): known = s; break
    want = re.sub(r"\s", "", (known or {}).get("iban") or profile.get("known_iban") or "").upper()
    if want and not ib: R.add("iban_known", "info", pretty(want), "Nicht verglichen: Auf dem Beleg wurde keine IBAN gelesen.", "Not compared: no IBAN was read on the document.")
    if want and ib:
        if want in ib: R.add("iban_known", "ok", pretty(want), "Entspricht der hinterlegten Bankverbindung.", "Matches the stored bank details.")
        else: R.add("iban_known", "fail", pretty(ib[0]), f"Weicht von der hinterlegten IBAN {pretty(want)} ab.", f"Differs from the stored IBAN {pretty(want)}.", act=("Zahlung stoppen. Änderung telefonisch über eine bekannte Nummer bestätigen lassen.", "Stop the payment. Have the change confirmed by phone via a number you already know."), sup=("eine Bestätigung Ihrer Bankverbindung", "confirmation of your bank details"))
    pb, ph = P("bank_change"), P("holder_differs")
    if pb is not None and pb >= HI: R.add("bank_change", "fail", None, "Der Text kündigt eine neue oder geänderte Bankverbindung an. Das ist ein typisches Muster bei Rechnungsbetrug.", "The text announces new or changed bank details. This is a typical invoice-fraud pattern.", "model", pb, ("Zahlung stoppen und telefonisch über eine bekannte Nummer rückfragen, nicht über Kontaktdaten auf der Rechnung.", "Stop the payment and call back on a number you already know, not one from the invoice."))
    elif ph is not None and ph >= HI and ib: R.add("bank_change", "warn", None, "Der Kontoinhaber scheint nicht der Rechnungssteller zu sein (Factoring oder Betrug?).", "The account holder does not seem to be the issuer (factoring or fraud?).", "model", ph, ("Zahlungsempfänger bestätigen lassen.", "Have the payee confirmed."))
    elif pb is not None and pb >= .5: R.add("bank_change", "warn", None, "Möglicher Hinweis auf eine geänderte Bankverbindung.", "Possible notice of changed bank details.", "model", pb, ("Rechnungstext ansehen und die Bankdaten mit den Stammdaten vergleichen.", "Read the invoice text and compare the bank details with your records."))
    elif pb is not None: R.add("bank_change", "ok", None, "Kein Hinweis auf geänderte Bankdaten.", "No notice of changed bank details.", "model", 1 - pb)
    if f["due"] and f["date"]:
        if f["due"] < f["date"]: R.add("due", "warn", fd(f["due"], lang), "Fälligkeit liegt vor dem Rechnungsdatum.", "The due date is before the invoice date.", act=("Datum klären.", "Clarify the date."))
        else: R.add("due", "ok", fd(f["due"], lang), f"{(f['due'] - f['date']).days} Tage nach Rechnungsdatum.", f"{(f['due'] - f['date']).days} days after the invoice date.")
    # ---- client profile
    own = profile.get("recipient")
    if own and len(norm(own)) >= 3:
        if norm(own) in head: R.add("own", "ok", own, "Rechnung ist auf diesen Mandanten ausgestellt.", "The invoice is addressed to this client.")
        else: R.add("own", "fail" if not small else "info", own, "Der Mandantenname steht nicht auf der Rechnung.", "The client's name is not on the invoice.", act=("Falscher Mandant oder falscher Empfänger?", "Wrong client or wrong recipient?"), sup=("unseren korrekten Firmennamen als Empfänger", "our correct company name as recipient"))
    try: lim = Decimal(str(profile.get("max_amount") or 0))
    except Exception: lim = Decimal(0)
    if lim > 0 and gross is not None and gross > lim: R.add("limit", "warn", m(gross), f"Über Ihrer Freigabegrenze von {m(lim)}.", f"Above your approval limit of {m(lim)}.", act=("Zweite Freigabe einholen.", "Get a second approval."))
    # ---- hybrid e-invoice: XML is legally leading, PDF is what people read
    if xml and visible is not None and xml.get("_hybrid"):
        res, lab = hybrid.compare(xml, xml["_visible"], xml.get("_text") or ""), {"number": LAB["number"][i], "gross": LAB["f_gross"][i], "net": LAB["f_net"][i], "payable": ("Zahlbetrag", "Amount due")[i], "iban": "IBAN"}
        show = lambda k, v: "–" if v is None else m(v) if k in ("gross", "net", "payable") else pretty(v) if k == "iban" else str(v)
        part = lambda st: "; ".join(f"{lab[k]}: XML {show(k, a)} / PDF {show(k, b)}" for k, (t, a, b) in res.items() if t == st)
        same, seen = (", ".join(lab[k] for k, (t, _, _) in res.items() if t == st) for st in ("same", "seen"))
        ask = ("eine E-Rechnung, in der XML und PDF übereinstimmen", "an e-invoice in which XML and PDF match")
        pct = lambda p: f"{(p * 100).normalize():f}".replace(".", "," if lang == "de" else ".")
        if "terms" in res:       # never silent about how a cash discount was read
            done, left = [t for t in res["terms"][2] if t[1] is not None], [m(t[0]) for t in res["terms"][2] if t[1] is None]
            R.add("skonto", "info", None, " ".join(filter(None, (done and "Gerechnet mit " + "; ".join(f"{pct(p)} % auf {m(b)}: {m(w)} passt" for w, p, b in done) + ".", left and f"Ohne erkannten Satz, daher nicht nachgerechnet: {', '.join(left)}.", not done and not left and "Das PDF nennt ein Skonto. Ein Betrag dazu wurde nicht nachgerechnet.", "Bitte kurz mit den Zahlungsbedingungen im PDF vergleichen."))),
                  " ".join(filter(None, (done and "Calculated with " + "; ".join(f"{pct(p)}% of {m(b)}: {m(w)} fits" for w, p, b in done) + ".", left and f"No rate recognised, so not recalculated: {', '.join(left)}.", not done and not left and "The PDF mentions a cash discount. No amount for it was recalculated.", "Please compare briefly with the payment terms in the PDF."))))
        if part("diff"): R.add("xml", "fail", None, "XML und sichtbares PDF widersprechen sich. " + part("diff"), "The XML and the visible PDF contradict each other. " + part("diff"), act=("Nicht buchen. Beim Lieferanten klären, welche Fassung gilt.", "Do not post. Clarify with the supplier which version is right."), sup=ask)
        elif "skonto" in res and not part("open"):
            w, p, b, save, pay = res["skonto"][2]; act = ("Skontobetrag vor der Zahlung klären.", "Clarify the discount before you pay.")
            if p is None: R.add("xml", "warn", None, f"Eine Skontoangabe im PDF ließ sich nicht sicher nachrechnen: {m(w)}.", f"A cash discount in the PDF could not be recalculated with certainty: {m(w)}.", act=("Satz, Grundbetrag und Betrag vor der Zahlung selbst vergleichen.", "Compare rate, base and amount yourself before you pay."))
            else:
                rate = pct(p)
                R.add("xml", "warn", None, f"Das Skonto im PDF passt nicht: Dort steht {m(w)}. {rate} % von {m(b)} sind {m(save)}, zu zahlen wären {m(pay)}.", f"The cash discount in the PDF does not fit: it says {m(w)}. {rate}% of {m(b)} is {m(save)}, leaving {m(pay)} to pay.", act=act)
        elif part("open"): R.add("xml", "warn", None, "Die Übereinstimmung von XML und PDF ist nicht gesichert. " + part("open"), "A match between XML and PDF is not established. " + part("open"), act=("Diese Angabe in PDF und XML selbst vergleichen.", "Compare this detail in PDF and XML yourself."))
        elif same or seen:
            gone = ", ".join(lab[k] for k in ("number", "gross") if k in res and res[k][0] is None)
            more = ", ".join(m(x) for x in res.get("extra", (0, 0, []))[2])
            R.add("xml", "ok" if same else "info", xml["format"], " ".join(filter(None, (same and f"Im PDF unter gleicher Bezeichnung mit gleichem Wert wie in der XML gefunden: {same}.", seen and f"Auch im PDF gefunden, dort aber nicht eindeutig bezeichnet: {seen}.", gone and f"Im PDF nicht gefunden: {gone}.", more and f"Das PDF nennt außerdem Beträge, die nicht in der XML stehen: {more}. Bitte ansehen."))),
                                 " ".join(filter(None, (same and f"Found in the PDF under the same name with the same value as in the XML: {same}.", seen and f"Also found in the PDF, but not clearly named there: {seen}.", gone and f"Not found in the PDF: {gone}.", more and f"The PDF also names amounts that are not in the XML: {more}. Please have a look."))))
        else: R.add("xml", "info", xml["format"], "Im sichtbaren PDF waren keine vergleichbaren Angaben lesbar.", "The visible PDF showed no comparable details.")
    if form: _format(R, form)
    # ---- second check of values captured by another tool
    if extracted: _captured(R, f, sem, extracted, lang, i)
    if skipped: R.add("f_skip", "info" if extracted else "warn", ", ".join(skipped), "Diese erfassten Werte wurden nicht mit der Rechnung verglichen.", "These captured values were not compared with the invoice.", act=("Feldnamen wie number, date, net, vat, gross, iban oder due verwenden.", "Use field names such as number, date, net, vat, gross, iban or due."))
    if d and d["choice"] not in ("invoice", "credit_note") and d["p"] >= .6: R.rows = [r for r in R.rows if r["key"] in ("doc", "iban", "iban_known", "bank_change", "own", "limit", "format") or r["status"] in ("ok", "info") or r["key"].startswith("f_")]
    if gap == "model": R.add("gap", "warn", None, "Ein Teil der KI-Prüfung war gerade nicht erreichbar.", "Part of the AI check was not reachable just now.", act=("Bitte noch einmal prüfen.", "Please check again."))
    elif gap: R.add("gap", "warn", None, "Der Beleg konnte nicht vollständig geprüft werden. Das Ergebnis gilt nur für den gelesenen Teil.", "The document could not be checked completely. The result only covers the part that was read.", act=("Nur die Rechnungsseiten hochladen oder den Rest von Hand prüfen.", "Upload the invoice pages only or check the rest by hand."))
    if ocr:  # a misread digit must not look like a mistake of the supplier
        for r in R.rows:
            if r["status"] in ("fail", "warn") and r["source"] == "rule":
                r["message"] += (" Vom Scan gelesen, bitte am Original prüfen.", " Read from a scan, please check against the original.")[i]
                if r["key"] in ("items", "net", "vat", "gross", "iban", "vat_id", "date", "rate"): r["status"] = "warn"
    fails, warns = sum(r["status"] == "fail" for r in R.rows), sum(r["status"] == "warn" for r in R.rows)
    verdict = "block" if fails else "review" if warns else "clean"
    order = {"fail": 0, "warn": 1, "ok": 2, "info": 3}
    R.rows.sort(key=lambda r: order[r["status"]])
    asks = [r["ask"] for r in R.rows if r["ask"] and r["status"] in ("fail", "warn")]
    return {"verdict": verdict, "fails": fails, "warns": warns, "findings": R.rows, "asks": asks, "model_ok": not offline and gap != "model", "regime": regime}


def _format(R, F):
    """Row for the format check. A broken schema means the file is no e-invoice; a broken business rule only has to be looked at."""
    st, n, name = F["state"], F.get("errors", 0), F.get("name")
    core = F.get("scope") == "core"
    if st == "pass":
        w = F["warnings"]
        R.add("format", "ok", name, (("Die Kernregeln der EN 16931 sind erfüllt. Zusatzregeln dieses Profils wurden nicht geprüft." if core else "Die offizielle KoSIT-Prüfung ist bestanden.") + (f" {w} Hinweis{'e' if w > 1 else ''} ohne Folgen für die Annahme." if w else "")),
              (("The core rules of EN 16931 are met. Additional rules of this profile were not checked." if core else "The official KoSIT validation is passed.") + (f" {w} notice{'s' if w > 1 else ''} without effect on acceptance." if w else "")))
    elif st == "fail" and not F["schema"]:
        R.add("format", "fail", name, "Die XML-Datei hält das vorgeschriebene technische Schema nicht ein.", "The XML file does not follow the required technical schema.", act=("Korrigierte E-Rechnung anfordern.", "Request a corrected e-invoice."), sup=("eine E-Rechnung, die das technische Schema einhält", "an e-invoice that follows the technical schema"))
    elif st == "fail":
        codes = ", ".join(i["code"] for i in F["items"] if i["level"] == "error")[:200]
        R.add("format", "warn", name, f"{n} Regel{'n' if n > 1 else ''} der KoSIT-Prüfung verletzt: {codes}.", f"{n} rule{'s' if n > 1 else ''} of the KoSIT validation broken: {codes}.", act=("Ansehen, ob eine Pflichtangabe betroffen ist. Dann eine korrigierte E-Rechnung anfordern.", "See whether a mandatory detail is affected. If so, request a corrected e-invoice."), sup=(f"eine E-Rechnung ohne diese Regelverstöße: {codes}", f"an e-invoice without these rule violations: {codes}"))
    elif st == "notinvoice": R.add("format", "warn", name, "Dieses ZUGFeRD-Profil enthält nicht alle Rechnungsangaben und gilt in Deutschland nicht als E-Rechnung.", "This ZUGFeRD profile does not hold all invoice details and does not count as an e-invoice in Germany.", act=("Rechnung mindestens im Profil BASIC anfordern, wenn eine E-Rechnung nötig ist.", "Request at least the BASIC profile if an e-invoice is required."))
    elif st == "old": R.add("format", "warn", "ZUGFeRD 1.0", "Das PDF enthält Daten nach dem alten Standard ZUGFeRD 1.0. In Deutschland zählt ZUGFeRD erst ab Version 2.0.1 als E-Rechnung.", "The PDF holds data in the old ZUGFeRD 1.0 standard. In Germany ZUGFeRD counts as an e-invoice from version 2.0.1.", act=("Aktuelles Format anfordern, wenn eine E-Rechnung nötig ist.", "Request a current format if an e-invoice is required."))
    elif st == "broken": R.add("format", "fail", None, "Im PDF steckt eine XML-Datei, sie ist aber beschädigt und nicht lesbar.", "The PDF holds an XML file, but it is damaged and cannot be read.", act=("Korrigierte E-Rechnung anfordern.", "Request a corrected e-invoice."), sup=("eine E-Rechnung mit lesbarer XML-Datei", "an e-invoice with a readable XML file"))
    elif st == "nothing": R.add("format", "info", "PDF", "Im PDF stecken keine Rechnungsdaten (XML). Es ist eine sonstige Rechnung, keine E-Rechnung.", "The PDF holds no invoice data (XML), so it is not an e-invoice.")
    elif st == "down": R.add("format", "warn", name, "Die Formatprüfung war gerade nicht erreichbar.", "The format check was not reachable just now.", act=("Bitte in einer Minute noch einmal prüfen.", "Please check again in a minute."))
    else: R.add("format", "info", name, "Für dieses Profil gibt es in der KoSIT-Prüfung keine Regeln. Der Inhalt wurde trotzdem geprüft.", "The KoSIT validation has no rules for this profile. The content was checked all the same.")


def _captured(R, f, sem, extracted, lang, i):
    own = {"number": f["number"], "date": f["date"], "service_date": f["service"], "due": f["due"], "net": f["net"], "gross": f["gross"], "vat": sum((t["tax"] for t in f["taxes"]), Decimal(0)) if f["taxes"] else f["vat_total"]}
    for n, (k, raw) in enumerate(extracted):
        key, p, want, have, same = "f_" + k, sem.get(f"f{n}", {}).get("p"), str(raw), None, None
        try:
            if k in ("net", "gross", "vat"):
                have = own[k]; same = None if have is None else abs(money(want) - have) <= C; have = have is not None and fmt(have, lang)
            elif k in ("date", "service_date", "due"):
                have, d = own[k], dates(want); same = None if not have or not d or not d[0][0] else d[0][0] == have; have = have and fd(have, lang)
            elif k == "number": have = own[k]; same = None if not have else norm(want) == norm(have)
            elif k == "iban": have = f["ibans"][0] if f["ibans"] else None; same = None if not have else re.sub(r"\s", "", want).upper() in f["ibans"]
            elif k == "vat_id": have = f["vat_ids"][0][0] if f["vat_ids"] else None; same = None if not have else norm(want) in [norm(v[0]) for v in f["vat_ids"]]
            elif k == "currency": have = f["currency"]; same = None if not have else {"€": "EUR"}.get(want.strip(), want.strip().upper()) == have
        except Exception: same = None
        src = "both" if same is not None and p is not None else "model" if p is not None else "rule"
        act = ("Wert in der Erfassung korrigieren.", "Correct the captured value.")
        if same is False: R.add(key, "fail", want, f"Erfasst: {want}. Auf der Rechnung steht: {have}.", f"Captured: {want}. The invoice says: {have}.", src, p, act)
        elif same and (p is None or p > LO): R.add(key, "ok", want, "Erfasster Wert stimmt mit der Rechnung überein.", "The captured value matches the invoice.", src, p)
        elif same: R.add(key, "warn", want, "Wert steht auf der Rechnung, gehört aber vielleicht zu einem anderen Feld.", "The value is on the invoice but may belong to another field.", src, p, act)
        elif p is None: R.add(key, "warn", want, "Konnte nicht verglichen werden.", "Could not be compared.", src, p)
        elif p >= HI: R.add(key, "ok", want, "Wird vom Rechnungstext gestützt.", "Supported by the invoice text.", src, p)
        elif p <= LO: R.add(key, "fail", want, "Wird vom Rechnungstext nicht gestützt.", "Not supported by the invoice text.", src, p, act)
        else: R.add(key, "warn", want, "Vom Rechnungstext nicht eindeutig gestützt.", "Not clearly supported by the invoice text.", src, p, act)
