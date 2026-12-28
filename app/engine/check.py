import re
from datetime import date
from decimal import Decimal
from . import docs, fields, rules, semantic

ALIAS = {"supplier": "supplier lieferant vendor kreditor name", "vat_id": "vat_id vatid ustid ustidnr umsatzsteuerid vatnumber", "number": "number invoice_number invoicenumber rechnungsnummer rechnungsnr belegnummer invoiceno belegfeld1",
         "date": "date invoice_date invoicedate rechnungsdatum belegdatum datum", "service_date": "service_date servicedate leistungsdatum lieferdatum deliverydate", "net": "net netto nettobetrag net_amount netamount subtotal", "vat": "vat vatamount tax taxamount ust mwst ustbetrag steuerbetrag umsatzsteuer",
         "gross": "gross brutto bruttobetrag total totalamount gesamtbetrag amount grossamount rechnungsbetrag umsatz", "iban": "iban", "due": "due duedate faelligkeit fälligkeit faelligam zahlbarbis", "currency": "currency waehrung währung wkz"}
LOOK = {re.sub(r"[^a-zäöü0-9]", "", a): k for k, v in ALIAS.items() for a in v.split()}


def captured(obj):
    out = []
    for k, v in (obj or {}).items():
        key = LOOK.get(re.sub(r"[^a-zäöü0-9]", "", str(k).lower()))
        if key and v not in (None, "", []) and not isinstance(v, (dict, list)) and key not in [x[0] for x in out]:
            if isinstance(v, float) and key in ("net", "vat", "gross"): v = f"{v:.2f}"
            out.append((key, str(v).strip()[:120]))
    return out[:9]


def not_compared(obj, ext):
    """Names of captured values that were given but are not compared with the document."""
    used, out = {k for k, _ in ext}, []
    for k, v in (obj or {}).items():
        if v in (None, "", []): continue
        key = LOOK.get(re.sub(r"[^a-zäöü0-9]", "", str(k).lower()))
        if key in used and not isinstance(v, (dict, list)): used.discard(key)
        else: out.append(str(k)[:40])
    return out[:12]


def _merge_xml(x, vis, text=""):
    f = fields.extract(docs.xml_as_text(x))
    dd = lambda s: date.fromisoformat(s) if s else None
    def safe(s):
        try: return dd(s)
        except ValueError: return None
    f.update(number=x["number"], date=safe(x["date"]), bad_date=bool(x["date"] and not safe(x["date"])), service=safe(x["service_date"] or x["service_from"]), service_end=safe(x["service_to"]), due=safe(x["due"]), net=x["net"], gross=x["gross"],
             taxes=[{"rate": t["rate"] or Decimal(0), "base": t["base"], "tax": t["tax"]} for t in x["taxes"] if t["tax"] is not None and (t["rate"] or t["tax"])], vat_total=x["vat"], currency=x["currency"],
             ibans=[re.sub(r"\s", "", b).upper() for b in x["ibans"]], tax_no=x["seller"]["tax"])
    ids = []
    if x["seller"]["vat"]:
        v = re.sub(r"[\s.]", "", x["seller"]["vat"]).upper()
        ids.append((v, fields.de_vat_ok(v[2:]) if re.fullmatch(r"DE\d{9}", v) else False if v.startswith("DE") else None, False))
    f["vat_ids"] = ids
    ln = [l for l in x["lines"] if None not in (l["qty"], l["price"], l["total"])]
    bad = [{"desc": l["desc"] or "", "qs": [l["qty"]], "price": l["price"], "adj": l["adj"], "total": l["total"]} for l in ln if abs(rules.q(l["qty"] * l["price"] + l["adj"]) - l["total"]) > min(max(Decimal("0.02"), abs(l["qty"]) * Decimal("0.005")), Decimal(1))]  # a unit price rounded to the cent explains up to half a cent per piece
    f["items"] = {"rows": len(ln), "ok": len(ln) - len(bad), "bad": bad, "extra": [Decimal(x["adj"])] if x.get("adj") else [], "sum": sum((l["total"] for l in ln), Decimal(0)) if ln and not bad and len(ln) == x.get("n_lines", len(ln)) else None}
    x["_hybrid"], x["_visible"], x["_text"] = vis is not None, vis, text
    return f


async def check(text="", xml=None, kind="text", ocr=False, lang="de", profile=None, extracted=None, use_model=True, gap=None, form=None):
    ext = captured(extracted)
    if xml:
        vis = fields.extract(text) if kind == "zugferd" and len(text.strip()) > 60 else None
        f = _merge_xml(xml, vis, text)
        body = docs.xml_as_text(xml) + ("\n\n--- PDF ---\n" + text if kind == "zugferd" else "")
    else: f, body = fields.extract(text), text
    labels = {k: rules.LAB["f_" + k][1] + " / " + rules.LAB["f_" + k][0] for k, _ in ext}
    unsure = [] if xml else [k for k, miss in (("number", not f["number"]), ("tax_id", not f["tax_no"] and not any(not c for _, _, c in f["vat_ids"])), ("date", not f["date"] and not f["bad_date"])) if miss]
    ask33 = not xml and f["gross"] is not None and abs(f["gross"]) <= 250 and not f["no_33"]
    sem = await semantic.judge(body, [(labels[k], v) for k, v in ext], unsure + ["distance"] * ask33) if use_model else {}
    if sem.pop("_partial", None): gap = gap or "long"
    if sem.pop("_failed", None): gap = "model"
    rep = rules.evaluate(f, sem, lang, profile, xml, ext, body, ocr=ocr, gap=gap, skipped=not_compared(extracted, ext), form=form)
    vat = sum((t["tax"] for t in f["taxes"]), Decimal(0)) if f["taxes"] else f["vat_total"]
    s = lambda v: None if v is None else str(v)
    names = [l.strip() for l in text.splitlines() if l.strip()]
    sup = xml["seller"]["name"] if xml else None
    if not sup:
        m = re.search(r"([A-ZÄÖÜ0-9][\w&.\-+ ÄÖÜäöüß]{1,60}?\s(?:GmbH(?: & Co\. KG)?|AG|KG|OHG|UG(?: \(haftungsbeschränkt\))?|e\.K\.|GbR|SE|Ltd\.?|Limited|Inc\.?|B\.V\.|S\.A\.|S\.r\.l\.|PartG))(?=\W|$)", "\n".join(names[:25]))
        sup = re.sub(r"\s{2,}.*", "", m[1]).strip() if m else (names[0][:60] if names else None)
    rep.update(format=form if form and form.get("name") else None, view=docs.view(xml) if xml else None)
    rep.update(kind=kind, ocr=ocr, doc_type=sem.get("doc_type", {}).get("choice"), fields={"taxes": [{"rate": f"{t['rate'].normalize():f}", "base": s(t["base"] if t["base"] is not None or len(f["taxes"]) > 1 else f["net"]), "tax": s(t["tax"])} for t in f["taxes"]], "supplier": sup, "number": f["number"], "date": s(f["date"]), "service_date": s(f["service"]), "due": s(f["due"]), "net": s(f["net"]), "vat": s(vat), "gross": s(f["gross"]), "currency": f["currency"] or "EUR",
               "rate": f"{f['taxes'][0]['rate'].normalize():f}" if len(f["taxes"]) == 1 else None, "iban": f["ibans"][0] if f["ibans"] else None, "vat_id": next((v for v, _, c in f["vat_ids"] if not c), None)})
    return rep
