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
SUM = re.compile(r"rechnungswert|bruttowert|guthaben|\bihr preis|\bkosten\b|betrag|summe|gesamt|total|brutto(?!\w*preis)|netto(?!\w*preis)|endpreis|saldo|\bamount|\bsum\b|" + PAYS, re.I)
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
NETT = re.compile(r"netto|\bnet\b|\b(?:ohne|exkl|excl|zzgl|zuzüglich|before|without|plus)[a-z]*\.?\s*(?:der |die |[\d.,]+\s*%\s*)?(?:ust|mwst|umsatz|mehrwert|steuer|vat|tax)", re.I)
MONEY = r"((?:\d{1,3}(?:[.,' ]\d{3})+|\d+)[.,]\d{2})(?!\d|\s*%)"
BASIS = re.compile(r"\b(?:skontobasis|skontofähig|skontierbar|bemessungsgrundlage)[^\d\n]{0,30}?" + MONEY, re.I)
BASE = re.compile(r"(?:\b(?:auf|von|vom|aus|of|on)[ \t]+(?:[a-zäöüß]+[ \t]+){0,3}|\b(?:skontobasis|skontofähig|skontierbar|bemessungsgrundlage)[^\d\n]{0,30}?)" + MONEY, re.I)
# a base named in words: net, or something that is not simply the invoice total ("auf den Lohnanteil")
ONNET = re.compile(r"\b(?:auf|vom|von|on|of)\s+(?:[a-zäöüß-]+[ \t(]+){0,4}?(?:[a-zäöüß-]*netto|net\b|warenwert|(?:ohne|exkl|excl|vor|before|without|zzgl)[a-z]*\.?\s+(?:[a-z]+\.?\s+)?(?:mwst|ust|umsatz|mehrwert|steuer|vat|tax))|\b(?:skontobasis|skontofähig|skontierbar|bemessungsgrundlage|basis|grundlage)[^\d\n]{0,30}\b(?:netto|net\b|warenwert)", re.I)
LIMIT = re.compile(r"\b(?:auf|vom|von|on|of)[ \t]+(?:[a-zäöüß-]+[ \t(]+){1,4}?(?:ohne|abzüglich|abzgl\.?|außer|ausgenommen|exklusive|exkl\.?|zuzüglich|zzgl\.?|nach|excluding|excl\.?|except|without|less|after|before)[ \t]+(?!(?:der |die |des |of )?(?:gesetzl\w*\.? )?(?:mwst|ust|umsatz|mehrwert|steuer|vat|tax|\d|erhalt|rechnung|receipt|abzug))[a-zäöüß-]{3,}", re.I)
ONPART = re.compile(r"\b(?:auf|vom|von|on|of)[ \t]+(?:(?:den|das|dem|der|die|alle|the|unseren?)[ \t]+)?(?!gesamt|rechnung|brutto|end|zahl|total|invoice|gross|full|amount|betrag|summe|tag|day|woche|week|receipt|issue|erhalt|den\b|das\b|dem\b|der\b|die\b|the\b|unser|alle\b)[a-zäöüß-]{3,}", re.I)
SAVED = re.compile(r"(?:abzug|abzugsbetrag|abzgl\.?|abzüglich|ersparnis|nachlass|skontobetrag|minus|less|saving|deduction)\W*(?:EUR|€)?\W*$", re.I)
# a condition ("bei Zahlung nach dem ...") is no instruction to pay
CONDITION = re.compile(r"\b(?:bei|nach|ab)\s+(?:zahlung|überweisung|fälligkeit)\b|\bpayment\b", re.I)
PERCENT = re.compile(r"(\d{1,2}(?:[.,]\d{1,2})?)\s*(?:%|prozent|percent)(?!\s*(?:mwst|ust|umsatz|mehrwert|vat|tax))", re.I)
TERM = re.compile(r"(?:\btagen?|\bdays|monat\w*|\d{4})\s+(?:rein\s+)?net(?:to)?\W*(?:EUR|€)?\W*$|\bnet(?:to)?\s+\d+\s+(?:tage|days)\W*(?:EUR|€)?\W*$", re.I)
# the start of another offer, another concession, the saving line of an offer
OFFER = re.compile(r"\W*(?:alternativ\w*|wahlweise|ersatzweise|oder\b|bzw\b\.?|stattdessen|or\b|instead|(?:variante|option|möglichkeit|stufe|angebot)(?:\s+\w{1,2})?\b|\d\.\s)", re.I)
NEXT = re.compile(r"\s+(?=" + OFFER.pattern[3:] + r"|(?:und|and)\b)|\s*[,;/|]\s+|(?:(?<=EUR)|(?<=[€)])|(?<=[.,]\d\d)(?!\s*(?:EUR|€|%)))\s+", re.I)
OTHER = re.compile(r"rabatt|kulanz|nachlass|gutschrift|abschl", re.I)
PAYABLE = re.compile(r"\W*(?:zahlbetrag|zu zahlen|zahlbar|amount payable|bitte überweisen)", re.I)
SAVING = re.compile(r"\W*(?:abz|ersparnis|skontobetrag|nachlass|minus|less|saving)", re.I)
BARE = re.compile(r"\W*(?:abzug|abzugsbetrag|abzgl|abzüglich|ersparnis|nachlass|minus|less|saving|deduction)\W*(?:EUR|€)?\W*", re.I)
# "Skontobasis" alone on a line, its amount on the next one
BASELINE = re.compile(r"(?:" + OFFER.pattern + r")?[^\d\n]{0,20}\b(?:skontobasis|skontofähig|skontierbar|bemessungsgrundlage)[^\d\n]{0,30}", re.I)
# "vom Rechnungsbetrag:" names the base, it asks for no payment
OFBASE = re.compile(r"\b(?:auf|von|vom|aus|of|on)\s+(?:(?:den|das|dem|der|die|the)\s+)?(?:[a-zäöüß-]+[ (]+){0,2}?[a-zäöüß-]*(?:betrag|summe|wert|preis|total|amount|netto[a-z]*)\b(?:[ (]+(?:netto|brutto|net|gross|(?:inkl|incl|einschl|ohne|exkl|excl|zzgl|vor|before|without)[^:=,\d]*)\)?)?", re.I)
TERMNET = re.compile(r"(?:tagen?|days|monat\w*|\d{4})[\s,]+(?:rein\s+)?net(?:to)?\b|\bnet(?:to)?\s+(?:\d+|kasse)", re.I)
WHOLE = re.compile(PAYS + r"|endpreis|endbetrag|endsumme|saldo|rechnungsbetrag|rechnungssumme|zahlbetrag|zu zahlen|\bfinal|\bdue\b|payable", re.I)
PRICE = re.compile(r"(?:einzel|stück|listen|netto|brutto|grund|unit|list)[\s-]*(?:preis|price)", re.I)
WORD, CUR = re.compile(r"[A-Za-zÄÖÜäöü]{2}"), re.compile(r"EUR|CHF|USD|GBP")
C = Decimal("0.01")


