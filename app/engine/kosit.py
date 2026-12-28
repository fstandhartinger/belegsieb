"""Format check with the official, unmodified KoSIT validator and its XRechnung configuration (both Apache-2.0).
The Java process runs next to the app, listens on 127.0.0.1 only, keeps no files and its output is discarded."""
import asyncio, os, re
import httpx
from defusedxml import ElementTree as ET
from .rules_de import DE

HOME, PORT = os.environ.get("KOSIT_HOME", "/opt/kosit"), int(os.environ.get("KOSIT_PORT", "8099"))
RULES, VERSION = "2026-08-31", "1.6.3"          # release of the configuration and of the validator
EN = "urn:cen.eu:en16931:2017"
XR = EN + "#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0"
OFFICIAL = {EN, XR, XR + "#conformant#urn:xeinkauf.de:kosit:extension:xrechnung_3.0", XR + "#compliant#urn:xeinkauf.de:kosit:xrechnung:cvd_0.9"}
_client = None


async def serve():
    """Keep the validator running for the lifetime of the app. It gets no environment, so no secret reaches it."""
    if not os.path.exists(HOME + "/validator.jar"): return
    while True:
        p = await asyncio.create_subprocess_exec("java", "-Xmx320m", "-XX:+UseSerialGC", "-XX:+ExitOnOutOfMemoryError", "-XX:-UsePerfData", "-jar", HOME + "/validator.jar", "-s", HOME + "/conf/scenarios.xml", "-r", HOME + "/conf", "-D", "-H", "127.0.0.1", "-P", str(PORT),
                                                 stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL, env={"PATH": os.environ.get("PATH", ""), "LC_ALL": "C.UTF-8"})
        try: await p.wait()
        except asyncio.CancelledError:
            p.kill(); raise
        await asyncio.sleep(3)


async def ready():
    try: return (await _http().get(f"http://127.0.0.1:{PORT}/server/health", timeout=2)).status_code == 200
    except httpx.HTTPError: return False


def _http():
    global _client
    if _client is None: _client = httpx.AsyncClient(timeout=20, trust_env=False)
    return _client


def label(profile, kind=""):
    p = (profile or "").lower()
    if "xrechnung" in p:
        v = re.search(r"xrechnung_(\d\.\d)", p); return "XRechnung" + (" " + v[1] if v else "") + (" Extension" if ":extension:" in p else "")
    if "peppol" in p: return "Peppol BIS Billing 3.0"
    for k, n in (("minimum", "MINIMUM"), ("basicwl", "BASIC WL"), ("basic", "BASIC"), ("extended", "EXTENDED")):
        if ("factur-x" in p or "zugferd" in p) and p.endswith(k): return "ZUGFeRD / Factur-X " + n
    if p == EN: return "ZUGFeRD / Factur-X EN 16931" if kind == "zugferd" else "EN 16931"
    return "EN 16931" if p.startswith(EN) else None


def _where(xpath):
    parts = [re.sub(r"^\w+:|Q\{[^}]*\}", "", s) for s in re.sub(r"Q\{[^}]*\}", "", xpath or "").split("/") if s]
    return " › ".join(re.sub(r"\[1\]$", "", s) for s in parts[-2:])


def parse(xml):
    """Report of the validator -> (accepted, scenario matched, schema ok, grouped messages)"""
    r, loc = ET.fromstring(xml), lambda e: e.tag.rsplit("}", 1)[-1]
    ass = next((e for e in r if loc(e) == "assessment"), None)
    if ass is None: raise ValueError("no assessment")
    if any(loc(e) == "noScenarioMatched" for e in r): return False, False, None, []
    schema, out = True, {}
    level = {c: e.get("level") for e in r.iter() if loc(e) == "customLevel" for c in (e.text or "").split()}  # the configuration raises or lowers single rules
    for step in r.iter():
        if loc(step) != "validationStepResult": continue
        xsd = step.get("id") in ("val-xsd", "val-xml")
        if xsd and step.get("valid") == "false": schema = False
        for m in step:
            if loc(m) != "message": continue
            text = re.sub(r"\s+", " ", "".join(m.itertext())).strip(); code = "XML-Schema" if xsd else m.get("code") or "?"
            k = (code, text if xsd else "")
            if k in out: out[k]["n"] += 1; continue
            out[k] = {"code": code, "level": {"warning": "warning", "information": "info"}.get(level.get(m.get("code"), m.get("level")), "error"), "text": re.sub(r"^\[[\w.-]+\]\s*-?\s*", "", text)[:600], "de": None if xsd else DE.get(code), "where": _where(m.get("xpathLocation")), "n": 1}
    rank = {"error": 0, "warning": 1, "info": 2}
    return any(loc(e) == "accept" for e in ass), True, schema, sorted(out.values(), key=lambda x: rank[x["level"]])


async def validate(raw, profile, kind=""):
    """state: pass | fail | none (no rules for this profile) | notinvoice (profile without the data of an invoice) | down
    scope: full = the official scenario for exactly this profile, core = only the EN 16931 rules that every such profile has to meet"""
    out = {"name": label(profile, kind), "profile": (profile or "")[:160], "state": "none", "scope": "full", "schema": None, "errors": 0, "warnings": 0, "items": [], "rules": RULES}
    p = profile or ""
    if re.search(r"(factur-x|zugferd).*:(minimum|basicwl)$", p, re.I): out["state"] = "notinvoice"; return out
    if p not in OFFICIAL:
        if not re.match(re.escape(EN) + r"[#:]compliant[#:]", p) or re.search(r"[#:]conformant[#:]", p): return out  # early Factur-X files write the profile with colons
        out["scope"] = "core"; raw = raw.replace(p.encode(), EN.encode(), 1)
    try:
        r = await _http().post(f"http://127.0.0.1:{PORT}/invoice", content=raw, headers={"Content-Type": "application/xml"})
        ok, matched, schema, items = parse(r.content)
    except Exception: out["state"] = "down"; return out
    if not matched: return out
    n = lambda l: sum(i["n"] for i in items if i["level"] == l)
    out.update(state="pass" if ok else "fail", schema=schema, errors=n("error"), warnings=n("warning"), items=items[:40])
    return out
