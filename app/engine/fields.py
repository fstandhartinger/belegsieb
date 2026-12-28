"""Deterministic field extraction from invoice text (German and English layouts)."""
import re
from datetime import date
from decimal import Decimal

MON = {m: i for i, names in enumerate(["januar january jan jänner", "februar february feb", "märz march mar mär maerz", "april apr", "mai may", "juni june jun", "juli july jul",
       "august aug", "september sep sept", "oktober october okt oct", "november nov", "dezember december dez dec"], 1) for m in names.split()}
AMT = r"(?<![\d.,'])-?(?:\d{1,3}(?:[.,' \u202f]\d{3})+|\d+)[.,]\d{2}(?![\d%]|[.,]\d|\s?%)"
IBAN_LEN = dict(DE=22, AT=20, CH=21, LI=21, LU=20, NL=18, BE=16, FR=27, IT=27, ES=24, PL=28, CZ=24, DK=18, SE=24, FI=18, IE=22, PT=25, GB=22, LT=20, LV=21, EE=20, SK=24, SI=19, HU=28, RO=24, BG=22, HR=21, GR=27, CY=28, MT=31, NO=15)
VAT = {"DE": r"\d{9}", "AT": r"U\d{8}", "NL": r"\d{9}B\d{2}", "FR": r"[A-Z0-9]{2}\d{9}", "IT": r"\d{11}", "ES": r"[A-Z0-9]\d{7}[A-Z0-9]", "BE": r"[01]\d{9}", "PL": r"\d{10}", "LU": r"\d{8}",
       "DK": r"\d{8}", "SE": r"\d{12}", "FI": r"\d{8}", "IE": r"\d[A-Z0-9]\d{5}[A-Z]{1,2}", "PT": r"\d{9}", "CZ": r"\d{8,10}", "SK": r"\d{10}", "SI": r"\d{8}", "HU": r"\d{8}", "HR": r"\d{11}", "RO": r"\d{2,10}", "BG": r"\d{9,10}", "EL": r"\d{9}", "LT": r"\d{9,12}", "LV": r"\d{11}", "EE": r"\d{9}", "CY": r"\d{8}[A-Z]", "MT": r"\d{8}"}


def money(s):
    s = re.sub(r"[ '\u202f]", "", s.strip())
    neg = s.startswith("-"); s = s.lstrip("-")
    i = max(s.rfind(","), s.rfind("."))
    v = Decimal(re.sub(r"[.,]", "", s[:i]) + "." + s[i + 1:]) if i >= 0 and len(s) - i - 1 in (1, 2) else Decimal(re.sub(r"[.,]", "", s))
    return -v if neg else v


def dates(s):
    out = []
    for m in re.finditer(r"\b(\d{1,2})[./](\d{1,2})[./](\d{4}|\d{2})\b|\b(\d{4})-(\d{2})-(\d{2})\b|\b(\d{1,2})\.?\s+([A-Za-zä]{3,9})\.?\s+(\d{4})\b|\b([A-Za-z]{3,9})\.?\s+(\d{1,2}),?\s+(\d{4})\b", s):
        g = m.groups()
        try:
            if g[0]: d, mo, y = int(g[0]), int(g[1]), int(g[2])
            elif g[3]: y, mo, d = int(g[3]), int(g[4]), int(g[5])
            elif g[6]: d, mo, y = int(g[6]), MON.get(g[7].lower(), 0), int(g[8])
            else: mo, d, y = MON.get(g[9].lower(), 0), int(g[10]), int(g[11])
            if y < 100: y += 2000
            if mo > 12 >= d: d, mo = mo, d
            out.append((date(y, mo, d), m.start()))
        except ValueError:
            if mo: out.append((None, m.start()))
    return out


def iban_ok(i):
    i = re.sub(r"\s", "", i).upper()
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", i) or len(i) != IBAN_LEN.get(i[:2], len(i)): return False
    return int("".join(str(int(c, 36)) for c in i[4:] + i[:4])) % 97 == 1


