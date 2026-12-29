"""Stripe Checkout without a webhook: the session is read back on return, the subscription status is refreshed on use."""
import asyncio, base64, hashlib, hmac, os, time, httpx
from . import store

PLANS = {"starter": {"lookup": "belegsieb_starter_monthly", "limit": 1000, "price": 29}, "kanzlei": {"lookup": "belegsieb_kanzlei_monthly", "limit": 5000, "price": 99}}
BASE = os.environ.get("BASE_URL", "http://localhost:8000")
TERMS = "2026-12-28"
_prices = {}
GOOD = ("active", "trialing", "past_due")


class StripeError(Exception): pass


async def call(method, path, data=None):
    key = os.environ.get("STRIPE_SECRET_KEY", "")
    if not key: raise StripeError("not configured")
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.request(method, "https://api.stripe.com/v1/" + path, **({"params": data} if method == "GET" else {"data": data}), headers={"Authorization": "Bearer " + key, "Stripe-Version": "2025-03-31.basil"})
    if r.status_code >= 400:
        e = r.json().get("error", {}); raise StripeError(f"{r.status_code} {e.get('type')} {e.get('code')} {e.get('param')}")
    return r.json()


async def price(plan):
    if plan not in _prices:
        d = await call("GET", "prices", {"lookup_keys[]": PLANS[plan]["lookup"], "active": "true"})
        if not d["data"]: raise StripeError("price missing")
        _prices[plan] = d["data"][0]["id"]
    return _prices[plan]


