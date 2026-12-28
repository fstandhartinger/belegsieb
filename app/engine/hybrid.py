"""Compare the XML of a hybrid e-invoice with its visible PDF by the role a value has, not by its mere presence.
Every field ends as: same (named as such, nothing contradicts) | seen (printed, but without a clear name) | open (contradicting or unclear) | diff | None (nothing comparable)."""
import re
from decimal import Decimal, ROUND_HALF_UP
from .fields import money

# lines that speak about another document or about something no longer valid
OLD = re.compile(r"\b(?:vorherig|vorig|vorangegangen|ursprünglich|früher|bisherig|alte[nrs]?\b|storn|nicht mehr|ungültig|previous|prior|original|former|old\b|no longer|cancel)", re.I)
PAST = re.compile(r"\b(?:vorherig|vorig|vorangegangen|ursprünglich|früher|bisherig|alte[nrs]?\b|storn|korrigiert|berichtigt|ersetzt|bezug|nicht mehr|ungültig|zu(?:r)? rechnung\b|gemäß rechnung|previous|prior|original|former|replaces|old\b|no longer|cancel|refers? to)", re.I)
# "Korrigierter Rechnungsbetrag" is the value that counts now
FIXED = re.compile(r"\b(?:korrigierte|berichtigte|corrected)[rsn]?\s+(?=(?:[\wäöüß]+\s+){0,3}?(?:rechnungsbetrag|rechnungssumme|rechnungsnummer|gesamt|endbetrag|zahlbetrag|netto|brutto|iban|bank|invoice (?:number|total)|total|amount))", re.I)
NAME = r"(?:(?:rechnungs?|gutschrifts?)[-\s]?(?:nummer|nr\b\.?|no\b\.?)|(?:rechnung|gutschrift)\s*(?:\([^)\n]{0,40}\)\s*){0,2}nr\.|invoice\s*(?:number|no\b\.?|nr\b\.?|#))\s*[:#]?\s*"
NUM = re.compile(NAME + r"((?=[A-Za-z\-/_.]{0,12}\d)[A-Za-z0-9][A-Za-z0-9\-/_.]{0,34})", re.I)
AMOUNT = re.compile(r"(?<![\d.,])(?:\d{1,3}(?:[.,' \u00a0\u202f]\d{3})+|\d+)[.,]\d{2}(?![\d]|[.,]\d)")
INCL = re.compile(r"\b(?:inkl|incl|einschl|including|mit)[a-zäöüß]*\.?[\s\d.,%a-zäöüß]{0,24}?(?:mwst|ust|umsatzsteuer|mehrwertsteuer|vat|tax)\b\.?", re.I)
# the last name before an amount decides its role; the first alternative wins, so "Rechnungsbetrag netto" is a net amount
ROLE = re.compile(r"(?P<net>(?:rechnungs|gesamt|waren)?-?(?:betrag|summe|total|amount)[\s(]*(?:netto\b|net\b|(?:ohne|exkl|excl|zzgl|before)[a-z]*\.?[\s\d.,%]*(?:mwst|ust|umsatzsteuer|mehrwertsteuer|vat|tax)?)|(?:netto|\bnet\b)[\s-]*(?:rechnungs|gesamt|waren)?(?:betrag|summe|wert|total|amount)?)"
                  r"|(?P<other>zuschl|abschl|abzug|nachl|rabatt|skonto|anzahl|teilzahl|bereits|gezahlt|erhalten|zwischensumme|subtotal|discount|charge|allowance|prepa|deposit|\bpaid\b|steuer|\bust\b|mwst|\bvat\b|\btax\b)"
                  r"|(?P<due>zahlbetrag|zu zahlen|restbetrag|offener betrag|total due|amount due|balance due|amount payable)"
                  r"|(?P<gross>rechnungsbetrag|rechnungssumme|gesamtbetrag|gesamtsumme|endbetrag|endsumme|bruttosumme|bruttobetrag|brutto[\s-]*(?:gesamt|total)|(?:gesamt|summe)[\s-]*brutto|total ttc|grand total|invoice total)", re.I)
