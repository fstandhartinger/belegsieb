"""Turn an uploaded file into plain text plus structured e-invoice fields. Nothing is written to persistent disk."""
import asyncio, os, re, resource, sys
from decimal import Decimal, InvalidOperation
from defusedxml import ElementTree as ET

MAX_BYTES = 8 * 1024 * 1024
MAX_PAGES, OCR_PAGES = 50, 5
_ocr_slot = asyncio.Semaphore(1)


class DocError(Exception):
    def __init__(self, code): super().__init__(code); self.code = code


def _limits():
    resource.setrlimit(resource.RLIMIT_CPU, (25, 25))
    resource.setrlimit(resource.RLIMIT_AS, (900 * 1024 * 1024,) * 2)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


async def _run(args, data, timeout=30, env=None, err=False):
    p = await asyncio.create_subprocess_exec(*args, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                                             stderr=asyncio.subprocess.PIPE if err else asyncio.subprocess.DEVNULL, preexec_fn=_limits,
                                             env={"PATH": os.environ.get("PATH", ""), "LC_ALL": "C.UTF-8", "OMP_THREAD_LIMIT": "1", **(env or {})})
    try:
        out, er = await asyncio.wait_for(p.communicate(data), timeout)
    except asyncio.TimeoutError:
        p.kill(); await p.wait(); raise DocError("timeout")
    return (p.returncode, out, er) if err else (p.returncode, out)


async def ocr_image(data):
    async with _ocr_slot:
        rc, out = await _run(["tesseract", "stdin", "stdout", "-l", "deu+eng", "--psm", "4"], data, 40)
    if rc != 0: raise DocError("unreadable")
    return out.decode("utf-8", "replace")


async def pdf_text(data):
    """-> text of every page"""
    rc, out, er = await _run(["pdfinfo", "-"], data, 15, err=True)
    if rc != 0: raise DocError("pdf_locked" if b"password" in er.lower() else "pdf_broken")
    m = re.search(rb"^Pages:\s+(\d+)", out, re.M)
    if not m or not int(m[1]): raise DocError("pdf_broken")
    if int(m[1]) > MAX_PAGES: raise DocError("pages")
    rc, out = await _run(["pdftotext", "-layout", "-", "-"], data, 20)
    if rc != 0: raise DocError("pdf_broken")
    return (out.decode("utf-8", "replace").split("\f") + [""] * int(m[1]))[:int(m[1])]


async def load(name, data):
    """-> dict(text, xml_fields, kind, ocr)"""
    if len(data) > MAX_BYTES: raise DocError("too_big")
    if not data.strip(): raise DocError("empty")
    head = data[:1024].lstrip(b"\xef\xbb\xbf \r\n\t")
    if b"%PDF-" in data[:1024]:
        pages = await pdf_text(data)
        rc_xml, xml = await _run([sys.executable, "-I", os.path.join(os.path.dirname(__file__), "pdfxml.py")], data, 15)
        fields = parse_xml(xml) if rc_xml == 0 and xml.strip() else None
        size = lambda t: len(re.sub(r"\s", "", t))
        empty = [n for n, t in enumerate(pages) if size(t) < 40]
        ocr, gap = False, None
        for n in empty[:OCR_PAGES]:
            rc, png = await _run(["pdftoppm", "-r", "200", "-gray", "-png", "-f", str(n + 1), "-l", str(n + 1), "-scale-to", "2400", "-"], data, 20)
            if rc != 0 or not png: gap = "pages"; continue
            if len(png) < 20000 and len(empty) < len(pages): continue  # blank page
            t = await ocr_image(png)
            if size(t) > size(pages[n]): pages[n] = t; ocr = True
        if len(empty) > OCR_PAGES: gap = "pages"
        text = "\n".join(pages)
        if size(text) < 30 and not fields: raise DocError("no_text")
        return {"text": text, "xml": fields, "kind": "zugferd" if fields else "pdf", "ocr": ocr, "gap": gap, "raw": xml if fields else None, "old": not fields and rc_xml == 0 and b"CrossIndustryDocument" in xml, "broken": not fields and rc_xml == 0 and bool(xml.strip())}
    if head[:4] in (b"\x89PNG", b"RIFF") or head[:3] == b"\xff\xd8\xff":
        text = await ocr_image(data)
        if len(re.sub(r"\s", "", text)) < 30: raise DocError("no_text")
        return {"text": text, "xml": None, "kind": "image", "ocr": True}
    if head[:1] == b"<":
        fields = parse_xml(data)
        if not fields: raise DocError("xml_unknown" if _wellformed(data) else "xml_broken")
        return {"text": xml_as_text(fields), "xml": fields, "kind": "xrechnung", "ocr": False, "raw": data}
    try: text = data.decode("utf-8")
    except UnicodeDecodeError:
        if b"\x00" in data[:4096]: raise DocError("type")
        text = data.decode("cp1252", "replace")
    if "\x00" in text: raise DocError("type")
    return {"text": text, "xml": None, "kind": "text", "ocr": False}