async def checkout(plan, lang, internal=False):
    meta = {"app": "belegsieb", "plan": plan, "terms_version": TERMS, "dpa_version": TERMS, "accepted_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "internal": "1" if internal else "0"}
    d = {"mode": "subscription", "line_items[0][price]": await price(plan), "line_items[0][quantity]": "1", "locale": lang, "automatic_tax[enabled]": "true", "tax_id_collection[enabled]": "true",
         "billing_address_collection": "required", "adaptive_pricing[enabled]": "false", "success_url": BASE + "/billing/done?session_id={CHECKOUT_SESSION_ID}&lang=" + lang, "cancel_url": BASE + ("/de#preise" if lang == "de" else "/#pricing"),
         "custom_text[submit][message]": "E-Rechnung-Kontrolle richtet sich nur an Unternehmen. Monatlich kündbar. Die USt-IdNr. ist freiwillig." if lang == "de" else "E-Rechnung-Kontrolle is for businesses only. Cancel monthly. The VAT ID is optional."}
    for k, v in meta.items(): d[f"metadata[{k}]"] = v; d[f"subscription_data[metadata][{k}]"] = v
    return (await call("POST", "checkout/sessions", d))["url"]


def key_for(sub):
    h = hmac.new(os.environ["LICENCE_SECRET"].encode(), b"key:" + sub.encode(), hashlib.sha256).digest()
    return "bs_" + base64.b32encode(h[:20]).decode().lower()


def hashed(key): return hashlib.sha256(key.encode()).hexdigest()


def _period(sub):
    it = sub["items"]["data"][0]
    return it.get("current_period_start") or sub.get("current_period_start") or sub["created"], it.get("current_period_end") or sub.get("current_period_end") or sub["created"]


def _save(sub):
    m = sub.get("metadata", {})
    if m.get("app") != "belegsieb" or m.get("plan") not in PLANS: return None
    look = sub["items"]["data"][0]["price"].get("lookup_key")
    plan = next((p for p, v in PLANS.items() if v["lookup"] == look), m["plan"])
    key, (a, b) = key_for(sub["id"]), _period(sub)
    store.run("INSERT INTO licence(key_hash,sub_id,customer,plan,status,period_start,period_end,checked_at,internal) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(sub_id) DO UPDATE SET plan=excluded.plan,status=excluded.status,period_start=excluded.period_start,period_end=excluded.period_end,checked_at=excluded.checked_at",
              hashed(key), sub["id"], sub["customer"], plan, sub["status"], a, b, int(time.time()), int(m.get("internal") == "1"))
    return key


async def finish(session_id):
    """-> (key, plan, fresh) for a completed session created within the last 24 h, else None"""
    if not session_id.startswith("cs_") or len(session_id) > 200 or not session_id.replace("_", "").isalnum(): return None
    s = await call("GET", "checkout/sessions/" + session_id, {"expand[]": "subscription"})
    if s.get("metadata", {}).get("app") != "belegsieb" or s["status"] != "complete" or time.time() - s["created"] > 86400 + 3600: return None
    key = await asyncio.to_thread(_save, s["subscription"])
    if key is None: return None
    fresh = await asyncio.to_thread(store.first_time, session_id, int(time.time()))
    if fresh: await receipt(s["subscription"].get("latest_invoice"))
    return key, s["metadata"]["plan"], fresh, s["metadata"].get("internal") == "1"


async def receipt(invoice):
    """Ask Stripe to mail its receipt, with the recovery address in the description. Never blocks access."""
    try:
        d = await call("GET", "invoice_payments", {"invoice": invoice, "expand[]": "data.payment.payment_intent"})
        pi = d["data"][0]["payment"]["payment_intent"]; inv = await call("GET", "invoices/" + invoice)
        ch = pi["latest_charge"]
        await call("POST", "charges/" + ch, {"description": f"E-Rechnung-Kontrolle, Rechnung/invoice {inv['number']}. Zugang/access: {BASE}/account"})
        await call("POST", "charges/" + ch, {"receipt_email": inv["customer_email"]})
    except (StripeError, KeyError, IndexError, TypeError, httpx.HTTPError): pass


async def licence(key):
    """-> dict or None. Status is refreshed at most every 10 minutes; a Stripe outage keeps a known good licence for 48 h."""
    if not key or not key.startswith("bs_") or len(key) != 35: return None
    q = "SELECT sub_id,customer,plan,status,period_start,period_end,checked_at,internal FROM licence WHERE key_hash=%s"
    r = await asyncio.to_thread(store.run, q, hashed(key), one=True)
    if not r: return None
    now = time.time()
    if now - r[6] > 600 or now > r[5]:
        try:
            await asyncio.to_thread(_save, await call("GET", "subscriptions/" + r[0]))
            r = await asyncio.to_thread(store.run, q, hashed(key), one=True)
        except (StripeError, httpx.HTTPError):
            if now - r[6] > 172800: return None
    if r[3] not in GOOD: return None
    lim = PLANS[r[2]]["limit"]
    n = await asyncio.to_thread(store.used, r[0], r[4])
    return {"sub": r[0], "customer": r[1], "plan": r[2], "start": r[4], "end": r[5], "limit": lim, "used": n, "internal": bool(r[7])}


async def recover(email, number):
    """Both the e-mail and the invoice number must match. Lists are read directly; Stripe's search lags behind new purchases."""
    email, inv = email.strip(), None
    for e in dict.fromkeys((email, email.lower())):
        for c in (await call("GET", "customers", {"email": e, "limit": 20}))["data"]:
            inv = inv or next((i for i in (await call("GET", "invoices", {"customer": c["id"], "limit": 100}))["data"] if i.get("number") == number), None)
        if inv: break
    if not inv: inv = next(iter((await call("GET", "invoices/search", {"query": f"number:'{number}'", "limit": 1}))["data"]), None)
    if not inv or (inv.get("customer_email") or "").strip().lower() != email.lower(): return None
    sub = inv.get("subscription") or ((inv.get("parent") or {}).get("subscription_details") or {}).get("subscription")
    return await asyncio.to_thread(_save, await call("GET", "subscriptions/" + sub)) if sub else None


async def portal(customer, lang):
    d = {"customer": customer, "return_url": BASE + "/account?lang=" + lang, "locale": lang}
    if os.environ.get("STRIPE_PORTAL_CONFIG"): d["configuration"] = os.environ["STRIPE_PORTAL_CONFIG"]
    return (await call("POST", "billing_portal/sessions", d))["url"]