def ibans(text):
    found = []
    for m in re.finditer(r"(?<![A-Z0-9])([A-Z]{2})\s?(\d{2})", text):
        cc = m[1]
        if cc not in IBAN_LEN: continue
        need, buf, i = IBAN_LEN[cc], cc + m[2], m.end()
        digits_only = cc in ("DE", "AT", "BE", "PL", "CZ", "DK", "SE", "FI", "ES", "PT", "HU", "HR", "SK", "SI", "EE", "LT", "NO")
        while i < len(text) and len(buf) < need + 6:
            c = text[i]
            if c.isdigit() or (not digits_only and c.isascii() and c.isupper()): buf += c
            elif c in " \u00a0" and text[i + 1:i + 2].strip() and (text[i + 1].isdigit() or not digits_only and len(buf) < need): pass
            else: break
            i += 1
        if len(buf) >= max(15, need - 3) and (labelled := bool(re.search(r"iban", text[max(0, m.start() - 60):m.start()], re.I)) or abs(len(buf) - need) <= 2):
            if buf not in found: found.append(buf)
    return found


def de_vat_ok(d9):
    p = 10
    for c in d9[:8]:
        s = (int(c) + p) % 10 or 10
        p = 2 * s % 11
    return (11 - p) % 10 == int(d9[8])


