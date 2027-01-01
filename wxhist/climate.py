"""Long-term local climate: NOAA county series since 1895 and daily station records since 1874/1896.
Writes data/climate/summary.json for the app's Climate page."""
import json, math
from collections import defaultdict
from datetime import date, datetime, timedelta
from .common import get, log, path, save, num, UTC

CAG = "https://www.ncei.noaa.gov/access/monitoring/climate-at-a-glance"
COUNTY = "MI-099"  # Macomb County
STATIONS = [  # ACIS ids
    {"id": "MTC", "sid": "USW00014804", "name": "Selfridge ANGB (Mt. Clemens)",
     "note": "Military airfield record since 1896; the instruments have moved within the base over the years."},
    {"id": "DTW", "sid": "DTWthr", "name": "Detroit (official record)",
     "note": "NWS threaded record: downtown Detroit and Detroit City Airport in early years, Detroit Metro Airport since 1966."},
]


def cag_series(kind, loc, param, timescale, month, y0):
    y1 = date.today().year
    try:
        js = get(f"{CAG}/{kind}/time-series/{loc}/{param}/{timescale}/{month}/{y0}-{y1}/data.json")
    except RuntimeError as e:
        # Early in a new year NOAA has no data for it yet and answers 404 for the whole range.
        if "HTTP 404" not in str(e):
            raise
        js = get(f"{CAG}/{kind}/time-series/{loc}/{param}/{timescale}/{month}/{y0}-{y1 - 1}/data.json")
    out = {}
    for k, v in js["data"].items():
        val = v.get("value", v.get("anomaly", v.get("departure")))
        if val is not None and float(val) > -99:
            out[k] = float(val)
    return out


def ols(xs, ys):
    pts = [(x, y) for x, y in zip(xs, ys) if y is not None]
    n = len(pts)
    if n < 10:
        return None
    mx = sum(p[0] for p in pts) / n
    my = sum(p[1] for p in pts) / n
    sxx = sum((p[0] - mx) ** 2 for p in pts)
    if sxx == 0:
        return None
    b = sum((p[0] - mx) * (p[1] - my) for p in pts) / sxx
    a = my - b * mx
    res = [p[1] - (a + b * p[0]) for p in pts]
    se = math.sqrt(sum(r * r for r in res) / (n - 2) / sxx)
    # lag-1 autocorrelation widens the uncertainty (effective sample size)
    ss = sum(r * r for r in res)
    if ss == 0:
        return {"per_decade": round(b * 10, 3), "pm": 0.0, "a": round(a, 4), "b": round(b, 5), "from": pts[0][0], "to": pts[-1][0], "n": n}
    r1 = sum(res[k] * res[k - 1] for k in range(1, n)) / ss
    neff = max(3, n * (1 - r1) / (1 + r1)) if r1 > 0 else n
    se *= math.sqrt((n - 2) / max(1, neff - 2))
    return {"per_decade": round(b * 10, 3), "pm": round(2 * se * 10, 3), "a": round(a, 4), "b": round(b, 5),
            "from": pts[0][0], "to": pts[-1][0], "n": n}


def mean(v):
    v = [x for x in v if x is not None]
    return round(sum(v) / len(v), 2) if v else None


def period_mean(years, vals, a, b):
    return mean([v for y, v in zip(years, vals) if a <= y <= b])


def trends(years, vals):
    return {"all": ols(years, vals), "since1970": ols([y for y in years if y >= 1970], [v for y, v in zip(years, vals) if y >= 1970])}


