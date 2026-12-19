import json, os, time, urllib.request, urllib.error, urllib.parse, gzip, io
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from . import config

UTC = timezone.utc
LOCAL = ZoneInfo(config.TZ)


def tz_of(st_id):
    st = config.STATION.get(st_id) if isinstance(st_id, str) else st_id
    return ZoneInfo(st.get("tz", config.TZ)) if st else LOCAL


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def get(url, params=None, tries=6, as_json=True, timeout=90, headers=None):
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params, doseq=True)
    last = None
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": config.USER_AGENT, "Accept-Encoding": "gzip", **(headers or {})})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                txt = raw.decode("utf-8", "replace")
                return json.loads(txt) if as_json else txt
        except urllib.error.HTTPError as e:
            last = e
            if e.code == 429:  # rate limited: wait out the minute window
                time.sleep(65)
                continue
            if e.code in (400, 401, 403, 404):
                body = e.read().decode("utf-8", "replace")[:300]
                raise RuntimeError(f"HTTP {e.code} for {url[:160]}: {body}") from None
        except Exception as e:  # network blips, 5xx, timeouts
            last = e
        time.sleep(2 + 4 * k)
    raise RuntimeError(f"failed after {tries} tries: {url[:160]}: {last}")


def iso(dt):
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%MZ")


def parse_iso(s):
    s = s.replace("Z", "+00:00")
    if len(s) == 16:
        s += ":00+00:00"
    dt = datetime.fromisoformat(s)
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def month_key(dt):
    return dt.strftime("%Y-%m")


def path(*parts):
    p = os.path.join(config.DATA_DIR, *parts)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    return p


def load(p, default=None):
    try:
        with open(p) as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def save(p, obj):
    tmp = p + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f, separators=(",", ":"))
    os.replace(tmp, p)


def months_between(start, end):
    """Yield (first_day, last_day) date pairs per calendar month."""
    d = start.replace(day=1)
    while d <= end:
        nxt = (d.replace(day=28) + timedelta(days=4)).replace(day=1)
        yield max(d, start), min(nxt - timedelta(days=1), end)
        d = nxt


def num(x):
    if x in (None, "", "M", "NA"):
        return None
    if x == "T":
        return 0.0001
    try:
        return float(str(x).rstrip("AEST"))
    except ValueError:
        return None


class HourSeries:
    """Hourly series stored as {iso_hour: {field: value}} merged into monthly files."""

    def __init__(self, *parts):
        self.parts = parts

    def file(self, month):
        return path(*self.parts, f"{month}.json")

    def merge(self, rows):
        by_month = {}
        for t, rec in rows.items():
            by_month.setdefault(t[:7], {})[t] = rec
        for m, recs in by_month.items():
            p = self.file(m)
            cur = load(p, {})
            for t, rec in recs.items():
                cur.setdefault(t, {}).update({k: v for k, v in rec.items() if v is not None})
            save(p, dict(sorted(cur.items())))
        return len(rows)


# ---------------- private (sealed) storage for licensed data ----------------
# Some sources (AccuWeather) may not be republished. Their raw data is sealed with a key derived from
# the repo secret before it is committed to this public repo; only aggregate scores are published.
import base64 as _b64, hashlib as _hl, hmac as _hm, os as _os, gzip as _gz

def _keys(secret):
    k = _hl.sha256(("clearsky-private:" + secret).encode()).digest()
    return _hl.sha256(k + b"enc").digest(), _hl.sha256(k + b"mac").digest()

def _stream(key, nonce, n):
    out, c = bytearray(), 0
    while len(out) < n:
        out += _hl.sha256(key + nonce + c.to_bytes(8, "big")).digest()
        c += 1
    return bytes(out[:n])

def seal(obj, secret):
    ek, mk = _keys(secret)
    raw = _gz.compress(json.dumps(obj, separators=(",", ":")).encode())
    nonce = _os.urandom(16)
    ct = bytes(a ^ b for a, b in zip(raw, _stream(ek, nonce, len(raw))))
    mac = _hm.new(mk, nonce + ct, "sha256").hexdigest()
    return {"v": 1, "n": _b64.b64encode(nonce).decode(), "c": _b64.b64encode(ct).decode(), "m": mac}

def unseal(box, secret):
    ek, mk = _keys(secret)
    nonce, ct = _b64.b64decode(box["n"]), _b64.b64decode(box["c"])
    if not _hm.compare_digest(_hm.new(mk, nonce + ct, "sha256").hexdigest(), box["m"]):
        raise ValueError("sealed file failed its integrity check (wrong key?)")
    return json.loads(_gz.decompress(bytes(a ^ b for a, b in zip(ct, _stream(ek, nonce, len(ct))))))

def load_sealed(p, default, secret):
    box = load(p, None)
    if box is None or not secret:
        return default
    return unseal(box, secret)

def save_sealed(p, obj, secret):
    save(p, seal(obj, secret))
