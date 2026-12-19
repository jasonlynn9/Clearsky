"""What each source said ahead of time, pulled from archives after the fact."""
import re
from datetime import datetime, timedelta
from . import config
from .common import get, log, iso, path, load, save, months_between, UTC, LOCAL, tz_of

OM_PREV = "https://previous-runs-api.open-meteo.com/v1/forecast"
SHORT = {"temperature_2m": "tmp", "dew_point_2m": "dwp", "precipitation": "pcp", "snowfall": "snow",
         "wind_speed_10m": "wind", "wind_gusts_10m": "gust", "cloud_cover": "cc", "weather_code": "wc"}


# ---------------- Open-Meteo Previous Runs ----------------
def parse_previous_runs(js, model):
    """-> {"start": iso, "n": hours, "L": {lead: {short: [values]}}}"""
    h = js["hourly"]
    times = h["time"]
    out = {"start": iso(datetime.fromisoformat(times[0]).replace(tzinfo=UTC)), "n": len(times), "L": {}}
    pat = re.compile(r"^(?P<v>[a-z0-9_]+?)(?:_previous_day(?P<d>\d))?(?:_(?P<m>" + re.escape(model) + "))?$")
    for k, vals in h.items():
        if k == "time":
            continue
        m = pat.match(k)
        if not m or m.group("v") not in SHORT:
            continue
        lead = m.group("d") or "0"
        if all(v is None for v in vals):
            continue
        r = 0 if m.group("v") == "weather_code" else (3 if m.group("v") in ("precipitation", "snowfall") else 1)
        clean = [None if v is None else (max(0.0, round(v, r)) if r == 3 else round(v, r)) for v in vals]
        out["L"].setdefault(lead, {})[SHORT[m.group("v")]] = clean
    return out


def fetch_previous_runs(model, st, a, b):
    vars_ = list(config.OM_VARS)
    while True:
        hourly = [v if d == 0 else f"{v}_previous_day{d}" for v in vars_ for d in config.LEADS]
        try:
            js = get(OM_PREV, {"latitude": st["lat"], "longitude": st["lon"], "hourly": ",".join(hourly),
                               "models": model, "start_date": a.isoformat(), "end_date": b.isoformat(),
                               "temperature_unit": "fahrenheit", "wind_speed_unit": "mph",
                               "precipitation_unit": "inch", "timezone": "GMT"})
            return parse_previous_runs(js, model)
        except RuntimeError as e:
            bad = [v for v in vars_ if v in str(e)]
            if "HTTP 400" in str(e) and bad:
                log(f"  {model}: dropping unsupported {bad[0]}")
                vars_.remove(bad[0])
                continue
            raise


def _one_model(model, st, a, b):
    try:
        data = fetch_previous_runs(model, st, a, b)
    except Exception as e:
        log(f"model {model} {st['id']} {a}: {e}")
        return
    p = path("fc", "om", model, st["id"], f"{a:%Y-%m}.json")
    cur = load(p)
    if cur and cur.get("start") == data["start"] and cur.get("n", 0) > data["n"]:
        return  # never overwrite a fuller month with a partial one
    save(p, data)


def _complete(model, st, a, b):
    cur = load(path("fc", "om", model, st["id"], f"{a:%Y-%m}.json"))
    return bool(cur) and cur.get("start", "").startswith(f"{a:%Y-%m}-01") and cur.get("n", 0) >= ((b - a).days + 1) * 24


def collect_models(start, end, workers=2, skip_complete=False):
    from concurrent.futures import ThreadPoolExecutor
    from datetime import date
    today = date.today()
    # Always fetch whole calendar months so each month file covers the same span.
    full = [(a.replace(day=1), min((a.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1), today))
            for a, _ in months_between(start, end)]
    jobs = [(m, st, a, b) for a, b in full for st in config.STATIONS for m in config.MODELS
            if not (skip_complete and b < today and _complete(m, st, a, b))]
    with ThreadPoolExecutor(workers) as ex:
        for k, _ in enumerate(ex.map(lambda j: _one_model(*j), jobs), 1):
            if k % 24 == 0:
                log(f"models {k}/{len(jobs)}")
    log(f"models {start}..{end} done ({len(jobs)} requests)")


# ---------------- NWS Point Forecast Matrix (official forecast text) ----------------
ROWS = {"Temp": "tmp", "Dewpt": "dwp", "Wind spd": "wind", "Wind gust": "gust", "Clouds": "cld",
        "Avg clouds": "cld", "Min/Max": "mm", "Max/Min": "mm", "PoP 12hr": "pop", "QPF 12hr": "qpf",
        "Snow 12hr": "snow12", "Rain": "rain", "Rain shwrs": "rain", "Snow": "sn", "Snow shwrs": "sn",
        "Frz rain": "fzra", "Freezing rain": "fzra", "Sleet": "sleet", "Tstms": "tstm", "Drizzle": "rain",
        "Frz drzl": "fzra"}
ROWS.update({"Snowshwrs": "sn", "Sprinkles": "rain", "Frz drizzle": "fzra", "Frz rain shwrs": "fzra"})
ROWS_U = {k.upper(): v for k, v in ROWS.items()}
ISSUE_RE = re.compile(r"^(\d{3,4}) (AM|PM) (EST|EDT|CST|CDT|MST|MDT|PST|PDT) \w{3} (\w{3}) (\d{1,2}) (\d{4})", re.M | re.I)
MON = {m: k for k, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}


