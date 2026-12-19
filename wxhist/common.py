import json, os, time, urllib.request, urllib.error, urllib.parse, gzip, io
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from . import config

UTC = timezone.utc
LOCAL = ZoneInfo(config.TZ)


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