# ---------- structured e-invoices (EN 16931: CII = ZUGFeRD/Factur-X/XRechnung-CII, UBL = XRechnung-UBL/Peppol) ----------
def _local(tag): return tag.rsplit("}", 1)[-1]


def _find(node, path):
    for part in path.split("/"):
        if node is None: return None
        node = next((c for c in node if _local(c.tag) == part), None)
    return node


def _all(node, path):
    *head, last = path.split("/")
    for part in head:
        node = _find(node, part)
    return [c for c in node if _local(c.tag) == last] if node is not None else []


def _t(node, path):
    n = _find(node, path)
    return (n.text or "").strip() if n is not None and n.text else None


def _attr(node, path, name):
    n = _find(node, path)
    return n.get(name) if n is not None else None


def _d(s):
    if not s: return None
    s = s.strip()
    m = re.match(r"^(\d{4})-?(\d{2})-?(\d{2})", s)
    return f"{m[1]}-{m[2]}-{m[3]}" if m else None


def _n(s):
    try: return Decimal(s.strip()) if s else None
    except InvalidOperation: return None


def _own(nodes, cur):
    """The total in the invoice currency; a second one may be stated in the accounting currency."""
    return next((n for n in nodes if n.get("currencyID") in (None, cur)), nodes[0] if nodes else None)


def _per(price, base): return price / base if price is not None and base not in (None, 0) else price


def _adj(nodes, flag, amount):
    """Allowances and charges of one line, signed."""
    return sum(((_n(_t(x, amount)) or 0) * (1 if (_t(x, flag) or "").lower() in ("true", "1") else -1) for x in nodes), Decimal(0))


def _addr(street, plz, city, country): return ", ".join(x for x in [street, " ".join(y for y in (plz, city) if y), country] if x)


def _wellformed(raw):
    try: ET.fromstring(raw); return True
    except ET.ParseError: return False
    except Exception: return True  # entities and the like are refused, not broken


def parse_xml(raw):
    try: root = ET.fromstring(raw)
    except Exception: return None
    name = _local(root.tag)
    if name == "CrossIndustryInvoice": return _cii(root)
    if name in ("Invoice", "CreditNote"): return _ubl(root, name)
    return None