# ---------------- county (homogenized gridded record) ----------------
def county():
    out = {}
    m = {p: cag_series("county", COUNTY, p, 1, 0, 1895) for p in ("tavg", "tmax", "tmin", "pcp")}
    years = sorted({int(k[:4]) for k in m["tavg"]})
    ann = defaultdict(list)
    for y in years:
        for p in ("tavg", "tmax", "tmin", "pcp"):
            vals = [m[p].get(f"{y}{mm:02d}") for mm in range(1, 13)]
            if all(v is not None for v in vals):
                ann[p].append((y, round(sum(vals) if p == "pcp" else sum(vals) / 12, 2)))
    yrs = [y for y, _ in ann["tavg"]]
    out["years"] = yrs
    for p in ("tavg", "tmax", "tmin"):
        d = dict(ann[p]); out[p] = [d.get(y) for y in yrs]
    dp = dict(ann["pcp"]); out["pcp"] = [dp.get(y) for y in yrs]
    seasons = {"winter": (12, 1, 2), "spring": (3, 4, 5), "summer": (6, 7, 8), "fall": (9, 10, 11)}
    out["seasons"] = {}
    for name, mons in seasons.items():
        ys, vs = [], []
        for y in years:
            keys = [f"{y - 1 if (name == 'winter' and mm == 12) else y}{mm:02d}" for mm in mons]
            vals = [m["tavg"].get(k) for k in keys]
            if all(v is not None for v in vals):
                ys.append(y); vs.append(round(sum(vals) / 3, 2))
        out["seasons"][name] = {"years": ys, "tavg": vs, "trend": trends(ys, vs),
                                "early": period_mean(ys, vs, 1901, 1930), "recent": period_mean(ys, vs, 1991, 2020),
                                "last10": mean(vs[-10:])}
    out["trend"] = {p: trends(yrs, out[p]) for p in ("tavg", "tmax", "tmin", "pcp")}
    out["periods"] = {p: {"early": period_mean(yrs, out[p], 1901, 1930), "mid": period_mean(yrs, out[p], 1951, 1980),
                          "recent": period_mean(yrs, out[p], 1991, 2020), "last10": mean(out[p][-10:])}
                      for p in ("tavg", "tmax", "tmin", "pcp")}
    rank = sorted(zip(yrs, out["tavg"]), key=lambda x: -x[1])
    out["warmest"] = rank[:10]
    out["coldest"] = rank[-10:][::-1]
    out["wettest"] = sorted(zip(yrs, out["pcp"]), key=lambda x: -(x[1] or 0))[:10]
    # partial current year, month by month vs 1991-2020 normals
    cy = date.today().year
    norms = {mm: mean([m["tavg"].get(f"{y}{mm:02d}") for y in range(1991, 2021)]) for mm in range(1, 13)}
    pnorm = {mm: mean([m["pcp"].get(f"{y}{mm:02d}") for y in range(1991, 2021)]) for mm in range(1, 13)}
    out["this_year"] = [{"m": mm, "tavg": m["tavg"].get(f"{cy}{mm:02d}"), "norm": norms[mm],
                         "pcp": m["pcp"].get(f"{cy}{mm:02d}"), "pnorm": pnorm[mm]} for mm in range(1, 13)]
    out["monthly_norms"] = {"tavg": norms, "pcp": pnorm}
    try:
        out["coupling"] = coupling(m)
    except Exception as e:
        log("climate coupling failed", e)
    return out


def global_series():
    g = cag_series("global", "globe", "land_ocean", 12, 12, 1850)
    yrs = sorted(int(k) for k in g)
    return {"years": yrs, "anom_c": [g[str(y)] for y in yrs], "base": "1901-2000",
            "trend": trends(yrs, [g[str(y)] for y in yrs])}