TAXNOTE = re.compile(r"\([^()]*(?:mwst|ust|umsatzsteuer|mehrwertsteuer|vat|tax)[^()]*\)|^[^()]*(?:mwst|ust|vat)\s*\)", re.I)
# words that ask for a payment
PAYS = r"forderung|überweis|\b(?:end|schluss)abrechnung|\bbalance|fällig|lastschrift|\bziehen|einzug|abgebucht|zahlbar|begleich|entricht|anweis|\bremit|(?:please|kindly)\s+(?:\w+\s+)?(?:settle|transfer)|bezahlen|\bzahlen|restzahlung|\bzahlung\b(?!\s*(?:vom|erhalten|eingegangen|am|dankend))|\bpay\b|\bpayment\b(?!\s*(?:received|on))|\bnun\b|\bjetzt\b|(?:EUR|€) auf\s*$"
# any line that sounds like a total has to be explained by the XML, whatever its exact name is
SUM = re.compile(r"betrag|summe|gesamt|total|brutto(?!\w*preis)|netto(?!\w*preis)|endpreis|saldo|\bamount|\bsum\b|" + PAYS, re.I)
# names of parts of an invoice; they only excuse an amount that is smaller than a total could be
PART = re.compile(r"zuschl|abschl|abzug|abzgl|nachl|rabatt|anzahl|teilzahl|bereits|gezahlt|erhalten|zwischensumme|übertrag|subtotal|discount|charge|allowance|prepa|deposit|\bpaid\b|gebühr|versand|position|steuerbetrag|mwst-?betrag|ust-?betrag|total tax|(?:tax|vat) (?:amount|total)", re.I)
# amounts that are no invoice amounts at all
FOREIGN = re.compile(r"kleinbetrag|kleinunternehm|mindest|höchst|grenze|[ck]apital|menge|stunden|gewicht|weight|quantity|hours|haftung|versicherungssumme|zähler|verbrauch|verzug|mahn|pauschale|late payment", re.I)
SUB = re.compile(r"zwischensumme|übertrag|subtotal|sub-total|carried", re.I)
SKONTO = re.compile(r"skonto|cash discount|early payment", re.I)
UNIT = re.compile(r"\s*(?:%|kg\b|g\b|t\b|l\b|m[²³23]?\b|km\b|kwh\b|h\b|std\b|stk\b|st\b|pcs\b)", re.I)
PAY = re.compile(r"abweichend|rechnungsbetrag|anweis|abgetreten|zahl(?:ung|en|bar)|überweis|ausschließlich|\bnur\b|\bneue?\b|geändert|\bpay|remit|transfer|\bonly\b|\bnew\b|changed", re.I)
IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]){11,30}")
# a line that also speaks about something earlier is read clause by clause
CLAUSE = re.compile(r";\s|,\s|[()|]|\s[-–]\s|(?<=[.,]\d\d EUR)\s|(?<=[.,]\d\d €)\s|(?<=[.,]\d\d)\s+(?!EUR|€|[\d-])|\s(?=(?:ersetzt|statt|anstelle|replaces|instead)\b)", re.I)
# these names must fit the gross amount or the amount due
FINAL = re.compile(PAYS + r"|endpreis|endbetrag|endsumme|saldo|brutto|rechnungsbetrag|zahlbetrag|zu zahlen|jetzt|aktuell|\bneue?r?\b|\bfinal|\bcurrent\b|\bdue\b|payable", re.I)
# "Gesamt nach Rabatt", "Total incl. shipping": a total that something was added to or taken from is a final one
QUAL = re.compile(r"(?:gesamt|total|summe|betrag|preis|price|\bsum\b)\w*\W+(?:\w+\W+){0,2}?(?:nach|mit|ohne|inkl|incl|einschl|abz|zzgl|zuzügl|after|less|plus|with)", re.I)
ADDED = re.compile(r"\b(?:nach(?!\s+(?:dem|den|der|\d))|mit|inkl|incl|einschl|zzgl|zuzügl|after|plus|with)", re.I)
NETT = re.compile(r"netto|\bnet\b|\b(?:ohne|exkl|excl|zzgl|zuzüglich|before|without|plus)[a-z]*\.?\s*(?:der |die |[\d.,]+\s*%\s*)?(?:ust|mwst|umsatz|mehrwert|steuer|vat|tax)", re.I)
PERCENT = re.compile(r"(\d{1,2}(?:[.,]\d{1,2})?)\s*(?:%|prozent|percent)", re.I)
PRICE = re.compile(r"(?:einzel|stück|listen|netto|brutto|grund|unit|list)[\s-]*(?:preis|price)", re.I)
WORD, CUR = re.compile(r"[A-Za-zÄÖÜäöü]{2}"), re.compile(r"EUR|CHF|USD|GBP")
C = Decimal("0.01")


