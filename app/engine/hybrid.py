"""Compare the XML of a hybrid e-invoice with its visible PDF by the role a value has, not by its mere presence.
Every field ends as: same | diff | open (the PDF names several candidates) | None (the PDF shows nothing comparable)."""
import re
from decimal import Decimal
from .fields import money

# lines that speak about another document or about something no longer valid
PAST = re.compile(r"\b(?:vorherig|vorig|vorangegangen|ursprünglich|früher|bisherig|alte[nrs]?\b|storn|korrigiert|berichtigt|ersetzt|bezug|nicht mehr|ungültig|zu(?:r)? rechnung\b|gemäß rechnung|previous|prior|original|former|replaces|old\b|no longer|cancel|refers? to)", re.I)
NUM = re.compile(r"(?:rechnungs?[-\s]?(?:nummer|nr\b\.?|no\b\.?)|(?:rechnung|gutschrift)\s*(?:\([^)\n]{0,40}\)\s*){0,2}nr\.|invoice\s*(?:number|no\b\.?|nr\b\.?|#))\s*[:#]?\s*((?=[A-Za-z\-/_.]{0,12}\d)[A-Za-z0-9][A-Za-z0-9\-/_.]{0,34})", re.I)
TOTAL = re.compile(r"rechnungsbetrag|rechnungssumme|gesamtbetrag|gesamtsumme|endbetrag|endsumme|zahlbetrag|bruttosumme|bruttobetrag|zu zahlen|total ttc|total due|amount due|balance due|grand total|invoice total|amount payable", re.I)
NOTOTAL = re.compile(r"netto|\bnet\b|zuschl|abschl|nachl|rabatt|skonto|anzahl|teilzahl|bereits|discount|charges|allowance|\bust\b|mwst|umsatzsteuer|\bvat\b|\btax\b", re.I)
AMOUNT = re.compile(r"(?<![\d.,])-?(?:\d{1,3}(?:[.,' \u00a0\u202f]\d{3})+|\d+)[.,]\d{2}(?![\d]|[.,]\d)")
key = lambda s: re.sub(r"[^A-Z0-9]", "", s.upper())
C = Decimal("0.01")


def _amounts(line):
    out = []
    for m in AMOUNT.findall(line):
        try: out.append(abs(money(m.replace("\u00a0", " "))))
        except Exception: pass
    return out


def compare(xml, vis, text):
    lines = [l for l in text.splitlines() if l.strip()]
    now, past = [l for l in lines if not PAST.search(l)], [l for l in lines if PAST.search(l)]
    has = lambda v, vals: any(abs(v - x) <= C for x in vals)
    res = {}
    # ---- number
    x = xml["number"]
    if x:
        word = re.compile(r"(?<![A-Z0-9])" + r"\s*".join(re.escape(c) for c in re.sub(r"\s", "", x).upper()) + r"(?![A-Z0-9])")
        inl = lambda ls: any(word.search(l.upper()) for l in ls)
        named = [m.rstrip(".-/_") for l in now for m in NUM.findall(l)]
        other = next((n for n in named if key(n) != key(x)), None)
        if named and other is None: st, pdf = "same", x
        elif named: st, pdf = ("open" if inl(now) else "diff"), other
        elif inl(now): st, pdf = "same", x
        elif inl(past): st, pdf = "open", vis["number"] if vis["number"] and key(vis["number"]) != key(x) else None
        elif vis["number"]: st, pdf = ("same" if key(vis["number"]) == key(x) else "diff"), vis["number"]
        else: st, pdf = None, None
        res["number"] = (st, x, pdf)
    # ---- total: the gross amount or, after prepayments, the amount due
    g = xml["gross"]
    if g is not None:
        ok = [abs(v) for v in (g, xml.get("payable")) if v is not None]; cand = [a[-1] for l in now if TOTAL.search(l) and not NOTOTAL.search(l) for a in [_amounts(l)] if a]
        everywhere = [a for l in now for a in _amounts(l)]; other = next((c for c in cand if not has(c, ok)), None)
        if cand and other is None: st, pdf = "same", g
        elif cand: st, pdf = ("open" if has(abs(g), everywhere) else "diff"), other
        elif has(abs(g), everywhere): st, pdf = "same", g
        elif has(abs(g), [a for l in past for a in _amounts(l)]): st, pdf = "open", None
        elif vis["gross"] is not None: st, pdf = ("same" if has(abs(vis["gross"]), ok) else "diff"), vis["gross"]
        else: st, pdf = None, None
        res["gross"] = (st, g, pdf)
    # ---- net: only a clear difference counts
    n = xml["net"]
    if n is not None and vis["net"] is not None:
        res["net"] = ("same" if abs(abs(n) - abs(vis["net"])) <= C else None if has(abs(n), [a for l in now for a in _amounts(l)]) else "diff", n, vis["net"])
    # ---- bank account
    flat = lambda ls: re.sub(r"\s", "", " ".join(ls)).upper()
    xi = [re.sub(r"\s", "", b).upper() for b in xml["ibans"]]
    if xi and vis["ibans"]:
        fresh = [b for b in vis["ibans"] if b in flat(now)]
        if any(b in flat(now) for b in xi): st, pdf = "same", xi[0]
        else: st, pdf = "diff", (fresh or vis["ibans"])[0]
        res["iban"] = (st, xi[0], pdf) if pdf not in xi or st == "same" else ("open", xi[0], None)
    return res
