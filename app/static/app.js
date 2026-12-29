"use strict";
(() => {
const T = {
 de: {v: {block: "Nicht buchen, erst klären", review: "Kurz ansehen", clean: "Keine Ausnahme gefunden"}, p: {block: "Klären", review: "Ansehen", clean: "OK", run: "läuft", err: "Fehler"}, ex: n => n === 1 ? "1 Ausnahme" : n + " Ausnahmen", free: "Bereit für Ihre Freigabe", wait: "Rechnung wird gelesen und nachgerechnet …", passed: n => n + " Punkte ohne Auffälligkeit", sure: "Sicherheit des Modells", rule: "nachgerechnet", src: "Gelesener Text", ocr: "Per Texterkennung gelesen. Bitte Beträge kurz mit dem Original vergleichen.",
  csv: "Prüfliste als CSV", datev: "Buchungsstapel (DATEV-Format)", mail: "Korrekturanfrage kopieren", copied: "Kopiert", own: "Eigene Rechnung prüfen", up: "1.000 Rechnungen im Monat prüfen, als Stapel, mit IBAN-Stammdaten und DATEV-Export.", upb: "Starter für 29 € netto im Monat", left: (u, l) => u + " von " + l + " Prüfungen heute genutzt", quota: (u, l) => u.toLocaleString("de") + " von " + l.toLocaleString("de") + " Prüfungen in diesem Monat genutzt", net: "Keine Verbindung. Bitte noch einmal versuchen.", nomodel: "Die KI-Prüfung war nicht erreichbar. Rechenprüfungen sind vollständig, die übrigen Punkte bitte selbst ansehen. Diese Prüfung wurde nicht gezählt.",
  fx: {pass: "Formatprüfung bestanden", core: "Kernregeln der EN 16931 erfüllt", fail: "Formatprüfung nicht bestanden", none: "Für dieses Profil gibt es keine KoSIT-Regeln", notinvoice: "Kein vollständiges Rechnungsprofil", down: "Formatprüfung gerade nicht erreichbar"}, fxn: f => (f.name || "Unbekanntes Profil") + (f.state === "pass" || f.state === "fail" ? ". Geprüft mit dem offiziellen KoSIT-Validator, Regelstand 31.08.2026." + (f.scope === "core" ? " Zusatzregeln dieses Profils sind nicht enthalten." : "") : ". Der Inhalt wurde trotzdem geprüft."), fxe: (e, w) => [e ? e + " Fehler" : "", w ? w + (w === 1 ? " Hinweis" : " Hinweise") : ""].filter(Boolean).join(", "), fxw: n => n === 1 ? "1 Hinweis anzeigen" : n + " Hinweise anzeigen", orig: "Regeltext: ", at: "Stelle: ", times: n => " (" + n + "-mal)", see: "Rechnung lesbar anzeigen", print: "Drucken oder als PDF speichern",
  w: {type: {380: "Rechnung", 381: "Rechnungsgutschrift", 384: "Rechnungskorrektur", 389: "Gutschrift durch den Leistungsempfänger", 326: "Teilrechnung", 875: "Abschlagsrechnung", 876: "Abschlagsrechnung", 877: "Schlussrechnung"}, code: "Rechnungsart ", unit: {H87: "Stk", C62: "Stk", EA: "Stk", XPP: "Stk", HUR: "Std", DAY: "Tage", MON: "Monate", KGM: "kg", GRM: "g", LTR: "l", MTR: "m", MTK: "m²", MTQ: "m³", KMT: "km", KWH: "kWh", LS: "pauschal", MIN: "Min"}, incl: x => (x[0] === "-" ? "darin Nachlass " : "darin Zuschlag "), of: " auf ", from: "Von", to: "An", vat: "USt-IdNr. ", tax: "Steuernummer ", number: "Rechnungsnummer", date: "Rechnungsdatum", service: "Leistung", due: "Fällig am", ref: "Käuferreferenz", desc: "Bezeichnung", qty: "Menge", price: "Einzelpreis", total: "Gesamt", net: "Netto", adj: "Zu- und Abschläge", tv: "Umsatzsteuer", gross: "Brutto", payable: "Zu zahlen", holder: "Kontoinhaber", terms: "Zahlungsbedingungen", note: "Hinweis", more: n => "Weitere " + n + " Positionen stehen in der Datei."},
  dup: "Doppelte Rechnung", dupm: "Diese Rechnungsnummer dieses Lieferanten wurde hier schon geprüft.", dupa: "Auf doppelte Buchung oder Zahlung prüfen.", many: "Kostenlos sind 5 Rechnungen auf einmal möglich. Die ersten 5 werden geprüft.", empty: "Bitte eine Rechnung hochladen oder Text einfügen.", big: "Die Datei ist größer als 8 MB.", none: "Kein Beleg für den Export ausgewählt. Rechnungen mit Klärungsbedarf werden nicht exportiert.", skip: n => n + " Rechnung(en) mit Klärungsbedarf wurden ausgelassen.", capt1: "Die eingetragenen Werte gehören zu genau einer Rechnung. Bitte nur diese eine Datei auswählen oder das Feld „Bereits erfasste Werte“ leeren.", captbad: "Die erfassten Werte sind kein gültiges JSON. Beispiel: {\"number\": \"2026-1147\", \"gross\": \"1493.60\"}", notin: "Nicht beurteilt: vereinbarte Rabatte und Boni, Aufbewahrungshinweis bei Arbeiten am Grundstück, Pflichtwort „Gutschrift“ bei Abrechnung durch den Empfänger, Bestellung und Lieferung.", saved: "Gespeichert", bad: "Die Datei enthält keine gültigen Regeln.",
  hello: "Guten Tag,", m1: n => "zu Ihrer Rechnung " + (n || "") + " benötigen wir eine Berichtigung. Bitte ergänzen oder korrigieren Sie:", m2: "Bis dahin können wir die Rechnung leider nicht buchen und bezahlen. Vielen Dank für Ihre Unterstützung.", bye: "Mit freundlichen Grüßen", c: "Neuer Mandant", name: "Name des neuen Mandanten:", del: "Diesen Mandanten mit seinen Regeln löschen?", one: "Mehrere Mandanten gehören zum Plan Kanzlei."},
 en: {v: {block: "Do not post, clarify first", review: "Take a quick look", clean: "No exception found"}, p: {block: "Clarify", review: "Review", clean: "OK", run: "running", err: "Error"}, ex: n => n === 1 ? "1 exception" : n + " exceptions", free: "Ready for your approval", wait: "Reading and recalculating the invoice …", passed: n => n + " points without findings", sure: "Model confidence", rule: "calculated", src: "Text as read", ocr: "Read with text recognition. Please compare the amounts with the original.",
  csv: "Review list as CSV", datev: "Posting batch (DATEV format)", mail: "Copy correction request", copied: "Copied", own: "Check your own invoice", up: "Check 1,000 invoices a month, in batches, with supplier IBAN list and DATEV export.", upb: "Starter for €29 net a month", left: (u, l) => u + " of " + l + " checks used today", quota: (u, l) => u.toLocaleString("en") + " of " + l.toLocaleString("en") + " checks used this month", net: "No connection. Please try again.", nomodel: "The AI check was not reachable. The arithmetic is complete, please look at the other points yourself. This check was not counted.",
  fx: {pass: "Format check passed", core: "Core rules of EN 16931 met", fail: "Format check failed", none: "The KoSIT validation has no rules for this profile", notinvoice: "Not a complete invoice profile", down: "Format check not reachable just now"}, fxn: f => (f.name || "Unknown profile") + (f.state === "pass" || f.state === "fail" ? ". Checked with the official KoSIT validator, rules of 31 Aug 2026." + (f.scope === "core" ? " Additional rules of this profile are not included." : "") : ". The content was checked all the same."), fxe: (e, w) => [e ? e + (e === 1 ? " error" : " errors") : "", w ? w + (w === 1 ? " notice" : " notices") : ""].filter(Boolean).join(", "), fxw: n => n === 1 ? "Show 1 notice" : "Show " + n + " notices", orig: "Rule text: ", at: "Place: ", times: n => " (" + n + " times)", see: "Show readable invoice", print: "Print or save as PDF",
  w: {type: {380: "Invoice", 381: "Credit note", 384: "Corrected invoice", 389: "Self-billed invoice", 326: "Partial invoice", 875: "Partial invoice", 876: "Partial invoice", 877: "Final invoice"}, code: "Document type ", unit: {H87: "pcs", C62: "pcs", EA: "pcs", XPP: "pcs", HUR: "h", DAY: "days", MON: "months", KGM: "kg", GRM: "g", LTR: "l", MTR: "m", MTK: "m²", MTQ: "m³", KMT: "km", KWH: "kWh", LS: "flat rate", MIN: "min"}, incl: x => (x[0] === "-" ? "including allowance " : "including charge "), of: " on ", from: "From", to: "To", vat: "VAT ID ", tax: "Tax number ", number: "Invoice number", date: "Invoice date", service: "Supply", due: "Due", ref: "Buyer reference", desc: "Description", qty: "Quantity", price: "Unit price", total: "Total", net: "Net", adj: "Allowances and charges", tv: "VAT", gross: "Gross", payable: "Amount due", holder: "Account holder", terms: "Payment terms", note: "Note", more: n => n + " more lines are in the file."},
  dup: "Duplicate invoice", dupm: "This supplier's invoice number has already been checked here.", dupa: "Check for a double posting or payment.", many: "5 invoices at once are free. The first 5 will be checked.", empty: "Please upload an invoice or paste its text.", big: "The file is larger than 8 MB.", none: "No document selected for export. Invoices that need clarification are not exported.", skip: n => n + " invoice(s) that need clarification were left out.", capt1: "The values you entered belong to exactly one invoice. Please choose only that file, or clear the field for captured values.", captbad: "The captured values are not valid JSON. Example: {\"number\": \"NW-20418\", \"gross\": \"1504.00\"}", notin: "Not assessed: agreed discounts and bonuses, special notices for property work and self-billing, order and delivery.", saved: "Saved", bad: "The file does not contain valid rules.",
  hello: "Hello,", m1: n => "we need a correction for your invoice " + (n || "") + ". Please add or correct:", m2: "Until then we cannot post and pay the invoice. Thank you for your help.", bye: "Kind regards", c: "New client", name: "Name of the new client:", del: "Delete this client and its rules?", one: "Several clients are part of the Bureau plan."}};
const h = (tag, props, ...kids) => { const e = document.createElement(tag); for (const [k, v] of Object.entries(props || {})) { if (k === "on") for (const [n, f] of Object.entries(v)) e.addEventListener(n, f); else if (k === "class") e.className = v; else if (v !== null && v !== undefined && v !== false) e.setAttribute(k, v === true ? "" : v); } for (const c of kids.flat()) if (c !== null && c !== undefined && c !== false) e.append(c); return e; };
const NS = "http://www.w3.org/2000/svg";
const meter = p => { const s = document.createElementNS(NS, "svg"), r = document.createElementNS(NS, "rect"); s.setAttribute("viewBox", "0 0 100 10"); s.setAttribute("preserveAspectRatio", "none"); r.setAttribute("width", Math.round(p * 100)); r.setAttribute("height", 10); s.append(r); return h("span", {class: "meter", "aria-hidden": "true"}, s); };
const save = (blob, name) => { const a = h("a", {href: URL.createObjectURL(blob), download: name}); document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 5000); };
const nrm = s => (s || "").toLowerCase().replace(/[^a-z0-9]/g, "");
const ls = {get: (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } }, set: (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); return true; } catch { return false; } }};