def _issue_time(text):
    m = ISSUE_RE.search(text)
    if not m:
        return None
    hm, ap, zone, mon, day, yr = m.groups()
    hm = hm.zfill(4)
    hh, mm = int(hm[:2]) % 12 + (12 if ap.upper() == "PM" else 0), int(hm[2:])
    off = {"EST": 5, "EDT": 4, "CST": 6, "CDT": 5, "MST": 7, "MDT": 6, "PST": 8, "PDT": 7}[zone.upper()]
    return datetime(int(yr), MON[mon.title()], int(day), hh, mm, tzinfo=UTC) + timedelta(hours=off)


def _tokens(line, start):
    return [(m.group(), m.start(), m.end()) for m in re.finditer(r"\S+", line) if m.end() > start]


def _parse_table(lines, prev_time, issued, rec, tz=None):
    """lines: one table starting at its 'Date' line. Fills rec in place, returns last column time."""
    utc_line = next((l for l in lines if re.match(r"^UTC \dhrly", l, re.I)), None)
    if not utc_line:
        return prev_time
    cols = [(int(t), s, e) for t, s, e in _tokens(utc_line, 9)]
    if not cols:
        return prev_time
    data_start = cols[0][1] - 1
    times, t = [], None
    for k, (hh, s, e) in enumerate(cols):
        if t is None:
            base = (prev_time + timedelta(hours=1)) if prev_time else (issued - timedelta(hours=3))
            t = base.replace(minute=0, second=0, microsecond=0)
            while t.hour != hh:
                t += timedelta(hours=1)
        else:
            step = (hh - times[-1].hour) % 24 or 24
            t = times[-1] + timedelta(hours=step)
        times.append(t)
    ends = [e for _, _, e in cols]
    for line in lines:
        label = line[:data_start].strip()
        key = ROWS_U.get(label.upper())
        if not key:
            continue
        for tok, s, e in _tokens(line, data_start):
            j = min(range(len(ends)), key=lambda q: abs(ends[q] - e))
            if abs(ends[j] - e) > 2:
                continue
            tt = iso(times[j])
            if key in ("tmp", "dwp", "wind", "gust"):
                if re.fullmatch(r"-?\d{1,3}", tok):
                    rec["h"].setdefault(tt, {})[key] = int(tok)
            elif key in ("rain", "sn", "fzra", "sleet", "tstm"):
                rec["h"].setdefault(tt, {})[key] = tok[:1]
            elif key == "cld":
                rec["h"].setdefault(tt, {})["cld"] = tok
            elif key == "mm":
                lh = times[j].astimezone(tz or LOCAL).hour
                kind = "mn" if 4 <= lh <= 10 else "mx" if 16 <= lh <= 22 else None
                if kind and re.fullmatch(r"-?\d{1,3}", tok):
                    rec["p12"].setdefault(tt, {})[kind] = int(tok)
            elif key == "pop" and tok.isdigit():
                rec["p12"].setdefault(tt, {})["pop"] = int(tok)
            elif key == "qpf":
                try:
                    rec["p12"].setdefault(tt, {})["qpf"] = float(tok)
                except ValueError:
                    pass
            elif key == "snow12":
                m = re.fullmatch(r"(\d+)-(\d+)", tok)
                if m:
                    rec["p12"].setdefault(tt, {})["snow"] = [int(m.group(1)), int(m.group(2))]
    return times[-1]


def parse_pfm(text, point_name, tz=None):
    """One PFM product -> {"issued", "h": {iso: {...}}, "p12": {iso_end: {...}}} for one point, or None."""
    issued = _issue_time(text)
    if not issued:
        return None
    for seg in re.split(r"\$\$|\n(?=[A-Z]{2}Z\d{3}[->])", text):
        if point_name.upper() not in seg.upper():
            continue
        lines = seg.splitlines()
        # Some old products list two points under one zone with no "$$" between them:
        # keep only the lines from this point's name to the next point's name.
        k0 = next((k for k, l in enumerate(lines) if point_name.upper() in l.upper()), 0)
        k1 = next((k for k in range(k0 + 1, len(lines)) if re.match(r"^[A-Za-z .'/]+-[A-Za-z .']+ [A-Z]{2}\s*$", lines[k])), len(lines))
        lines = lines[k0:k1]
        rec = {"issued": iso(issued), "h": {}, "p12": {}}
        starts = [k for k, l in enumerate(lines) if l[:4].upper() == "DATE"] + [len(lines)]
        last = None
        for a, b in zip(starts, starts[1:]):
            last = _parse_table(lines[a:b], last, issued, rec, tz)
        return rec if rec["h"] else None
    return None


def split_products(text):
    parts = [p for p in re.split(r"\x01", text) if "PFM" in p]
    return parts or [text]


def collect_nws(start, end):
    for a, b in months_between(start, end):
        pils = {st["pfm_pil"] for st in config.STATIONS}
        for pil in pils:
            text = get("https://mesonet.agron.iastate.edu/cgi-bin/afos/retrieve.py", {
                "pil": pil, "sdate": f"{a}T00:00Z", "edate": f"{b + timedelta(days=1)}T00:00Z",
                "fmt": "text", "limit": 9999, "order": "asc"}, as_json=False, timeout=180)
            prods = split_products(text)
            for st in [s for s in config.STATIONS if s["pfm_pil"] == pil]:
                p = path("fc", "nws", st["id"], f"{a:%Y-%m}.json")
                cur = {r["issued"]: r for r in load(p, [])}
                for prod in prods:
                    r = parse_pfm(prod, st["pfm"], tz_of(st))
                    if r:
                        cur[r["issued"]] = r
                save(p, [cur[k] for k in sorted(cur)])
                log(f"nws {st['id']} {a}..{b}: {len(cur)} forecasts")