# ---------------- daily station records ----------------
def station(st):
    js = get("https://data.rcc-acis.org/StnData", {"params": json.dumps({
        "sid": st["sid"], "sdate": "por", "edate": "por", "elems": "maxt,mint,pcpn,snow,snwd", "meta": "name,valid_daterange"})},
        timeout=300)
    by = defaultdict(list)
    for row in js["data"]:
        d = date.fromisoformat(row[0])
        by[d.year].append((d, *[num(v) for v in row[1:]]))
    years, M = [], defaultdict(list)
    first_year = None
    for y in sorted(by):
        rows = by[y]
        full = (date(y, 12, 31) - date(y, 1, 1)).days + 1
        tx = [r[1] for r in rows if r[1] is not None]
        tn = [r[2] for r in rows if r[2] is not None]
        pc = [r[3] for r in rows if r[3] is not None]
        tm = [(r[1] + r[2]) / 2 for r in rows if r[1] is not None and r[2] is not None]
        temp_ok = len(tm) >= 0.9 * full and y < date.today().year
        pcp_ok = len(pc) >= 0.9 * full and y < date.today().year
        if not (temp_ok or pcp_ok):
            continue
        first_year = first_year or y
        years.append(y)
        g = lambda ok, v: (round(v, 2) if isinstance(v, float) else v) if ok else None
        M["tmean"].append(g(temp_ok, sum(tm) / len(tm) if tm else None))
        M["hot90"].append(g(temp_ok, sum(1 for v in tx if v >= 90)))
        M["hot95"].append(g(temp_ok, sum(1 for v in tx if v >= 95)))
        M["warm70"].append(g(temp_ok, sum(1 for v in tn if v >= 70)))
        M["cold0"].append(g(temp_ok, sum(1 for v in tn if v <= 0)))
        M["ice"].append(g(temp_ok, sum(1 for v in tx if v <= 32)))
        M["hdd"].append(g(temp_ok, round(sum(max(0, 65 - v) for v in tm))))
        M["cdd"].append(g(temp_ok, round(sum(max(0, v - 65) for v in tm))))
        # freeze dates
        spring = [r for r in rows if r[0].month <= 6]
        fall = [r for r in rows if r[0].month >= 8]
        sp_ok = sum(1 for r in spring if r[2] is not None) >= 0.9 * len(spring) if spring else False
        fa_ok = sum(1 for r in fall if r[2] is not None) >= 0.9 * len(fall) if fall else False
        last = max((r[0] for r in spring if r[2] is not None and r[2] <= 32), default=None) if sp_ok else None
        first = min((r[0] for r in fall if r[2] is not None and r[2] <= 32), default=None) if fa_ok else None
        M["last_spring"].append(last.timetuple().tm_yday if last else None)
        M["first_fall"].append(first.timetuple().tm_yday if first else None)
        M["frost_free"].append((first - last).days - 1 if last and first else None)
        M["pcp"].append(g(pcp_ok, round(sum(pc), 2)))
        M["heavy1"].append(g(pcp_ok, sum(1 for v in pc if v >= 1.0)))
        M["max1"].append(g(pcp_ok, max(pc) if pc else None))
    # snow seasons Jul 1 .. Jun 30, labelled by the year the season ends
    seasons = defaultdict(list)
    for y, rows in by.items():
        for r in rows:
            seasons[r[0].year + (1 if r[0].month >= 7 else 0)].append(r)
    sy, snow, cover = [], [], []
    for y in sorted(seasons):
        rows = [r for r in seasons[y] if r[0].month in (10, 11, 12, 1, 2, 3, 4)]
        if y > date.today().year or (y == date.today().year and date.today().month < 7):
            continue
        sn = [r[4] for r in rows if r[4] is not None]
        sd = [r[5] for r in rows if r[5] is not None]
        if len(sn) >= 190:  # about 90% of the 212 days from October through April
            sy.append(y); snow.append(round(sum(sn), 1))
            cover.append(sum(1 for v in sd if v >= 1) if len(sd) >= 190 else None)
    metrics = {k: {"v": v, "trend": trends(years, v),
                   "early": period_mean(years, v, years[0] if years else 0, (years[0] if years else 0) + 29),
                   "recent": period_mean(years, v, 1991, 2020), "last10": mean(v[-10:])} for k, v in M.items()}
    metrics["snow"] = {"v": snow, "years": sy, "trend": trends(sy, snow), "recent": period_mean(sy, snow, 1991, 2020),
                       "early": period_mean(sy, snow, sy[0] if sy else 0, (sy[0] if sy else 0) + 29), "last10": mean(snow[-10:])}
    metrics["snow_cover"] = {"v": cover, "years": sy, "trend": trends(sy, cover), "recent": period_mean(sy, cover, 1991, 2020), "last10": mean(cover[-10:])}
    daily = daily_table(by)
    top = lambda k, rev=True: sorted([(y, v) for y, v in zip(years, M[k]) if v is not None], key=lambda x: -x[1] if rev else x[1])[:5]
    return {"id": st["id"], "name": st["name"], "note": st["note"], "years": years, "first": first_year,
            "m": metrics, "daily": daily, "top": {"hot90": top("hot90"), "pcp": top("pcp"), "max1": top("max1"), "cold0": top("cold0"),
                                    "frost_free_long": top("frost_free"), "tmean_warm": top("tmean")}}


# ---------------- day-of-year normals and records ----------------
def daily_table(by):
    """365 entries (Feb 29 folded into Feb 28): 1991-2020 normal high/low/precip, smoothed over +/-7 days,
    plus record high and low with the year they happened."""
    ref = date(2001, 1, 1)
    idx = lambda d: (date(2001, d.month, 28 if (d.month == 2 and d.day == 29) else d.day) - ref).days
    sx, sn, sp = [[] for _ in range(365)], [[] for _ in range(365)], [[] for _ in range(365)]
    rhi, rlo = [None] * 365, [None] * 365
    for y, rows in by.items():
        for d, tx, tn, pc, *_ in rows:
            i = idx(d)
            if tx is not None and (rhi[i] is None or tx > rhi[i][0] or (tx == rhi[i][0] and y > rhi[i][1])):
                rhi[i] = [tx, y]
            if tn is not None and (rlo[i] is None or tn < rlo[i][0] or (tn == rlo[i][0] and y > rlo[i][1])):
                rlo[i] = [tn, y]
            if 1991 <= y <= 2020:
                if tx is not None: sx[i].append(tx)
                if tn is not None: sn[i].append(tn)
                if pc is not None: sp[i].append(pc)
    raw = [[mean(a) for a in arr] for arr in (sx, sn, sp)]
    def smooth(v):
        out = []
        for i in range(365):
            w = [v[(i + k) % 365] for k in range(-7, 8) if v[(i + k) % 365] is not None]
            out.append(round(sum(w) / len(w), 2) if w else None)
        return out
    nhi, nlo, npc = (smooth(v) for v in raw)
    return {"base": "1991-2020", "nhi": nhi, "nlo": nlo, "npcp": [round(v, 3) if v is not None else None for v in npc],
            "rhi": rhi, "rlo": rlo}


