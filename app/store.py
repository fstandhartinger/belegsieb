"""Counters and licences only. No invoice content is ever stored."""
import os, sqlite3, threading
from contextlib import contextmanager

URL = os.environ.get("DATABASE_URL", "")
SCHEMA = ["CREATE TABLE IF NOT EXISTS licence(key_hash TEXT PRIMARY KEY, sub_id TEXT UNIQUE NOT NULL, customer TEXT NOT NULL, plan TEXT NOT NULL, status TEXT NOT NULL, period_start BIGINT NOT NULL, period_end BIGINT NOT NULL, checked_at BIGINT NOT NULL, internal INTEGER NOT NULL DEFAULT 0)",
          "CREATE TABLE IF NOT EXISTS usage_count(sub_id TEXT NOT NULL, period_start BIGINT NOT NULL, n INTEGER NOT NULL, PRIMARY KEY(sub_id, period_start))",
          "CREATE TABLE IF NOT EXISTS rate(bucket TEXT NOT NULL, day TEXT NOT NULL, n INTEGER NOT NULL, PRIMARY KEY(bucket, day))",
          "CREATE TABLE IF NOT EXISTS funnel(day TEXT NOT NULL, event TEXT NOT NULL, detail TEXT NOT NULL, internal INTEGER NOT NULL, n INTEGER NOT NULL, PRIMARY KEY(day, event, detail, internal))",
          "CREATE TABLE IF NOT EXISTS seen(id TEXT PRIMARY KEY, at BIGINT NOT NULL)"]
_pool = _lite = None
_lock = threading.Lock()


def init():
    global _pool, _lite
    if URL:
        from psycopg_pool import ConnectionPool
        _pool = ConnectionPool(URL, min_size=1, max_size=5, kwargs={"prepare_threshold": None}, open=True)
    else:
        _lite = sqlite3.connect(os.environ.get("SQLITE_PATH", ":memory:"), check_same_thread=False, isolation_level=None)
    for s in SCHEMA: run(s)


@contextmanager
def _cur():
    if _pool:
        with _pool.connection() as c, c.cursor() as k: yield k
    else:
        with _lock: yield _lite.cursor()


def run(sql, *a, one=False, all=False):
    with _cur() as k:
        k.execute(sql if _pool else sql.replace("%s", "?"), a)
        return k.fetchone() if one else k.fetchall() if all else None


def bump(bucket, day, limit):
    """Atomically take one unit. Returns the new count, or None when the limit is reached."""
    r = run("INSERT INTO rate(bucket,day,n) VALUES(%s,%s,1) ON CONFLICT(bucket,day) DO UPDATE SET n=rate.n+1 WHERE rate.n<%s RETURNING n", bucket, day, limit, one=True)
    return r[0] if r else None


def unbump(bucket, day): run("UPDATE rate SET n=n-1 WHERE bucket=%s AND day=%s AND n>0", bucket, day)
def purge_rate(day): run("DELETE FROM rate WHERE day<%s", day)


def use(sub, start, limit):
    r = run("INSERT INTO usage_count(sub_id,period_start,n) VALUES(%s,%s,1) ON CONFLICT(sub_id,period_start) DO UPDATE SET n=usage_count.n+1 WHERE usage_count.n<%s RETURNING n", sub, start, limit, one=True)
    return r[0] if r else None


def unuse(sub, start): run("UPDATE usage_count SET n=n-1 WHERE sub_id=%s AND period_start=%s AND n>0", sub, start)


def used(sub, start):
    r = run("SELECT n FROM usage_count WHERE sub_id=%s AND period_start=%s", sub, start, one=True)
    return r[0] if r else 0


def event(day, name, detail="", internal=False):
    run("INSERT INTO funnel(day,event,detail,internal,n) VALUES(%s,%s,%s,%s,1) ON CONFLICT(day,event,detail,internal) DO UPDATE SET n=funnel.n+1", day, name, detail[:80], int(internal))


def first_time(i, now):
    return bool(run("INSERT INTO seen(id,at) VALUES(%s,%s) ON CONFLICT(id) DO NOTHING RETURNING id", i, now, one=True))