def _signed(line, m):
    v = money(m.group().replace("\u00a0", " "))
    return -v if re.search(r"[-−–](?:€|EUR|\$)?\s?$", line[:m.start()]) and not re.search(r"\w[-−–]$", line[:m.start()]) or re.match(r"[-−](?!\w)", line[m.end():]) else v


def _offers(line):
    """Two complete offers on one line ("2 % Skonto: 17,71 EUR oder 3 % Skonto: 26,56 EUR") become two lines."""
    if len(PERCENT.findall(line)) < 2 or not SKONTO.search(line): return [line]
    def full(t):
        ends = [m.end(1) for m in BASE.finditer(t)]
        return PERCENT.search(t) and any(m.end() not in ends and not UNIT.match(t, m.end()) for m in AMOUNT.finditer(t))
    out, pos = [], 0
    for m in NEXT.finditer(line):
        left, right = line[pos:m.start()], line[m.end():]; amount = AMOUNT.search(right)
        if full(left) and full(right) and (m.group().isspace() or PERCENT.search(right[:amount.start()]) or re.match(r"\s*(?:EUR|€)?\s*\([^)]*%", right[amount.end():])): out.append(left); pos = m.end()
    return [t if SKONTO.search(t) else (h := OFFER.match(t)) and t[:h.end()] + " Skonto " + t[h.end():] or "Skonto " + t for t in out + [line[pos:]]]