def at_vat_ok(u8):
    d = [int(c) for c in u8]
    s = sum(d[i] if i % 2 == 0 else (d[i] * 2) // 10 + (d[i] * 2) % 10 for i in range(7))
    return (10 - (s + 4) % 10) % 10 == d[7]


VAT["GB"], VAT["CH"], VAT["NO"] = r"(?:\d{12}|\d{9})", r"E\d{9}", r"\d{9}"
CUST = re.compile(r"ihre|ihrer|kunde|empfänger|customer|\byour\b|client|bill to|sold to|debitor|abnehmer", re.I)


def vat_ids(text):
    """[(id, check digit ok | None, belongs to the recipient?)]"""
    out = []
    for m in re.finditer(r"(?<![A-Za-z0-9])(" + "|".join(VAT) + r")(?=[\s\-]?[A-Z0-9])", text):
        cc, tail = m[1], text[m.end():m.end() + 26].split("\n")[0]
        raw = re.split(r"\s{2,}|[|·;,/]", tail)[0].upper()
        buf, best = "", None
        if re.match(r"[\d ]+-?EX\b", raw): continue  # small-business number, not a VAT ID
        for ch in raw:
            if ch.isalnum(): buf += ch
            elif ch not in " .-": break
            if re.fullmatch(VAT[cc], buf): best = buf
        left = text[max(0, m.start() - 60):m.start()]
        lab = re.search(r"ust|vat|uid|tva|iva|btw|mwst|tax|umsatzsteuer", left, re.I)
        if not best or re.search(r"iban\W*$", left, re.I) or cc not in ("DE", "AT", "CH") and not lab: continue
        if len(re.sub(r"\W", "", raw)) > len(best) + 6 and not lab: continue
        if cc == "DE" and not lab and len(re.match(r"[\d ]*", raw)[0].replace(" ", "")) > 9: continue
        line = text[text.rfind("\n", 0, m.start()) + 1:m.start()]
        v, ok = cc + best, de_vat_ok(best) if cc == "DE" else at_vat_ok(best[1:]) if cc == "AT" else None
        if v not in [x[0] for x in out]: out.append((v, ok, bool(CUST.search(line[-45:]))))
    return out


NO_ID = r"(?:ust|umsatzsteuer|vat|tax|steuer|uid|mwst)[-. ]*(?:id|ident|nr|nummer|no\b|number|reg)"
R_NET = re.compile(r"netto|zwischensumme|zwischentotal|subtotal|sub-total|\bnet\b|excl|ohne (?:mwst|ust)|zzgl", re.I)
R_VAT = re.compile(r"\b(?:ust|u\.st|mwst|umsatzsteuer|mehrwertsteuer|vat|v\.a\.t|sales tax|tax)\b|\bmwst\.|\bust\.", re.I)
R_GROSS = re.compile(r"brutto|gesamtbetrag|rechnungsbetrag|rechnungstotal|anzahlungsbetrag|abschlagsbetrag|endbetrag|zahlbetrag|gesamtsumme|endsumme|rechnungssumme|zu zahlen|amount due|balance due|total due|grand total|invoice total|total amount|amount payable|\bgross\b|\btotal\b|\bgesamt\b|\bsumme\b", re.I)
R_TERMS = re.compile(r"skonto|discount|\btage[n]?\b|\bdays\b|innerhalb|\bwithin\b|verzug|mahngeb", re.I)
R_NUM = re.compile(r"(?:rechnungs?[-\s]*(?:nr|nummer|no|#)|\b(?:re|rg|rech)[-.]{0,2}\s?(?:nr|nummer)|beleg[-\s]?(?:nr|nummer)|invoice\s*(?:no|nr|number|num|id|ref|#)|bill\s*(?:no|number)|faktura[-\s]?(?:nr|nummer)?|(?:honorar|miet|schluss|abschlags|teil|werkstatt|sammel)rechnung(?:s?[-\s]*(?:nr|nummer))?)\b\s*[.:#]*\s*[:#]?", re.I)
R_NUM2 = re.compile(r"\b(?:rechnung|invoice|beleg|r e c h n u n g)\b\s*[:#]?(?:\s*(?:nummer|nr|no)\b\.?\s*:?)?", re.I)
R_NUM3 = re.compile(r"(?:^|\s{2,})(?:nr|no|nummer|number)\b\s*[.:]*\s*", re.I | re.M)
NUMV = r"((?:[A-Z]{1,4} )?(?=[A-Za-z\-/_.]{0,12}\d)[A-Za-z0-9][A-Za-z0-9\-/_.]{1,34})"


def near(lines, rx, val, bad=None):
    """Value right of a label on the same line, else below it in the same column (two lines at most)."""
    for n, l in enumerate(lines):
        for m in rx.finditer(l):
            r = re.match(r"\s{0,40}" + val + r"(?=$|[\s,;)])", l[m.end():])
            if r and not (bad and bad(r[1])): return r[1]
            if len(l[m.end():].strip()) and not re.match(r"\s{2,}", l[m.end():]): continue
            for below in [x for x in lines[n + 1:n + 4] if x.strip()][:2]:
                for t in re.finditer(r"\S+(?: \S+)*", below):
                    if abs(t.start() - m.start()) <= 5 or abs(t.end() - m.end()) <= 3:
                        r = re.match(val + r"(?=$|[\s,;)])", t[0])
                        if r and not (bad and bad(r[1])): return r[1]
    return None


R_SERVICE = re.compile(r"geliefert|ausführung|dispatched|\bdelivered\b|hire dates|montage am|leistungs?(?:datum|zeitraum|zeitpunkt|monat|zeit|tag)|liefer(?:datum|termin|tag|zeitraum|zeitpunkt)|lieferung (?:am|vom|erfolgte)|geliefert am|leistung (?:am|vom|erbracht)|ausgeführt am|abrechnungszeitraum|zeitraum|service (?:date|period)|delivery date|date of (?:supply|delivery|service)|delivered on|supply date|billing period|performed (?:on|between)|period", re.I)
R_SAME = re.compile(r"(?:leistungs|liefer)\w*[^.\n]{0,60}(?:entspricht|gleich|identisch|=)[^.\n]{0,30}rechnungsdatum|rechnungsdatum[^.\n]{0,40}(?:entspricht|gleich|=|ist zugleich|zugleich)[^.\n]{0,40}(?:leistungs|liefer)|(?:service|delivery|supply)[^.\n]{0,40}(?:same as|equals|corresponds to)[^.\n]{0,20}invoice date|invoice date[^.\n]{0,20}(?:is|=|equals)[^.\n]{0,20}(?:service|delivery|supply) date", re.I)
R_DUE = re.compile(r"fällig|spätestens|due (?:date|by|on)|\bdue\b|zahlbar bis|zahlungsziel|zu zahlen bis|bis zum|due (?:date|by|on)|payment due|payable by|pay by", re.I)
R_IDATE = re.compile(r"rechnungs-?datum|ausstellungsdatum|belegdatum|datum der rechnung|invoice date|issue date|date of issue|issued|\bdatum\b|\bdate\b|, den\b", re.I)


def extract(text):
    T = text.replace("\u00a0", " ").replace("\t", "    ")
    lines = [l for l in T.splitlines()]
    f = {"number": None, "date": None, "bad_date": False, "service": None, "service_same": bool(R_SAME.search(T)), "due": None, "net": None, "gross": None, "taxes": [], "vat_total": None}
    notnum = lambda v: bool(re.fullmatch(r"\d{1,2}[./]\d{1,2}[./](?:\d{2}|\d{4})?|(?:19|20)\d\d|[\d.]+,\d\d|\d", v)) or not re.search(r"\d", v)
    v = near(lines, R_NUM, NUMV, notnum) or near(lines, R_NUM2, NUMV, notnum) or near(lines[:40], R_NUM3, NUMV, notnum)
    if v: f["number"] = v.rstrip(".-/_")
    # dates by nearest label to the left, else the line above
    cand = []
    for n, l in enumerate(lines):
        for d, pos in dates(l):
            left = l[:pos]
            ctx = left if left.strip() else ""
            if not any(r.search(ctx[-48:]) for r in (R_SERVICE, R_DUE, R_IDATE)):
                for up in [x for x in reversed(lines[max(0, n - 3):n]) if x.strip()][:1]:
                    seg = [t[0] for t in re.finditer(r"\S+(?: \S+)*", up) if abs(t.start() - pos) <= 6 or t.start() <= pos <= t.end()]
                    if seg and any(r.search(seg[0]) for r in (R_SERVICE, R_DUE, R_IDATE)): ctx = seg[0]
            labs = [(x.end(), k) for k, r in (("service", R_SERVICE), ("due", R_DUE), ("date", R_IDATE)) for x in r.finditer(ctx)]
            kind = max(labs)[1] if labs else ("service" if re.search(r"\b(?:bis|to|-|–)\s*$", left) and any(c[1] == "service" and c[2] == n for c in cand) else None)
            if kind == "date" and labs and R_SERVICE.search(ctx[-40:]) and not re.search(r"rechnungs|invoice|issue", ctx[-25:], re.I): kind = "service"
            if kind == "date" and re.search(r"bestell|order|kunden seit|auftrag|geburts|angebot|quote", ctx[-30:], re.I): kind = "other"
            cand.append((d, kind, n))
    for k in ("date", "service", "due"):
        hit = [c[0] for c in cand if c[1] == k]
        if hit and hit[0] is None and k == "date": f["bad_date"] = True
        hit = [h for h in hit if h]
        if hit: f[k] = hit[0]
        if k == "service" and len(hit) > 1: f["service_end"] = hit[-1]
    if not f["date"] and not f["bad_date"]:
        free = [c for c in cand if c[1] is None and c[0]]
        if free: f["date"] = free[0][0]
    if not f["service"]:
        m = re.search("(?:" + R_SERVICE.pattern + r")[^\n]{0,25}?\b([A-Za-zäÄ]{3,9})\.?\s+(\d{4})\b", T, re.I)
        if m and m.groups()[-2].lower() in MON: f["service_month"] = f"{m.groups()[-2]} {m.groups()[-1]}"
    amounts(lines, f)
    f["ibans"], f["vat_ids"] = ibans(T), vat_ids(T)
    m = re.search(r"(?:steuer-?\s?(?:nummer|nr)|st\.?-?\s?nr|tax (?:no|number|id))[.:\s]*((?:\d{2,3}\s?/\s?\d{3,4}\s?/\s?\d{4,5})|\d{10,13})", T, re.I) or re.search(r"\b(\d{2,3}/\d{3,4}/\d{4,5})\b", T)
    ku = re.search(r"kleinunternehmer[- ]?(?:ident\w*|id)[^\n\d]{0,24}((?:[A-Z]{2}[ -]?)?\d[\d /-]{5,16}(?:EX)?)|\b([A-Z]{2}[ -]?[\dA-Z]{6,12}-?EX)\b", T, re.I)  # § 34a UStDV: own number of small businesses
    f["tax_no"] = m[1] if m else (ku[1] or ku[2]).strip() if ku else None
    cur = re.search(r"€|\bEUR\b|\bEuro\b", T) and "EUR" or re.search(r"\bCHF\b", T) and "CHF" or re.search(r"\bUSD\b|\$", T) and "USD" or re.search(r"\bGBP\b|£", T) and "GBP"
    f["currency"] = cur or None
    f["items"] = line_items(lines)
    f["says_19"] = bool(re.search(r"§\s*19\b[^\n]{0,60}(?:ustg|umsatzsteuergesetz)|kleinunternehmer(?:regelung|in)?\b", T, re.I))
    f["says_13b"] = bool(re.search(r"steuerschuldnerschaft des leistungsempf|§\s*13\s?b\b[^\n]{0,40}ustg|reverse[- ]charge", T, re.I))
    # § 33 UStDV sentence 3: no short invoice for §§ 3c (distance sales), 6a (intra-Community supplies) and 13b
    f["no_33"] = f["says_13b"] or bool(re.search(r"§§?\s*(?:3\s?c|6\s?a)\b|fernverk(?:auf|äufe)|versandhandel[^\n]{0,40}(?:eu|gemeinschaft)|innergemeinschaftliche[rn]? (?:lieferung|warenlieferung)|distance[- ]sale|intra[- ]community|one[- ]stop[- ]shop|\boss[- ](?:verfahren|scheme|registrier|regelung)", T, re.I))
    return f


def near_eq(a, b, tol="0.02"): return abs(a - b) <= Decimal(tol)


def amounts(lines, f):
    """Collect labelled candidates, then prefer the combination that is consistent in itself.
    Only when no combination adds up do the strongest labels stand, and the mismatch is reported."""
    net_c, gross_c, taxes, tot_vat = [], [], [], []
    tabular = less = False
    deposit = bool(re.search(r"anzahlungsrechnung|abschlagsrechnung|teilrechnung|deposit invoice|prepayment invoice", "\n".join(lines), re.I))
    f["deposit"] = deposit
    for n, l in enumerate(lines):
        low = l.lower()
        am = [money(x) for x in re.findall(AMT, l)]
        if not am:
            if l.strip():
                tabular = bool(re.search(r"mwst|ust|steuer|vat|tax", low) and re.search(r"netto|net\b|satz|rate|brutto|gross|warenwert", low))
                tabular = tabular and not re.search(r"menge|qty|quantity|preis|price|artikel|description|bezeichnung|leistung|\bpos\b|einheit|unit", low)
                less = bool(re.match(r"\s*(?:abzgl|abzüglich|less|anzahlung|deposit)", low))
            nxt = lines[n + 1] if n + 1 < len(lines) else ""
            if len(l) < 60 and re.fullmatch(r"\s*(?:€|EUR|CHF|USD|GBP|\$|£)?\s*" + AMT + r"\s*(?:€|EUR|CHF|USD|GBP)?\s*", nxt): am = [money(x) for x in re.findall(AMT, nxt)]
            else: continue
        if R_TERMS.search(low) and not re.search(r"gesamtbetrag|rechnungsbetrag|total due|amount due|zahlbetrag", low): continue
        if deposit and re.search(r"auftragswert|auftragssumme|gesamtauftrag|contract value", low): continue
        if re.search(r"lohnkosten|§ ?35a|bereits (?:gezahlt|bezahlt)|less |abzüglich|vorauszahlung|erhalten" if deposit else r"lohnkosten|§ ?35a|abschl[aä]g|anzahlung|deposit|bereits (?:gezahlt|bezahlt)|less |abzüglich|vorauszahlung|erhalten", low): continue
        if less: less = False; continue
        bare = re.sub(NO_ID, "", l, flags=re.I)
        rm = re.search(r"(\d{1,2}(?:[.,]\d{1,2})?)\s*%", l)
        rate = Decimal(rm[1].replace(",", ".")) if rm else None
        isvat, isnet, isgross = bool(R_VAT.search(bare)), bool(R_NET.search(l)), bool(R_GROSS.search(l))
        row = None
        if rate is not None and rate <= 30 and len(am) >= 2:
            for i in range(len(am) - 1):
                x, y = am[i], am[i + 1]
                z = am[i + 2] if i + 2 < len(am) else None
                if z is not None and near_eq(x + y, z) and abs(y) <= abs(x): row = (x, y); gross_c.append((1, z)); break
                if (isvat or tabular) and near_eq(x * rate / 100, y, "0.03"): row = (x, y); break
                if (isvat or tabular) and near_eq(y * rate / 100, x, "0.03") and x != y: row = (y, x); break
            if row is None and tabular and len(am) in (2, 3): row = (am[0], am[1])
            if row is None and isvat and len(am) == 2 and re.search(r"\bauf\b|\bvon\b|\bon\b|\bof\b", low): row = (max(am, key=abs), min(am, key=abs))
        if row: taxes.append({"rate": rate, "base": row[0], "tax": row[1]}); continue
        if tabular and rate is None and len(am) == 3 and near_eq(am[0] + am[1], am[2]): net_c.append((2, am[0])); tot_vat.append(am[1]); gross_c.append((2, am[2])); continue
        incl = bool(re.search(r"inkl|incl|enthalten|including|darin", low))
        strong = bool(re.search(r"brutto|rechnungsbetrag|gesamtbetrag|endbetrag|due|payable|grand|zu zahlen|zahlbetrag|gross|rechnungssumme|gesamtsumme|invoice total|zu überweisen", low))
        if isvat and rate is not None and not strong and not (isgross and incl) and not (isnet and not re.search(r"zzgl|zuzüglich|plus", low)): taxes.append({"rate": rate, "base": None, "tax": am[-1]})
        elif isvat and not isnet and not strong and not incl and not rate: tot_vat.append(am[-1])
        elif isvat and rate is not None and incl and not isgross: taxes.append({"rate": rate, "base": None, "tax": am[-1]})
        elif isnet and not re.search(r"brutto", low): net_c.append((2 if re.search(r"gesamt|summe|total|betrag|amount|wert|netto\b", low) else 1, am[-1]))
        elif isgross: gross_c.append((2 if strong else 1, am[-1]))
        elif re.search(r"\b(?:ust|mwst|vat)[-\s]?frei|zero[- ]rated", low): pass
    uniq = []
    for t in taxes:
        twin = next((u for u in uniq if u["rate"] == t["rate"] and u["tax"] == t["tax"]), None)
        if twin is None: uniq.append(t)
        elif twin["base"] is None: twin["base"] = t["base"]
    taxes = uniq
    vat = sum((t["tax"] for t in taxes), Decimal(0)) if taxes else tot_vat[-1] if tot_vat else None
    nets, grosses = [x for _, x in sorted(net_c, key=lambda c: -c[0])], [x for _, x in sorted(gross_c, key=lambda c: -c[0])]
    bases = sum((t["base"] for t in taxes), Decimal(0)) if taxes and all(t["base"] is not None for t in taxes) else None
    if bases is not None: nets.append(bases)
    net = gross = None
    if vat is not None:
        pick = next(((a, b) for a in nets for b in grosses if near_eq(a + vat, b)), None)
        if pick is None and taxes and len(taxes) == 1: pick = next(((b - vat, b) for b in grosses if near_eq((b - vat) * taxes[0]["rate"] / 100, vat, "0.03")), None)
        if pick is None and len(taxes) > 1:
            for t in taxes:
                pick = next(((a, b) for a in nets for b in grosses if near_eq(a + t["tax"], b) and near_eq(a * t["rate"] / 100, t["tax"], "0.03")), None)
                if pick: taxes = [t]; break
        if pick is None and taxes and not (nets and grosses):  # one label unknown: accept amounts that prove each other
            al = {money(x) for l in lines for x in re.findall(AMT, l)}
            pick = next(((a, b) for a in (nets or al) for b in (grosses or al) if a and near_eq(a + vat, b) and (len(taxes) > 1 or near_eq(a * taxes[0]["rate"] / 100, vat, "0.03"))), None)
        if pick: net, gross = pick
    if gross is None:
        best = max((w for w, _ in gross_c), default=0); hit = [x for w, x in gross_c if w == best]
        gross = hit[-1] if hit else None
    if net is None:
        best = max((w for w, _ in net_c), default=0); hit = [x for w, x in net_c if w == best and x != gross] or [x for w, x in net_c if w == best]
        net = hit[-1] if hit else bases
        if net is None and vat is not None: net = next((x for x in grosses if gross is not None and near_eq(x + vat, gross)), None)
    if gross is None and vat is None: gross = net
    f.update(net=net, gross=gross, taxes=taxes, vat_total=tot_vat[-1] if tot_vat else None)


def line_items(lines):
    """Rows whose last number is quantity x price. The column pair is learned from rows that multiply correctly;
    a row is only reported as wrong when it has the same shape as those rows."""
    num = re.compile(r"(?<![\w.,/'])-?\d{1,3}(?:[.,' ]\d{3})*(?:[.,]\d{1,5})?(?![\w/]|[.,]\d)|(?<![\w.,/'])-?\d+(?:[.,]\d{1,5})?(?![\w/]|[.,]\d)")
    def vals(tok):
        t = tok.replace(" ", "").replace("'", ""); out = set()
        m = re.fullmatch(r"(-?\d+)[.,](\d{3})", t)
        if m: out |= {Decimal(m[1] + m[2]), Decimal(m[1] + "." + m[2])}
        elif re.fullmatch(r"-?\d+(?:[.,]\d{1,5})?", t): out.add(Decimal(t.replace(",", ".")))
        else: out.add(money(t) if re.search(r"[.,]\d{2}$", t) else Decimal(re.sub(r"[.,](?=\d{3})", "", t).replace(",", ".")))
        return out
    rows, first, block = [], None, []
    for n, l in enumerate(lines):
        am = [money(x) for x in re.findall(AMT, l)]
        if first is not None and am: block.append((n, l, am[-1]))
        if re.search(r"%|\b(?:ust|mwst|vat|netto|brutto|summe|gesamt|total|subtotal|skonto|iban|zahlbar|übertrag)\b", l, re.I): continue
        x = list(num.finditer(re.sub(r"[€£$]\s?", lambda m: " " * len(m[0]), l)))
        if len(x) < 3 or not re.search(r"[A-Za-zÄÖÜäöü]{3}", l): continue
        tl = [i for i in range(len(x)) if re.search(r"[.,]\d{2}$", x[i][0])]
        if not tl: continue
        x = x[:tl[-1] + 1]
        if len(x) < 3: continue
        total = money(x[-1][0]); hit = None
        for j in range(len(x) - 2, 0, -1):
            for i in range(j - 1, -1, -1):
                if any(q * p != 0 and near_eq(q * p, total) for q in vals(x[i][0]) for p in vals(x[j][0])): hit = (len(x) - i, len(x) - j); break
            if hit: break
        if first is None: first = n; block = [(n, l, total)]
        rows.append({"n": n, "desc": re.sub(r"\s{2,}", " ", l).strip()[:60], "x": x, "total": total, "hit": hit, "end": x[-1].end()})
    good = [r for r in rows if r["hit"]]
    bad = []
    if good:
        shapes = [r["hit"] for r in good]; shape = max(set(shapes), key=shapes.count)
        ref = [r for r in good if r["hit"] == shape]
        heads = any(re.search(r"menge|anzahl|qty|quantity|hours|std", l, re.I) and re.search(r"preis|price|rate|satz", l, re.I) for l in lines)
        if len(ref) >= 2 or heads and len({len(r["x"]) for r in rows}) == 1:
            for r in rows:
                if r["hit"] or len(r["x"]) < shape[0]: continue
                q, pr = r["x"][-shape[0]], r["x"][-shape[1]]
                near_col = lambda k, tok: any(abs(g["x"][-k].end() - tok.end()) <= 4 for g in ref)
                if near_col(1, r["x"][-1]) and near_col(shape[1], pr) and near_col(shape[0], q) and re.search(r"[.,]\d{2}$", pr[0]):
                    bad.append({"desc": r["desc"], "qs": sorted(vals(q[0])), "price": min(vals(pr[0]), key=abs), "total": r["total"]})
    # amounts between the first item and the totals that are not recalculated rows (flat fees, discounts, carry-overs)
    own, extra = {r["n"] for r in rows}, []
    for n, l, v in block:
        if n in own: continue
        if R_NET.search(l) or R_GROSS.search(l) or R_VAT.search(l) and not re.search(r"rabatt|nachlass|discount", l, re.I): break
        extra.append(-abs(v) if re.search(r"rabatt|nachlass|abz[üu]g|discount|gutschrift|less\b|-\s?[\d.,]+\s*(?:€|EUR)?\s*$", l, re.I) else v)
    return {"rows": len(rows), "ok": len(good), "bad": bad, "extra": extra, "sum": sum((r["total"] for r in good), Decimal(0)) if good and len(good) == len(rows) else None}