// ---- optional opt-in Google Ads conversion measurement (TDDDG § 25 Abs. 1 / DSGVO Art. 6 Abs. 1 lit. a)
const gads = {id: document.body.dataset.gadsId || "", check: document.body.dataset.gadsCheck || "", purchase: document.body.dataset.gadsPurchase || "", loaded: false, pending: []};
function gadsLoad() {
 if (!gads.id || gads.loaded) return;
 gads.loaded = true;
 window.dataLayer = window.dataLayer || [];
 window.gtag = function() { window.dataLayer.push(arguments); };
 window.gtag("consent", "default", {ad_storage: "granted", ad_user_data: "granted", ad_personalization: "denied", analytics_storage: "denied"});
 window.gtag("js", new Date());
 window.gtag("config", gads.id, {allow_google_signals: false, allow_ad_personalization_signals: false});
 const s = document.createElement("script"); s.async = true; s.src = "https://www.googletagmanager.com/gtag/js?id=" + encodeURIComponent(gads.id); document.head.append(s);
 while (gads.pending.length) { const ev = gads.pending.shift(); window.gtag("event", "conversion", ev); }
}
function gadsEvent(label, extra) {
 if (!gads.id || !label) return;
 let c = null; try { c = localStorage.getItem("erk_ads_consent"); } catch {}
 if (c !== "granted") return;
 const p = Object.assign({send_to: gads.id + "/" + label}, extra || {});
 if (!gads.loaded) { gads.pending.push(p); gadsLoad(); } else if (window.gtag) window.gtag("event", "conversion", p);
}
(() => {
 if (!gads.id) return;
 const bar = document.getElementById("erk-consent");
 let c = null; try { c = localStorage.getItem("erk_ads_consent"); } catch {}
 if (c === "granted") gadsLoad();
 else if (c !== "denied" && bar) bar.hidden = false;
 document.querySelectorAll("[data-consent]").forEach(b => b.addEventListener("click", () => {
  const v = b.dataset.consent;
  try { localStorage.setItem("erk_ads_consent", v); } catch {}
  if (bar) bar.hidden = true;
  if (v === "granted") gadsLoad();
  else if (window.gtag) window.gtag("consent", "update", {ad_storage: "denied", ad_user_data: "denied", ad_personalization: "denied", analytics_storage: "denied"});
 }));
 document.querySelectorAll("[data-consent-open]").forEach(b => b.addEventListener("click", () => { if (bar) bar.hidden = false; }));
 const pe = document.querySelector("[data-purchase-value]");
 if (pe && gads.purchase) gadsEvent(gads.purchase, {value: Number(pe.dataset.purchaseValue), currency: "EUR", transaction_id: pe.dataset.purchaseTx || ""});
})();