def _block(lines, i, taken=()):
    """Up to three lines before line i that belong to one offer: heading, base, period. An amount of another kind, another concession, another offer or terms that belong to the amount above them (taken) end it."""
    out, own = [], SAVING.match(lines[i]) or SKONTO.search(lines[i]) and PERCENT.search(lines[i])
    for j in [] if OFFER.match(lines[i]) else range(i - 1, max(-1, i - 4), -1):
        l = lines[j]
        if j in taken: break
        ends = [m.end(1) for m in BASE.finditer(l)]; saving = SAVING.match(l)
        if any(m.end() not in ends and not UNIT.match(l, m.end()) for m in AMOUNT.finditer(l)) and (own or not saving): break
        if OTHER.search(l) and not SKONTO.search(l) or (saving or PERCENT.search(l)) and any(map(PERCENT.search, out)): break      # the rate is known, what stands above is an earlier offer
        out.insert(0, l)
        if OFFER.match(l): break
    return "\n".join(out)


def _below(lines, i):
    """Up to two lines after line i that still belong to its offer."""
    out = []
    if i and OTHER.search(lines[i - 1]) and not SKONTO.search(lines[i - 1]): return ""
    for l in lines[i + 1:i + 3]:
        ends = [m.end(1) for m in BASE.finditer(l)]
        if OFFER.match(l) or OTHER.search(l) and not SKONTO.search(l) or any(m.end() not in ends and not UNIT.match(l, m.end()) for m in AMOUNT.finditer(l)): break
        if PERCENT.search(l) and any(map(PERCENT.search, out)): break
        out.append(l)
    return "\n".join(out)


def _amounts(lines, totals=()):
    """[(role, amount, names a rate, label, line before it, line after it, lines before, lines after)]: a run of amounts without words between them is one table row, its name belongs to the last one."""
    out, amt = [], [bool(AMOUNT.search(l)) for l in lines]
    taken = set()
    for i, l in enumerate(lines):
        if amt[i] and not BASIS.search(l) and (SAVING.match(t := l[m.end():] if (m := OFFER.match(l)) else l) or SKONTO.search(l) or PAYABLE.match(t) and abs(_signed(l, AMOUNT.search(l))) not in totals) and not PERCENT.search(l + "\n" + _block(lines, i, taken)) and PERCENT.search(_below(lines, i)): taken.add(next(j for j in (i + 1, i + 2) if PERCENT.search(lines[j])))
        row, pos = [], 0
        for m in AMOUNT.finditer(l):
            if UNIT.match(l, m.end()) or re.fullmatch(r"[0-3]?\d\.[01]\d", m.group()) and l[m.end():m.end() + 1] == ".": continue      # a unit or a date like 05.12.
            label = l[pos:m.start()]; pos = m.end()
            if row and not re.search("[=:]", label) and not WORD.search(CUR.sub("", label)): label, row[-1][0] = row[-1][0], ""
            row.append([label, _signed(l, m), l[:m.start()], l[m.end():]])
        # "Rechnungsbetrag" on one line and its amount alone on the next; columns of names followed by columns of amounts stay unnamed
        if len(row) == 1 and i and not amt[i - 1] and not re.search(r"[A-Za-zÄÖÜäöü]{4}", l) and not (i + 1 < len(lines) and amt[i + 1] and not re.search(r"[A-Za-zÄÖÜäöü]{4}", lines[i + 1])): row[0][0] = lines[i - 1]
        for n, (label, v, before, after) in enumerate(row):
            prev, below = "" if n else _block(lines, i, taken), "" if n + 1 < len(row) else _below(lines, i)
            if TERM.search(label): label, before, after, prev, below = "zu zahlen", "", "", "", ""       # "30 Tage netto" asks for the full amount
            r = list(ROLE.finditer(INCL.sub(" ", TAXNOTE.sub(" ", label)))); out.append(("other" if PRICE.search(label) else r[-1].lastgroup if r else "", v, "%" in label, label, before, after, prev, below))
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


def _worded(text, net):
    """The base when the text names the net amount in words."""
    return [abs(net)] if net and ONNET.search(text) else []


def _vague(text, base):
    """The text names a base that is not simply the net or gross total ("auf den Lohnanteil", "vom Gesamtbetrag ohne Versand"), so a match with a total proves nothing."""
    text = TERMNET.sub(" ", text)
    return bool(LIMIT.search(text) or not base and (NETT.search(text) or ONPART.search(text)))