def _cii(r):
    doc, tr = _find(r, "ExchangedDocument"), _find(r, "SupplyChainTradeTransaction")
    ag, de, se = _find(tr, "ApplicableHeaderTradeAgreement"), _find(tr, "ApplicableHeaderTradeDelivery"), _find(tr, "ApplicableHeaderTradeSettlement")
    if doc is None or tr is None: return None
    def party(p):
        a = _find(p, "PostalTradeAddress") if p is not None else None
        ids = {}
        for reg in (_all(p, "SpecifiedTaxRegistration") if p is not None else []):
            i = _find(reg, "ID")
            if i is not None and i.text: ids[i.get("schemeID", "")] = i.text.strip()
        return {"name": _t(p, "Name") if p is not None else None, "vat": ids.get("VA"), "tax": ids.get("FC"),
                "addr": _addr(_t(a, "LineOne"), _t(a, "PostcodeCode"), _t(a, "CityName"), _t(a, "CountryID")) if a is not None else ""}
    tot = _find(se, "SpecifiedTradeSettlementHeaderMonetarySummation")
    pay = [(_t(x, "PayeePartyCreditorFinancialAccount/IBANID"), _t(x, "PayeePartyCreditorFinancialAccount/AccountName")) for x in _all(se, "SpecifiedTradeSettlementPaymentMeans")]
    per = _find(se, "BillingSpecifiedPeriod")
    lines, vat = [], _own(_all(tot, "TaxTotalAmount") if tot is not None else [], _t(se, "InvoiceCurrencyCode"))
    items = [li for li in _all(tr, "IncludedSupplyChainTradeLineItem") if _t(li, "AssociatedDocumentLineDocument/LineStatusReasonCode") not in ("GROUP", "INFORMATION")]
    for li in items:
        lines.append({"desc": _t(li, "SpecifiedTradeProduct/Name"), "qty": _n(_t(li, "SpecifiedLineTradeDelivery/BilledQuantity")), "unit": _attr(li, "SpecifiedLineTradeDelivery/BilledQuantity", "unitCode"),
                      "price": _per(_n(_t(li, "SpecifiedLineTradeAgreement/NetPriceProductTradePrice/ChargeAmount")), _n(_t(li, "SpecifiedLineTradeAgreement/NetPriceProductTradePrice/BasisQuantity"))),
                      "adj": _adj(_all(li, "SpecifiedLineTradeSettlement/SpecifiedTradeAllowanceCharge"), "ChargeIndicator/Indicator", "ActualAmount"),
                      "total": _n(_t(li, "SpecifiedLineTradeSettlement/SpecifiedTradeSettlementLineMonetarySummation/LineTotalAmount"))})
    return {"format": "CII", "profile": _t(r, "ExchangedDocumentContext/GuidelineSpecifiedDocumentContextParameter/ID"), "ref": _t(ag, "BuyerReference"), "notes": [x for x in (_t(n, "Content") for n in _all(doc, "IncludedNote")) if x], "terms": _t(se, "SpecifiedTradePaymentTerms/Description"), "type": _t(doc, "TypeCode"), "number": _t(doc, "ID"), "date": _d(_t(doc, "IssueDateTime/DateTimeString")),
            "seller": party(_find(ag, "SellerTradeParty")), "buyer": party(_find(ag, "BuyerTradeParty")),
            "service_date": _d(_t(de, "ActualDeliverySupplyChainEvent/OccurrenceDateTime/DateTimeString")) if de is not None else None,
            "service_from": _d(_t(per, "StartDateTime/DateTimeString")) if per is not None else None,
            "service_to": _d(_t(per, "EndDateTime/DateTimeString")) if per is not None else None,
            "due": _d(_t(se, "SpecifiedTradePaymentTerms/DueDateDateTime/DateTimeString")), "currency": _t(se, "InvoiceCurrencyCode"),
            "ibans": [p[0] for p in pay if p[0]], "holder": next((p[1] for p in pay if p[1]), None),
            "adj": (_n(_t(tot, "ChargeTotalAmount")) or 0) - (_n(_t(tot, "AllowanceTotalAmount")) or 0), "n_lines": len(items), "net": _n(_t(tot, "TaxBasisTotalAmount")), "vat": _n(vat.text) if vat is not None else None, "gross": _n(_t(tot, "GrandTotalAmount")),
            "payable": _n(_t(tot, "DuePayableAmount")),
            "taxes": [{"rate": _n(_t(x, "RateApplicablePercent")), "base": _n(_t(x, "BasisAmount")), "tax": _n(_t(x, "CalculatedAmount")),
                       "cat": _t(x, "CategoryCode"), "reason": _t(x, "ExemptionReason")} for x in _all(se, "ApplicableTradeTax")], "lines": lines}


def _ubl(r, name):
    def party(tag):
        p = _find(r, tag + "/Party")
        if p is None: return {"name": None, "vat": None, "tax": None, "addr": ""}
        a = _find(p, "PostalAddress"); vat = tax = None
        for s in _all(p, "PartyTaxScheme"):
            cid = _t(s, "CompanyID")
            if (_t(s, "TaxScheme/ID") or "").upper() == "VAT": vat = cid
            else: tax = cid
        return {"name": _t(p, "PartyLegalEntity/RegistrationName") or _t(p, "PartyName/Name"), "vat": vat, "tax": tax,
                "addr": _addr(_t(a, "StreetName"), _t(a, "PostalZone"), _t(a, "CityName"), _t(a, "Country/IdentificationCode")) if a is not None else ""}
    tot, taxes = _find(r, "LegalMonetaryTotal"), []
    tax_total = None
    tts, cur = _all(r, "TaxTotal"), _t(r, "DocumentCurrencyCode")
    own = _own([a for a in (_find(tt, "TaxAmount") for tt in tts) if a is not None], cur)
    for tt in tts:
        if _find(tt, "TaxAmount") is not own: continue
        if tax_total is None: tax_total = _n(_t(tt, "TaxAmount"))
        for s in _all(tt, "TaxSubtotal"):
            taxes.append({"rate": _n(_t(s, "TaxCategory/Percent")), "base": _n(_t(s, "TaxableAmount")), "tax": _n(_t(s, "TaxAmount")),
                          "cat": _t(s, "TaxCategory/ID"), "reason": _t(s, "TaxCategory/TaxExemptionReason")})
    lines = []
    for li in _all(r, "InvoiceLine") + _all(r, "CreditNoteLine"):
        qty, price = _n(_t(li, "InvoicedQuantity") or _t(li, "CreditedQuantity")), _per(_n(_t(li, "Price/PriceAmount")), _n(_t(li, "Price/BaseQuantity")))
        lines.append({"desc": _t(li, "Item/Name"), "qty": qty, "unit": _attr(li, "InvoicedQuantity", "unitCode") or _attr(li, "CreditedQuantity", "unitCode"), "price": price, "adj": _adj(_all(li, "AllowanceCharge"), "ChargeIndicator", "Amount"), "total": _n(_t(li, "LineExtensionAmount"))})
    pay = [(_t(x, "PayeeFinancialAccount/ID"), _t(x, "PayeeFinancialAccount/Name")) for x in _all(r, "PaymentMeans")]
    return {"format": "UBL", "profile": _t(r, "CustomizationID"), "ref": _t(r, "BuyerReference"), "notes": [n.text.strip() for n in _all(r, "Note") if n.text and n.text.strip()], "terms": _t(r, "PaymentTerms/Note"), "type": _t(r, name + "TypeCode") or ("381" if name == "CreditNote" else "380"), "number": _t(r, "ID"), "date": _d(_t(r, "IssueDate")),
            "seller": party("AccountingSupplierParty"), "buyer": party("AccountingCustomerParty"),
            "service_date": _d(_t(r, "Delivery/ActualDeliveryDate")), "service_from": _d(_t(r, "InvoicePeriod/StartDate")), "service_to": _d(_t(r, "InvoicePeriod/EndDate")),
            "due": _d(_t(r, "DueDate")), "currency": _t(r, "DocumentCurrencyCode"), "ibans": [p[0] for p in pay if p[0]], "holder": next((p[1] for p in pay if p[1]), None),
            "adj": (_n(_t(tot, "ChargeTotalAmount")) or 0) - (_n(_t(tot, "AllowanceTotalAmount")) or 0), "n_lines": len(lines), "net": _n(_t(tot, "TaxExclusiveAmount")), "vat": tax_total, "gross": _n(_t(tot, "TaxInclusiveAmount")), "payable": _n(_t(tot, "PayableAmount")), "taxes": taxes, "lines": lines}