def _signed(line, m):
    v = money(m.group().replace("\u00a0", " "))
    return -v if re.search(r"[-−–](?:€|EUR|\$)?\s?$", line[:m.start()]) and not re.search(r"\w[-−–]$", line[:m.start()]) or re.match(r"[-−](?!\w)", line[m.end():]) else v


def _amounts(lines):
    """[(role, amount, names a rate, label, label with its surroundings)]: a run of amounts without words between them is one table row, its name belongs to the last one."""
    out, amt = [], [bool(AMOUNT.search(l)) for l in lines]
    for i, l in enumerate(lines):
        row, pos = [], 0
        for m in AMOUNT.finditer(l):
            if UNIT.match(l, m.end()) or re.fullmatch(r"[0-3]?\d\.[01]\d", m.group()) and l[m.end():m.end() + 1] == ".": continue      # a unit or a date like 05.12.
            label = l[pos:m.start()]; pos = m.end()
            if row and not WORD.search(CUR.sub("", label)): label, row[-1][0] = row[-1][0], ""
            row.append([label, _signed(l, m)])
        # "Rechnungsbetrag" on one line and its amount alone on the next; columns of names followed by columns of amounts stay unnamed
        if len(row) == 1 and i and not amt[i - 1] and not re.search(r"[A-Za-zÄÖÜäöü]{4}", l) and not (i + 1 < len(lines) and amt[i + 1] and not re.search(r"[A-Za-zÄÖÜäöü]{4}", lines[i + 1])): row[0][0] = lines[i - 1]
        for label, v in row:
            ctx = (lines[i - 1] + " " if i else "") + l
            r = list(ROLE.finditer(INCL.sub(" ", TAXNOTE.sub(" ", label)))); out.append(("other" if PRICE.search(label) else r[-1].lastgroup if r else "", v, "%" in label, label, ctx))
    return out


def _resolve(x, named, seen, past, parts, credit, vis):
    """parts: other amounts of the XML that may rightly carry the same name (net per VAT rate)."""
    x = x.quantize(C, ROUND_HALF_UP); eq = lambda a: abs(a) == abs(x)
    flip = lambda a: a != 0 and (a < 0) != (x < 0) and not credit
    hit = [a for a in named if eq(a)]; other = [a for a in named if not eq(a) and abs(a) not in parts]
    turned = next((a for a in hit if flip(a)), None)
    if turned is not None: return "open", turned
    if other: return ("open" if hit or any(map(eq, seen)) or abs(abs(other[0]) - abs(x)) <= C else "diff"), other[0]
    if hit: return "same", x
    if any(eq(a) and not flip(a) for a in seen): return "seen", x
    if named: return "diff", named[0]
    if any(map(eq, seen + past)): return "open", None
    return ("diff", vis) if vis is not None and not eq(vis) else (None, None)