def _discount(w, label, before, after, prev, below, totals, net):
    """Cash discount at an amount. None = not about one, True = its base, ("ok", rate, base) = right as calculated that way, ("ok", None, None) = plausible, but no rate found,
    (rate, base, saving, payable) = as it should be, "?" = does not add up, but not sure enough to say how."""
    label = label[m.end():] if (m := OFFER.match(label)) else label      # "Alternativ: Abzug" is a deduction like any other
    first = False; near = after[:next((m.start() for m in AMOUNT.finditer(after) if not UNIT.match(after, m.end())), None)]      # up to the next amount
    if not PERCENT.search("\n".join((prev, before + label + near))) and (SKONTO.search(label) or BARE.fullmatch(label)) and PERCENT.search(below): prev, first = below, True       # the terms follow the amount
    source = next((t for t in (label, before, prev, near) if SKONTO.search(t)), None)
    if source is None and SAVED.search(label) and not OTHER.search(label) and SKONTO.search(below) and totals and w <= max(totals) / 10: return "ok", None, None      # not clear whose deduction it is: named to the reader
    if totals and not PERCENT.search(before + label + near) and PAYABLE.match(label) and SKONTO.search(below) and (p := PERCENT.search(below)):      # "Zahlbetrag 867,65" above its terms; if it does not fit it is read like any other total
        r = Decimal(p[1].replace(",", ".")) / 100; num = [abs(money(x)) for x in BASE.findall(below)[:1]]; b = num or _worded(below, net)
        for t in totals:
            if w == t - ((b or [t])[0] * r).quantize(C, ROUND_HALF_UP): return ("ok", r, (b or [t])[0]) if num or not _vague(below, b) else ("ok", None, None)
        if b and w not in totals and not PERCENT.search(prev): return "?"
    if source is None or not totals: return None
    cent = lambda x: x.quantize(C, ROUND_HALF_UP); line = before + label + near; asks = CONDITION.sub(" ", OFBASE.sub(" ", label))
    if SAVED.search(label) and PERCENT.search(label): asks = re.split(r"[:=]", asks)[-1]
    own, saved, pays = SKONTO.search(label), SAVED.search(label), FINAL.search(asks) or QUAL.search(asks)
    if source is prev and not BARE.fullmatch(label): saved = None       # "Sondernachlass" below the payment terms is another matter
    result = PERCENT.search(label) and (saved or re.search(r"=\W*$", label) or (w <= max(totals) / 10 or pays or re.search(r":\W*$", label)) and w not in totals and w != abs(net or 0) and not AMOUNT.search(after))       # "2 % Skonto vom Rechnungsbetrag: 17,71" ends with the discount, "2 % Skonto auf 744,00" with the base
    if not result and (re.search(r"skontofähig|skontierbar|skontobasis|bemessungsgrundlage", label, re.I) or re.search(r"\b(?:auf|vom|aus|on)(?:\s+[\wäöüß]+){0,3}\W*$|%\s*(?:skonto\s+)?(?:von|of)\W*$", label, re.I) and SKONTO.search(before + label)): return True if w <= max(totals) else "?"
    rate = next((Decimal(x[-1].replace(",", ".")) / 100 for x in (PERCENT.findall(t) for t in (label, near, before, prev)) if x), None)
    if rate is None:
        if any(b - cent(b / 10) <= w < b for b in totals) and not saved or w <= cent(max(totals) / 10) and not pays: return "ok", None, None
        return "?" if own or saved else None
    # the base: named in the line, in the lines before or after it, else the invoice total
    behind = next((m for m in BASE.finditer(after) if m.start(1) == len(near)), None) if own or SKONTO.search(near) else None
    here = [behind[1]] if behind else BASE.findall(before)[-1:]; there = BASE.findall(prev)[:1] if first else BASE.findall(prev)[-1:] or BASIS.findall(below)[:1]
    base = [abs(money(x)) for x in here or there] or _worded(line + "\n" + prev, net)
    for b in base or totals:
        save = cent(b * rate); left = {t - save for t in totals} | ({cent(b * (1 - rate))} if b in totals else set())      # a named base is not the amount to pay
        if NETT.search(ONNET.sub(" ", OFBASE.sub(" ", label))) and net and w == abs(net) - cent(abs(net) * rate) and not saved: return "ok", rate, abs(net)
        if w in left and not saved or w == save and not pays:
            return ("ok", rate, b) if here or there or not _vague(line + "\n" + prev, base) else ("ok", None, None)
    if not (own or saved or source is prev and CONDITION.search(label) or behind and SKONTO.search(near) or source is before and (base or PERCENT.search(label))): return None
    if source is prev or not PERCENT.search(line) or base and not here or len(set(PERCENT.findall(line))) > 1 or NETT.search(label): return "?"
    b = (base or totals)[0]; return rate, b, cent(b * rate), totals[0] - cent(b * rate)