def view(f):
    """The invoice data of the XML as plain values, so that the browser can show a readable invoice."""
    s = lambda v: None if v is None else f"{v:f}" if isinstance(v, Decimal) else str(v)[:2000]
    return {**{k: s(f[k]) for k in ("type", "number", "date", "service_date", "service_from", "service_to", "due", "currency", "net", "vat", "gross", "payable", "holder", "ref", "terms")}, "adj": s(f["adj"] or None), "seller": {k: s(v) for k, v in f["seller"].items()}, "buyer": {k: s(v) for k, v in f["buyer"].items()},
            "ibans": f["ibans"][:5], "notes": [s(n) for n in f["notes"][:10]], "taxes": [{k: s(t[k]) for k in ("rate", "base", "tax", "reason")} for t in f["taxes"][:20]], "lines": [{**{k: s(l[k]) for k in ("desc", "qty", "unit", "price", "total")}, "adj": s(l["adj"] or None)} for l in f["lines"][:300]], "n_lines": f["n_lines"]}


def xml_as_text(f):
    s, b, L = f["seller"], f["buyer"], []
    kind = {"380": "Rechnung / Invoice", "381": "Gutschrift / Credit note", "384": "Rechnungskorrektur / Corrected invoice", "389": "Gutschrift (Selbstfakturierung)"}.get(f["type"], "Invoice type " + str(f["type"]))
    L += [kind, f"Lieferant / Supplier: {s['name'] or '-'}, {s['addr'] or '-'}"]
    if s["vat"]: L.append("USt-IdNr.: " + s["vat"])
    if s["tax"]: L.append("Steuernummer: " + s["tax"])
    L.append(f"Rechnungsempfänger / Buyer: {b['name'] or '-'}, {b['addr'] or '-'}")
    if f["number"]: L.append("Rechnungsnummer: " + f["number"])
    if f["date"]: L.append("Rechnungsdatum: " + f["date"])
    if f["service_date"]: L.append("Leistungsdatum: " + f["service_date"])
    if f["service_from"] or f["service_to"]: L.append(f"Leistungszeitraum: {f['service_from'] or '?'} bis {f['service_to'] or '?'}")
    if f["due"]: L.append("Fällig am: " + f["due"])
    for i in f["lines"]: L.append(f"Position: {i['desc'] or '-'} | Menge {i['qty']} | Einzelpreis {i['price']}{' | Zu-/Abschlag ' + str(i['adj']) if i['adj'] else ''} | Summe {i['total']}")
    for t in f["taxes"]: L.append(f"Umsatzsteuer {t['rate']} % auf {t['base']}: {t['tax']}" + (f" ({t['reason']})" if t["reason"] else ""))
    L.append(f"Nettobetrag: {f['net']} {f['currency'] or ''}\nGesamtbetrag brutto: {f['gross']} {f['currency'] or ''}")
    for i in f["ibans"]: L.append("IBAN: " + i)
    if f["holder"]: L.append("Kontoinhaber: " + f["holder"])
    for n in f.get("notes", [])[:10]: L.append("Hinweis: " + n[:2000])
    if f.get("terms"): L.append("Zahlungsbedingungen: " + f["terms"][:1000])
    return "\n".join(L)