def _number(x, vis, now, past):
    strict = r"(?<![A-Z0-9])(?<![A-Z0-9][-/_])" + r"\s+".join(re.escape(p) for p in x.upper().split()) + r"(?![A-Z0-9]|[-/_.][A-Z0-9])"
    word = re.compile(strict); after = re.compile(strict[len(r"(?<![A-Z0-9])(?<![A-Z0-9][-/_])"):])
    key = lambda s: re.sub(r"[^A-Z0-9]", "", s.upper())
    hit, other = False, None
    for l in now:
        for m in re.finditer(NAME, l, re.I):
            if after.match(l[m.end():].upper()): hit = True
            elif n := NUM.match(l, m.start()): other = other or n[1].rstrip(".-/_")
    here = any(word.search(l.upper()) for l in now)
    if other: return ("open" if here or key(other) == key(x) or key(x).startswith(key(other)) or key(x).endswith(key(other)) or key(other).endswith(key(x)) else "diff"), other
    if hit: return "same", x
    if here: return "seen", x
    if vis and key(vis) == key(x): return "open", vis
    if any(word.search(l.upper()) for l in past): return "open", vis if vis and vis != x else None
    return ("diff", vis) if vis else (None, None)


def _iban(xi, vis, now):
    strong = weak = mine = None; found, seen = [], False
    for i, l in enumerate(now):
        flat = re.sub(r"\s", "", l).upper()
        for b in dict.fromkeys(vis + xi):
            if b not in flat: continue
            if b in xi: seen = True; mine = mine or bool(PAY.search(l)); continue
            found.append(b)
            if PAY.search(l): strong = strong or b
            elif i and PAY.search(now[i - 1]): weak = weak or b
    if not seen:
        joined = re.sub(r"\s", "", " ".join(now)).upper()      # an account number broken over two lines
        seen = any(b in joined for b in xi)
    fresh = found or [b for b in vis if b not in xi]
    if not seen: return ("diff", fresh[0]) if fresh else ("open", None)
    if strong and not mine: return "diff", strong
    if strong or weak: return "open", strong or weak
    return ("seen" if found else "same"), xi[0]


def _cash(w, label, ctx, ref):
    """A cash discount is excused only if the amount can be one: payable with it or saved by it, for the rate that is named."""
    if not SKONTO.search(ctx) or not ref or not w: return False
    rates = [p / 100 for p in (Decimal(x.replace(",", ".")) for x in PERCENT.findall(ctx)) if 0 < p <= 10]
    near = lambda x, y: abs(x - y) <= C
    if any(near(b * (1 - p), w) or near(b * p, w) or b != ref and near(w * p, b) for p in rates for b in [ref] + [abs(_signed(ctx, m)) for m in AMOUNT.finditer(ctx)]): return True
    if rates or not SKONTO.search(label): return False
    return ref * Decimal("0.9") - C <= w < ref or w <= ref / 10 + C and not FINAL.search(re.sub(r"\bzahlung\b|\bpayment\b", " ", label, flags=re.I))