def compare(xml, vis, text):
    lines = [c for l in text.splitlines() for c in (CLAUSE.split(l) if PAST.search(l) else re.split(r";\s", l)) if c and c.strip()]
    lines = [l + " " + lines[i + 1].strip() if BASELINE.fullmatch(l) and i + 1 < len(lines) and re.fullmatch(r"\W*(?:EUR|€)?\s*" + AMOUNT.pattern + r"\s*(?:EUR|€)?\W*", lines[i + 1]) else l for i, l in enumerate(lines) if not (i and BASELINE.fullmatch(lines[i - 1]) and re.fullmatch(r"\W*(?:EUR|€)?\s*" + AMOUNT.pattern + r"\s*(?:EUR|€)?\W*", l))]
    lines = [o for l in lines for o in _offers(l)]
    gone = lambda l: PAST.search(FIXED.sub(" ", l)); now, past = [l for l in lines if not gone(l)], [l for l in lines if gone(l)]
    totals = list(dict.fromkeys(abs(x) for x in (xml["gross"], xml.get("payable")) if x))
    res, a = {}, _amounts(now, totals); old = [r[1] for r in _amounts(past)]; credit = xml.get("type") in ("381", "384", "389")
    of = lambda *r: [x[1] for x in a if x[0] in r]
    net, gross, due = xml["net"], xml["gross"], xml.get("payable")
    cash = lambda r: _discount(abs(r[1]), *r[3:], totals, net)
    fits = lambda s: s is True or bool(s) and s[0] == "ok"
    a = [r for r in a if not SKONTO.search(r[3]) and not fits(cash(r))]      # an amount with a cash discount is never read as the total itself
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
    extra, terms = [], []
    for r in _amounts([l for l in lines if not OLD.search(l)], totals):
        role, v, pct, label = r[:4]; w, nett = abs(v), NETT.search(label); final_name = FINAL.search(label) or QUAL.search(label) and not nett
        saving = cash(r)
        if saving and saving is not True and fits(saving): terms.append((w,) + saving[1:])
        if saving and not fits(saving): res.setdefault("skonto", ("skonto", (w,) + (saving if saving != "?" else (None,) * 4))); continue
        if saving or PRICE.search(label) and not re.search(r"gesamt|end|total", label, re.I) or SUB.search(label) and (not final_name or w in explained): continue
        if FOREIGN.search(label) and not FINAL.search(CONDITION.sub(" ", label)) and not QUAL.search(label): continue
        if w in ((final | (rate if pct and not WHOLE.search(label) else set())) if final_name and not nett else explained): continue
        if None not in (gross, due) and w == abs(gross - due) != 0 and re.search(r"\bzahlung|\bpayment", label, re.I) and not re.search(r"bitte|please|zahlbar|von|höhe", label, re.I): continue      # a payment received
        if w >= big > 0 and w not in explained: extra.append(w)
        if not (final_name or SUM.search(label) and (w >= big > 0 or not PART.search(label))): continue
        k = "net" if nett else "payable" if role == "due" and "payable" in res else "gross"
        if xml.get(k) is not None and res.get(k, ("same",))[0] in ("same", "seen", None): res[k] = ("open", v)
    xi = [re.sub(r"\s", "", b).upper() for b in xml["ibans"]]
    if xi and vis["ibans"]: res["iban"] = _iban(xi, vis["ibans"], now)
    out = {k: (st, xml["ibans"] and xi[0] if k == "iban" else xml.get(k), pdf) for k, (st, pdf) in res.items()}
    if extra: out["extra"] = ("extra", None, sorted(set(extra), reverse=True)[:3])       # large amounts the XML does not know, named to the reader in any case
    if terms or "skonto" not in out and any(map(SKONTO.search, lines)): out["terms"] = ("terms", None, list(dict.fromkeys(terms))[:4])       # how each cash discount was calculated, so that the reader can follow it
    return out