# ---------------- month-by-month temperature vs precipitation link ----------------
def coupling(m):
    """Per calendar month: correlation between temperature and precipitation departures,
    after removing each year's 31-year running mean (so long-term trends can't create a link)."""
    import statistics
    out = []
    years = sorted({int(k[:4]) for k in m["tavg"]})
    for mm in range(1, 13):
        ys = [y for y in years if f"{y}{mm:02d}" in m["tavg"] and f"{y}{mm:02d}" in m["pcp"]]
        t = [m["tavg"][f"{y}{mm:02d}"] for y in ys]
        p = [math.log(m["pcp"][f"{y}{mm:02d}"] + 0.1) for y in ys]
        def det(v):
            return [v[i] - statistics.fmean([v[j] for j, yy in enumerate(ys) if abs(yy - y) <= 15]) for i, y in enumerate(ys)]
        ta, pa = det(t), det(p)
        n = len(ys)
        if n < 30:
            out.append(None); continue
        r = statistics.correlation(ta, pa)
        # warmest third vs coldest third: how much wetter (percent of normal precip)
        pn = [m["pcp"][f"{y}{mm:02d}"] for y in ys]
        order = sorted(range(n), key=lambda i: ta[i]); k = n // 3
        avg = statistics.fmean(pn)
        warm = statistics.fmean([pn[i] for i in order[-k:]]) / avg * 100
        cold = statistics.fmean([pn[i] for i in order[:k]]) / avg * 100
        z = 0.5 * math.log((1 + r) / (1 - r)) * math.sqrt(n - 3)
        pval = math.erfc(abs(z) / math.sqrt(2))
        out.append({"m": mm, "n": n, "r": round(r, 3), "p": float(f"{pval:.2g}"), "warm_pct": round(warm), "cold_pct": round(cold)})
    return out


def enso():
    """Latest Oceanic Nino Index values (3-month running means) from NOAA CPC."""
    txt = get("https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt", as_json=False, tries=3)
    rows = []
    for line in txt.splitlines()[1:]:
        f = line.split()
        if len(f) == 4:
            rows.append({"season": f[0], "year": int(f[1]), "anom": float(f[3])})
    last = rows[-1]
    a = last["anom"]
    state = "El Nino" if a >= 0.5 else "La Nina" if a <= -0.5 else "Neutral"
    return {"latest": last, "state": state, "recent": rows[-8:], "source": "NOAA CPC Oceanic Nino Index"}


def global_month():
    """Latest monthly global land and ocean departure, and its rank among the same month in every year."""
    g = cag_series("global", "globe", "land_ocean", 1, 0, 1850)
    last = max(g)
    same = sorted(((k, v) for k, v in g.items() if k[4:] == last[4:]), key=lambda x: -x[1])
    rank = [k for k, _ in same].index(last) + 1
    return {"ym": last, "anom_c": g[last], "rank": rank, "of": len(same), "base": "1901-2000"}


def run():
    out = {"generated": datetime.now(UTC).strftime("%Y-%m-%dT%H:%MZ"), "stations": {}, "errors": []}
    for name, fn in (("county", county), ("global", global_series), ("enso", enso), ("global_month", global_month)):
        try:
            out[name] = fn(); log("climate", name, "ok")
        except Exception as e:
            out["errors"].append(f"{name}: {e}"); log("climate", name, "failed", e)
    for st in STATIONS:
        try:
            out["stations"][st["id"]] = station(st); log("climate station", st["id"], "ok")
        except Exception as e:
            out["errors"].append(f"{st['id']}: {e}"); log("climate station", st["id"], "failed", e)
    save(path("climate", "summary.json"), out)
    return out


def monthly_export():
    """Monthly county values since 1895 (for analysis and the demo), saved next to the demo capture."""
    from .common import save, path
    out = {"county": COUNTY, "generated": datetime.now(UTC).strftime("%Y-%m-%dT%H:%MZ")}
    for p in ("tavg", "tmax", "tmin", "pcp"):
        out[p] = cag_series("county", COUNTY, p, 1, 0, 1895)
    save(path("preview", "county_monthly.json"), out)
    log("county monthly saved", len(out["tavg"]), "months")