def compare(xml, vis, text):
    lines = [c for l in text.splitlines() for c in (CLAUSE.split(l) if PAST.search(l) else re.split(r";\s", l)) if c and c.strip()]
    gone = lambda l: PAST.search(FIXED.sub(" ", l)); now, past = [l for l in lines if not gone(l)], [l for l in lines if gone(l)]
    res, a = {}, _amounts(now); old = [r[1] for r in _amounts(past)]; credit = xml.get("type") in ("381", "384", "389")
    of = lambda *r: [x[1] for x in a if x[0] in r]
    net, gross, due = xml["net"], xml["gross"], xml.get("payable")
    cash = lambda r: any(_cash(abs(r[1]), r[3], r[4], abs(x)) for x in ((net,) if NETT.search(r[3]) else (gross, due)) if x is not None)
    a = [r for r in a if not SKONTO.search(r[3]) and not cash(r)]      # a wrong discount is reported below, but never read as the total itself
    if xml["number"]: res["number"] = _number(xml["number"], vis["number"], now, past)
    # the reading of the whole page only counts when that amount is printed and is not simply another amount of this invoice
    known = {abs(v) for v in [t.get(k) for t in xml.get("taxes") or [] for k in ("base", "tax")] + [l.get("total") for l in xml.get("lines") or []] + [net, gross, due, xml.get("vat"), xml.get("adj") or None] if v is not None}
    printed = lambda v: v if v is not None and abs(v) not in known and any(abs(v) == abs(y) for _, y, *_ in a) else None
    if gross is not None: res["gross"] = _resolve(gross, of("gross"), of(""), old, (), credit, printed(vis["gross"]))
    # an amount due is only compared when the PDF names one
    if due is not None and of("due"): res["payable"] = _resolve(due, of("due"), of(""), old, (), credit, None)
    if net is not None:
        bases = [abs(t["base"]) for t in xml.get("taxes") or [] if t.get("base") is not None] + ([abs(net - xml["adj"])] if xml.get("adj") else [])
        res["net"] = _resolve(net, [v for k, v, pct, *_ in a if k == "net" and not pct], of("", "net", "other"), old, bases, credit, printed(vis["net"]))
    # everything the XML can explain; another total in the PDF leaves the match open
    explained = known | {abs(v).quantize(C, ROUND_HALF_UP) for v in [l.get(k) for l in xml.get("lines") or [] for k in ("price", "adj")] + [t["base"] + t["tax"] for t in xml.get("taxes") or [] if t.get("base") is not None and t.get("tax") is not None]
                         + ([gross - due] if None not in (gross, due) else []) + ([net - xml["adj"]] if net is not None and xml.get("adj") else []) if v is not None}
    final, rate = {abs(x) for x in (gross, due) if x is not None}, {abs(t["base"] + t["tax"]) for t in xml.get("taxes") or [] if t.get("base") is not None and t.get("tax") is not None}
    big = min([abs(x) for x in (net, gross, due) if x] or [Decimal(0)]) / 2
    extra = []
    for r in _amounts([l for l in lines if not OLD.search(l)]):
        role, v, pct, label, _ = r; w, nett = abs(v), NETT.search(label); final_name = FINAL.search(label) or QUAL.search(label) and not nett
        wrong = SKONTO.search(label) and PERCENT.search(label) and w not in explained
        if PRICE.search(label) or cash(r) or SUB.search(label) and (not final_name or w in explained): continue
        if FOREIGN.search(label) and (not final_name or not ADDED.search(label) and re.search("(?:" + FOREIGN.pattern + r")\w*\W*$", label, re.I)): continue
        if w in ((final | (rate if pct else set())) if final_name and not nett else explained): continue
        if None not in (gross, due) and w == abs(gross - due) != 0 and re.search(r"\bzahlung|\bpayment", label, re.I) and not re.search(r"bitte|please|zahlbar|von|höhe", label, re.I): continue      # a payment received
        if w >= big > 0 and w not in explained: extra.append(w)
        if not (final_name or wrong or SUM.search(label) and (w >= big > 0 or not PART.search(label))): continue
        k = "net" if nett else "payable" if role == "due" and "payable" in res else "gross"
        if xml.get(k) is not None and res.get(k, ("same",))[0] in ("same", "seen", None): res[k] = ("open", v)
    xi = [re.sub(r"\s", "", b).upper() for b in xml["ibans"]]
    if xi and vis["ibans"]: res["iban"] = _iban(xi, vis["ibans"], now)
    out = {k: (st, xml["ibans"] and xi[0] if k == "iban" else xml[k], pdf) for k, (st, pdf) in res.items()}
    if extra: out["extra"] = ("extra", None, sorted(set(extra), reverse=True)[:3])       # large amounts the XML does not know, named to the reader in any case
    return out