document.querySelectorAll("[data-tool]").forEach(root => {
 const lang = root.dataset.lang, t = T[lang], ws = !!root.dataset.workspace, out = root.querySelector("[data-out]"), form = root.querySelector("form"), file = root.querySelector("[data-file]"), drop = root.querySelector("[data-drop]"), text = root.querySelector("[data-text]"), known = root.querySelector("[data-known]"), capt = root.querySelector("[data-captured]");
 let items = [], cur = null, busy = false;
 const seen = new Set();
 const show = (...n) => out.replaceChildren(...n.filter(Boolean));
 const message = (m, up) => h("div", {}, h("p", {class: "msg", role: "alert"}, m), up ? upsell() : null);
 const upsell = () => { const id = lang === "de" ? "preise" : "pricing"; return h("div", {class: "up"}, h("p", {}, t.up), h("a", {class: "btn", href: document.getElementById(id) ? "#" + id : (lang === "de" ? "/de#preise" : "/#pricing")}, t.upb)); };

 const finding = f => h("li", {class: f.status}, h("i", {}), h("div", {}, h("b", {}, f.label), f.value ? h("span", {class: "val"}, f.value) : null, h("span", {}, f.message), f.action && f.status !== "ok" ? h("span", {class: "do"}, "→ " + f.action) : null,
  h("span", {class: "meta"}, f.p !== null && f.p !== undefined ? [meter(conf(f)), t.sure + " " + Math.round(conf(f) * 100) + " %"] : f.source === "model" || f.key === "skonto" ? "" : t.rule, f.ref ? (f.source === "model" && (f.p === null || f.p === undefined) ? "" : " · ") + f.ref : "")));
 const conf = f => f.status === "ok" || f.key === "doc" || f.key === "vat_case" || f.key === "bank_change" ? f.p : f.status === "info" ? Math.max(f.p, 1 - f.p) : Math.max(f.p, 1 - f.p);
 const mailText = r => [t.hello, "", t.m1(r.fields.number), "", ...r.asks.map(a => "– " + a), "", t.m2, "", t.bye].join("\n");

 async function duplicate(r) {
  const n = nrm(r.fields.number), s = nrm(r.fields.vat_id || r.fields.supplier); if (!n || !s) return;
  let k = s + "|" + n;
  if (window.crypto && crypto.subtle) k = Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode("bs|" + k)))).slice(0, 12).map(b => b.toString(16).padStart(2, "0")).join("");
  const journal = ws ? ls.get("bs_seen", []) : [];
  if (seen.has(k) || journal.includes(k)) { r.findings.unshift({key: "dup", status: "fail", label: t.dup, value: r.fields.number, message: t.dupm, action: t.dupa, p: null}); r.verdict = "block"; r.fails++; }
  seen.add(k); if (ws && !journal.includes(k)) ls.set("bs_seen", [...journal, k].slice(-20000));
 }

 function detail(it) {
  if (it.error) return message(it.error, it.code === "free_limit" || it.code === "quota");
  if (!it.r) return h("div", {class: "wait"}, h("p", {}, t.wait), h("div", {class: "bar"}));
  const r = it.r, fr = r.format && r.findings.find(f => f.key === "format"), list = r.findings.filter(f => f !== fr), bad = list.filter(f => f.status === "fail" || f.status === "warn"), rest = list.filter(f => f.status === "ok" || f.status === "info"), n = r.fails + r.warns;
  const ta = r.asks.length ? h("button", {class: "btn sm", type: "button", on: {click: async e => { const m = mailText(r); try { await navigator.clipboard.writeText(m); } catch { const a = h("textarea", {}, m); document.body.append(a); a.select(); document.execCommand("copy"); a.remove(); } e.target.textContent = t.copied; setTimeout(() => e.target.textContent = t.mail, 1800); }}}, t.mail) : null;
  return h("div", {}, h("div", {class: "verdict " + r.verdict}, h("b", {}, t.v[r.verdict]), h("span", {}, n ? t.ex(n) : t.free)),
   format(r.format, fr),
   r.model_ok ? null : h("p", {class: "msg"}, t.nomodel), r.ocr ? h("p", {class: "msg"}, t.ocr) : null,
   bad.length ? h("ul", {class: "rows"}, bad.map(finding)) : null, h("details", {class: "passed", open: !n}, h("summary", {}, t.passed(rest.length)), h("ul", {class: "rows"}, rest.map(finding)), h("p", {class: "fine"}, t.notin)),
   h("div", {class: "acts"}, ta, h("button", {class: "btn ghost sm", type: "button", on: {click: () => csv(items.filter(i => i.r))}}, t.csv), ws ? h("button", {class: "btn ghost sm", type: "button", on: {click: datev}}, t.datev) : null),
   view(r.view, !!root.dataset.open),
   r.sample && r.text ? h("details", {class: "src", open: true}, h("summary", {}, t.src), h("pre", {}, r.text)) : null,
   r.quota ? h("p", {class: "quota"}, (ws ? t.quota : t.left)(r.quota.used, r.quota.limit)) : null, ws ? null : upsell());
 }
 // ---- e-invoices: result of the format check and a readable view of the XML data
 function format(f, row) {
  if (!f) return null;
  const bad = f.items.filter(i => i.level === "error"), rest = f.items.filter(i => i.level !== "error");
  const li = i => h("li", {}, h("code", {}, i.code), (lang === "de" && i.de ? i.de : i.text) + (i.n > 1 ? t.times(i.n) : ""), lang === "de" && i.de ? h("small", {}, t.orig + i.text) : null, i.where ? h("small", {}, t.at + i.where) : null);
  return h("div", {class: "fmt " + (f.state === "pass" ? "pass" : f.state === "fail" ? "fail" : "none")}, h("h3", {}, t.fx[f.state === "pass" && f.scope === "core" ? "core" : f.state] + (f.errors || f.warnings ? " (" + t.fxe(f.errors, f.warnings) + ")" : "")), h("p", {}, t.fxn(f)), row && row.action && row.status !== "ok" && row.status !== "info" ? h("p", {class: "do"}, "→ " + row.action) : null,
   bad.length ? h("ul", {}, bad.map(li)) : null, rest.length ? h("details", {}, h("summary", {}, t.fxw(f.warnings || rest.length)), h("ul", {}, rest.map(li))) : null);
 }
 function view(v, open) {
  if (!v) return null;
  const w = t.w, loc = lang === "de" ? "de-DE" : "en-GB", num = (x, d) => x === null ? "" : Number(x).toLocaleString(loc, {minimumFractionDigits: d, maximumFractionDigits: Math.max(d, 4)}), eur = x => x === null ? "" : num(x, 2) + " " + (v.currency || ""), day = s => s ? new Date(s + "T12:00:00").toLocaleDateString(loc, {day: "2-digit", month: "2-digit", year: "numeric"}) : "";
  const who = (l, p) => h("div", {}, h("small", {}, l), h("p", {}, h("b", {}, p.name || "–")), h("p", {}, p.addr), p.vat ? h("p", {}, w.vat + p.vat) : null, p.tax ? h("p", {}, w.tax + p.tax) : null), kv = (l, x) => x ? h("p", {}, h("small", {}, l), x) : null, sum = (l, x, c) => x === null ? null : h("tr", {class: c}, h("td", {colspan: 3}, l), h("td", {class: "r"}, eur(x)));
  const box = h("details", {class: "view", open}, h("summary", {}, t.see), h("h3", {}, w.type[v.type] || w.code + (v.type || "–")), h("div", {class: "two"}, who(w.from, v.seller), who(w.to, v.buyer)),
   h("div", {class: "two"}, kv(w.number, v.number), kv(w.date, day(v.date)), kv(w.service, v.service_date ? day(v.service_date) : v.service_from || v.service_to ? day(v.service_from) + " – " + day(v.service_to) : ""), kv(w.due, day(v.due)), kv(w.ref, v.ref)),
   h("div", {class: "scroll"}, h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, w.desc), h("th", {class: "r"}, w.qty), h("th", {class: "r"}, w.price), h("th", {class: "r"}, w.total))), h("tbody", {}, v.lines.map(l => h("tr", {}, h("td", {}, l.desc || "–", l.adj ? h("small", {}, w.incl(l.adj) + num(l.adj, 2) + " " + (v.currency || "")) : null), h("td", {class: "r"}, num(l.qty, 0) + (l.unit ? " " + (w.unit[l.unit] || l.unit) : "")), h("td", {class: "r"}, num(l.price, 2)), h("td", {class: "r"}, num(l.total, 2)))),
    sum(w.adj, v.adj), sum(w.net, v.net), v.taxes.map(x => sum(w.tv + (x.rate !== null ? " " + num(x.rate, 0) + " %" : "") + (x.base !== null ? w.of + eur(x.base) : "") + (x.reason ? " (" + x.reason + ")" : ""), x.tax)), sum(w.gross, v.gross, "sum"), v.payable !== null && v.payable !== v.gross ? sum(w.payable, v.payable, "sum") : null))),
   v.n_lines > v.lines.length ? h("p", {}, w.more(v.n_lines - v.lines.length)) : null, v.ibans.map(i => kv("IBAN", i.replace(/\s/g, "").replace(/(.{4})(?=.)/g, "$1 "))), kv(w.holder, v.holder), kv(w.terms, v.terms), v.notes.map(n => kv(w.note, n)),
   h("div", {class: "acts"}, h("button", {class: "btn ghost sm", type: "button", on: {click: () => { const c = box.cloneNode(true); c.open = true; c.classList.add("pvc"); document.body.append(c); document.body.classList.add("pv"); window.addEventListener("afterprint", () => { document.body.classList.remove("pv"); c.remove(); }, {once: true}); window.print(); }}}, t.print)));
  return box;
 }
 const rank = {block: 0, review: 1, clean: 3};
 function paint() {
  const many = items.length > 1, order = [...items].sort((a, b) => (a.r ? rank[a.r.verdict] : 2) - (b.r ? rank[b.r.verdict] : 2));
  show(many ? h("ul", {class: "list"}, order.map(i => { const s = i.error ? "err" : i.r ? i.r.verdict : "run"; return h("li", {}, h("button", {type: "button", "aria-current": i === cur ? "true" : null, on: {click: () => { cur = i; paint(); }}}, h("span", {class: "n"}, i.name), h("span", {class: "pill " + (s === "err" ? "block" : s)}, t.p[s]))); })) : null, cur ? detail(cur) : null);
 }
 const rows = l => l.map(i => ({name: i.name, verdict: i.r.verdict, fields: i.r.fields, doc_type: i.r.doc_type, findings: i.r.findings.map(f => ({status: f.status, label: f.label, message: f.message}))}));
 async function download(kind, body, name) {
  try { const r = await fetch("/api/export/" + kind, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)}); if (!r.ok) { alert((await r.json()).error.message); return false; } save(await r.blob(), name); return true; } catch { alert(t.net); return false; }
 }
 const csv = l => download("csv", {lang, rows: rows(l)}, lang === "de" ? "e-rechnung-kontrolle-pruefliste.csv" : "e-rechnung-kontrolle-review-list.csv");
 async function datev() {
  const good = items.filter(i => i.r && i.r.verdict !== "block"), left = items.filter(i => i.r).length - good.length;
  if (!good.length) return alert(t.none);
  if (await download("datev", {lang, rows: rows(good), datev: profile().datev || {}}, "EXTF_Buchungsstapel_ERechnungKontrolle.csv") && left) alert(t.skip(left));
 }
 async function one(it) {
  try {
   let res; const q = "/api/check?lang=" + lang;
   if (it.sample) res = await fetch(q, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({sample: it.sample})});
   else {
    const f = new FormData(); if (it.file) f.append("file", it.file, it.file.name); else f.append("text", it.text);
    const p = ws ? profile() : known && known.value.trim() ? {known_iban: known.value.trim()} : null;
    if (p) f.append("profile", JSON.stringify({recipient: p.recipient, max_amount: p.max_amount, suppliers: p.suppliers, known_iban: p.known_iban}));
    if (it.captured) f.append("captured", it.captured);
    res = await fetch(q, {method: "POST", body: f});
   }
   const d = await res.json(); if (!res.ok) { it.error = d.error.message; it.code = d.error.code; } else { it.r = d; if (!d.sample) { await duplicate(d); gadsEvent(gads.check); } }
  } catch { it.error = t.net; }
 }
 async function start(list) {
  if (busy || !list.length) return;
  busy = true; form.querySelectorAll("button").forEach(b => b.disabled = true);
  items = ws ? [...list, ...items] : list; cur = list[0]; paint();
  if (window.innerWidth < 861) out.scrollIntoView({block: "start"});
  const q = [...list], work = async () => { for (let i; (i = q.shift());) { await one(i); if (list.length > 1 && i.r && (!cur.r || rank[i.r.verdict] < rank[cur.r.verdict])) cur = i; paint(); if (i.code === "free_limit" || i.code === "quota") q.splice(0).forEach(x => { x.error = i.error; x.code = i.code; }); } };
  await Promise.all([work(), work()]); paint();
  busy = false; form.querySelectorAll("button").forEach(b => b.disabled = false);
 }
 // null: the field is empty, false: not usable (message shown), string: goes with the one document being checked
 const captured = () => { const v = capt.value.trim(); if (!v) return null; try { const j = JSON.parse(v); if (j && typeof j === "object") return v; } catch {} show(message(t.captbad)); return false; };
 function files(fs) {
  fs = [...fs]; if (!fs.length) return;
  const c = captured(); if (c === false) return;
  if (c && fs.length > 1) return show(message(t.capt1));
  if (!ws && fs.length > 5) { alert(t.many); fs = fs.slice(0, 5); }
  start(fs.map(f => f.size > 8388608 ? {name: f.name, file: f, error: t.big} : {name: f.name, file: f, captured: c}).filter(i => { if (i.error && fs.length === 1) { show(message(i.error)); return false; } return true; }));
 }
 file.addEventListener("change", () => { files(file.files); file.value = ""; });
 ["dragover", "dragenter"].forEach(e => drop.addEventListener(e, ev => { ev.preventDefault(); drop.classList.add("over"); }));
 ["dragleave", "drop"].forEach(e => drop.addEventListener(e, ev => { ev.preventDefault(); drop.classList.remove("over"); }));
 drop.addEventListener("drop", e => files(e.dataTransfer.files));
 root.querySelectorAll("[data-sample]").forEach(b => b.addEventListener("click", () => start([{name: b.textContent, sample: b.dataset.sample}])));
 form.addEventListener("submit", e => { e.preventDefault(); const v = text.value.trim(); if (!v) return show(message(t.empty)); const c = captured(); if (c === false) return; start([{name: lang === "de" ? "Eingefügter Text" : "Pasted text", text: v, captured: c}]); });

 // ---- client rules: kept in this browser only
 const box = document.querySelector("[data-rules]");
 let P = ls.get("bs_clients", null) || {active: 0, list: [{name: "Standard"}]};
 function profile() { return ws ? P.list[P.active] || {} : {}; }
 if (ws && box) {
  const $ = n => box.querySelector(`[name=${n}]`), sel = $("client"), multi = box.dataset.plan === "kanzlei", D = ["berater", "mandant", "wj", "kontolaenge", "konto", "gegenkonto", "bu19", "bu7"];
  const load = () => { sel.replaceChildren(...P.list.map((c, i) => h("option", {value: i, selected: i === P.active}, c.name))); const c = profile(); $("recipient").value = c.recipient || ""; $("max_amount").value = c.max_amount || ""; $("suppliers").value = (c.suppliers || []).map(s => s.name + "; " + s.iban).join("\n"); D.forEach(k => $(k).value = (c.datev || {})[k] || ""); };
  const note = m => { const n = box.querySelector("[data-note]"); n.textContent = m; setTimeout(() => n.textContent = "", 2500); };
  const store = () => { const c = profile(); c.recipient = $("recipient").value.trim(); c.max_amount = $("max_amount").value.replace(/\./g, "").replace(",", ".").trim(); c.suppliers = $("suppliers").value.split("\n").map(l => l.split(/[;\t]/)).filter(a => a.length > 1 && a[0].trim()).map(a => ({name: a[0].trim(), iban: a[1].trim()})); c.datev = Object.fromEntries(D.map(k => [k, $(k).value.trim()])); ls.set("bs_clients", P); };
  sel.addEventListener("change", () => { P.active = +sel.value; ls.set("bs_clients", P); load(); });
  box.addEventListener("submit", e => { e.preventDefault(); store(); load(); note(t.saved); });
  box.querySelector("[data-add]").addEventListener("click", () => { if (!multi) return note(t.one); const n = prompt(t.name); if (n && n.trim()) { store(); P.list.push({name: n.trim().slice(0, 60)}); P.active = P.list.length - 1; ls.set("bs_clients", P); load(); } });
  box.querySelector("[data-del]").addEventListener("click", () => { if (confirm(t.del)) { P.list.splice(P.active, 1); if (!P.list.length) P.list.push({name: "Standard"}); P.active = 0; ls.set("bs_clients", P); load(); } });
  box.querySelector("[data-exp]").addEventListener("click", () => { store(); save(new Blob([JSON.stringify(P, null, 1)], {type: "application/json"}), "e-rechnung-kontrolle-regeln.json"); });
  box.querySelector("[data-imp]").addEventListener("change", async e => { try { const j = JSON.parse(await e.target.files[0].text()); if (!Array.isArray(j.list) || !j.list.length || !j.list.every(c => c && typeof c.name === "string")) throw 0; P = {active: 0, list: multi ? j.list : j.list.slice(0, 1)}; ls.set("bs_clients", P); load(); note(t.saved); } catch { note(t.bad); } e.target.value = ""; });
  load();
 }
});
document.querySelectorAll("[data-copy]").forEach(b => b.addEventListener("click", async () => { const i = document.querySelector(b.dataset.copy); try { await navigator.clipboard.writeText(i.value); } catch { i.select(); document.execCommand("copy"); } }));
})();
