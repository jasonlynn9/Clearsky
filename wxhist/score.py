import os
"""Compare every source's forecasts with what happened. Writes data/scores/summary.json and per-month replays."""
import math, os, glob
from collections import defaultdict
from datetime import datetime, date, timedelta
from . import config, biascorr
from .common import load, save, path, iso, parse_iso, log, UTC, LOCAL, tz_of

H = timedelta(hours=1)
WINDOWS = {"30": 30, "90": 90, "365": 365, "all": None}


# ---------------- loading ----------------
def _months(prefix):
    out = {}
    for f in sorted(glob.glob(os.path.join(config.DATA_DIR, *prefix, "*.json"))):
        out.update(load(f, {}))
    return out


def load_obs(st):
    return _months(["obs", "asos", st]), _months(["obs", "stage4", st])


def load_daily():
    return _months(["obs", "daily"])


QC = []  # model months dropped as broken archive data


def _lead_bias(js, asos, L):
    t0 = parse_iso(js["start"])
    errs = []
    for k, v in enumerate(js["L"].get(L, {}).get("tmp", [])):
        o = (asos.get(iso(t0 + k * H)) or {}).get("tmp")
        if v is not None and o is not None:
            errs.append(v - o)
    return (sum(errs) / len(errs), len(errs)) if errs else (0, 0)


def load_model(model, st, asos=None):
    """-> {L: {iso: rec}}. Months whose temperatures are off by more than 8 degrees on average
    against the station are treated as a broken archive and skipped (e.g. NBM, November 2024)."""
    by = defaultdict(dict)
    if asos is None:
        asos = _months(["obs", "asos", st])
    for f in sorted(glob.glob(os.path.join(config.DATA_DIR, "fc", "om", model, st, "*.json"))):
        js = load(f)
        for L in list(js["L"]):
            bias, n = _lead_bias(js, asos, L)
            if n > 200 and abs(bias) > 8:
                QC.append({"model": model, "station": st, "month": js["start"][:7], "lead": int(L), "bias": round(bias, 1)})
                log(f"QC: dropping {model} {st} {js['start'][:7]} lead {L} (average error {bias:+.1f} degrees)")
                del js["L"][L]
        t0 = parse_iso(js["start"])
        for L, cols in js["L"].items():
            L = int(L)
            for k in range(js["n"]):
                rec = {v: arr[k] for v, arr in cols.items() if k < len(arr) and arr[k] is not None}
                if rec:
                    by[L][iso(t0 + k * H)] = rec
    return by


def _issues(kind, src, st):
    out = []
    for f in sorted(glob.glob(os.path.join(config.DATA_DIR, kind, src, st, "*.json"))):
        if f.endswith(".sealed.json"):  # licensed data: readable only with the repo secret
            from .common import load_sealed
            out += load_sealed(f, [], config.ACCUWEATHER_KEY)
        else:
            out += load(f, [])
    return sorted(out, key=lambda r: r["issued"])


AW_LOW_SHIFT = 1   # AccuWeather's daily minimum is the night after its date (7 AM to 7 AM); our low for day d is the night before d


def aw_daily(st):
    """Highs and lows from AccuWeather's 15-day forecasts in the sealed raw archive.
    Lead = whole days from issue to mid-afternoon (high) or 3 AM (low) of the day; latest issue wins."""
    from .common import load_sealed
    tz = tz_of(st)
    hi, lo = defaultdict(dict), defaultdict(dict)
    for f in sorted(glob.glob(os.path.join(config.DATA_DIR, "private", "accuweather", "raw", "*.sealed.json"))):
        day = os.path.basename(f)[:10]
        raw = load_sealed(f, {}, config.ACCUWEATHER_KEY) if config.ACCUWEATHER_KEY else {}
        for key in sorted(raw):
            if not key.endswith(f" daily {st}"):
                continue
            issued = datetime.strptime(day + key[:4], "%Y-%m-%d%H%M").replace(tzinfo=UTC)
            for r in (raw[key] or {}).get("DailyForecasts", []):
                try:
                    dd = parse_iso(r["Date"]).astimezone(tz).date()
                    mx, mn = r["Temperature"]["Maximum"]["Value"], r["Temperature"]["Minimum"]["Value"]
                except (KeyError, TypeError, ValueError):
                    continue
                Lh = lead_of(iso(datetime(dd.year, dd.month, dd.day, 15, tzinfo=tz)), iso(issued))
                dl = dd + timedelta(days=AW_LOW_SHIFT)
                Ll = lead_of(iso(datetime(dl.year, dl.month, dl.day, 3, tzinfo=tz)), iso(issued))
                if 0 <= Lh <= 14 and mx is not None:
                    hi[Lh][dd] = mx
                if 0 <= Ll <= 14 and mn is not None:
                    lo[Ll][dl] = mn
    return hi, lo

def lead_of(valid, issued):
    return int((parse_iso(valid) - parse_iso(issued)).total_seconds() // 86400)


def by_lead(issues, field="h"):
    """Latest issue wins for each (lead, valid time)."""
    by = defaultdict(dict)
    for r in issues:
        for t, rec in r.get(field, {}).items():
            L = lead_of(t, r["issued"])
            if 0 <= L <= 7:
                by[L][t] = rec
    return by


# ---------------- truth helpers ----------------
def obs_type(hours, asos):
    snow = rain = ice = False
    for t in hours:
        wx = (asos.get(t) or {}).get("wx") or ""
        for code in wx.split():
            c = code.lstrip("+-").replace("VC", "")
            if any(x in c for x in ("FZRA", "FZDZ", "PL", "IP")):
                ice = True
            elif any(x in c for x in ("SN", "SG")):
                snow = True
            elif any(x in c for x in ("RA", "DZ")):
                rain = True
    return "ice" if ice else "mix" if snow and rain else "snow" if snow else "rain" if rain else None


def category_from_amounts(liquid, snow_liquid, ice=False):
    if liquid is None or liquid < 0.005:
        return None
    if ice:
        return "ice"
    f = min(1.0, (snow_liquid or 0) / liquid)
    return "snow" if f >= 0.8 else "rain" if f <= 0.2 else "mix"


def window_hours(end, n=12):
    e = parse_iso(end) if isinstance(end, str) else end
    return [iso(e - k * H) for k in range(n)][::-1]


def local_day_hours(d, h0, h1, tz=None):
    """ISO hours from local hour h0 on day d to local hour h1 (may be next day via h1>24), in the station's time zone."""
    start = datetime(d.year, d.month, d.day, tzinfo=tz or LOCAL) + timedelta(hours=h0)
    n = h1 - h0
    return [iso(start + k * H) for k in range(n + 1)]


# ---------------- per-source forecast extraction ----------------

def pmm_apply(ser, parts, key):
    """Probability-matched average for one field, day by day (local time): each day keeps the plain
    model-average total, redistributed by rank so light or scattered events aren't smeared away."""
    from zoneinfo import ZoneInfo
    tz = ZoneInfo("America/Detroit")
    days = defaultdict(list)
    for t in ser:
        vals = [p[t][key] for p in parts if t in p and p[t].get(key) is not None]
        if len(vals) >= 3:
            days[parse_iso(t).astimezone(tz).date()].append((t, sum(vals) / len(vals), vals))
    for rows in days.values():
        M = max(1, round(sum(len(r[2]) for r in rows) / len(rows)))
        pool = sorted((v for r in rows for v in r[2]), reverse=True)
        order = sorted(rows, key=lambda r: -r[1])
        newv = {}
        for k, (t, mean, _) in enumerate(order):
            g = pool[k * M:k * M + M]
            newv[t] = sum(g) / M if (mean > 0 and g) else 0.0
        tot, got = sum(r[1] for r in rows), sum(newv.values())
        for t, v in newv.items():
            ser[t][key] = round(v * (tot / got) if got > 0 else 0.0, 4)


class Source:
    def __init__(self, sid, st, cache):
        self.sid, self.st = sid, st
        kind = config.SOURCES[sid][1]
        self.series = {}   # L -> {iso: rec}
        self.p12 = {}      # L -> {iso_end: rec}   (NWS text only)
        self.dhi, self.dlo = {}, {}   # L -> {date: value}  (AccuWeather 15-day forecasts)
        if kind == "model":
            self.series = cache.setdefault(("m", sid, st), load_model(sid.split(":", 1)[1], st))
            self.snow_ratio = 7.0
        elif sid == "nws":
            iss = _issues("fc", "nws", st)
            self.series, self.p12 = by_lead(iss, "h"), by_lead(iss, "p12")
            self.first = iss[0]["issued"] if iss else None
        elif sid in ("nws_grid", "metno", "accuweather"):
            self.series = by_lead(_issues("snap", sid, st), "h")
            self.snow_ratio = 10.0
            if sid == "accuweather":
                self.dhi, self.dlo = aw_daily(st)
        elif sid == "blend":
            parts = [cache.setdefault(("m", "om:" + m, st), load_model(m, st)) for m in config.BLEND_MODELS]
            for L in range(0, 8):
                times = set().union(*[set(p.get(L, {})) for p in parts])
                out = {}
                for t in times:
                    recs = [p[L][t] for p in parts if t in p.get(L, {})]
                    if len(recs) < 3:
                        continue
                    r = {}
                    for k in ("tmp", "dwp", "pcp", "snow", "gust", "wind"):
                        v = [x[k] for x in recs if x.get(k) is not None]
                        if len(v) >= 2:
                            r[k] = round(sum(v) / len(v), 3 if k in ("pcp", "snow") else 1)
                    wcs = [x.get("wc") for x in recs if x.get("wc") is not None]
                    if wcs:
                        r["wc"] = max(set(wcs), key=wcs.count)
                    out[t] = r
                self.series[L] = out
            self.snow_ratio = 7.0
        elif sid == "clearsky_blend":
            # What the app shows with its default "blend" setting: 5-model average temperatures,
            # amounts, rain/snow split and gusts (since Dec 18, 2026; before that amounts and gusts were
            # best-match), plus NWS chances when a snapshot exists.
            bl = Source("blend", st, cache)
            grid = by_lead(_issues("snap", "nws_grid", st), "h")
            best = cache.setdefault(("m", "om:best_match", st), load_model("best_match", st))
            for L in set(bl.series) | set(best):
                s = {}
                for t in set(bl.series.get(L, {})) | set(best.get(L, {})):
                    b, m, g = bl.series.get(L, {}).get(t) or {}, best.get(L, {}).get(t) or {}, grid.get(L, {}).get(t) or {}
                    tmp = b.get("tmp", m.get("tmp"))
                    if tmp is None and m.get("pcp") is None:
                        continue
                    pick = lambda k: b.get(k) if b.get(k) is not None else m.get(k)
                    s[t] = {"tmp": tmp, "pop": g.get("pop"), "pcp": pick("pcp"), "snow": pick("snow"),
                            "gust": pick("gust"), "wc": m.get("wc", b.get("wc"))}
                self.series[L] = s
            self.snow_ratio = 7.0
        elif sid == "clearsky":
            grid = by_lead(_issues("snap", "nws_grid", st), "h")
            best = cache.setdefault(("m", "om:best_match", st), load_model("best_match", st))
            for L in set(grid) | set(best):
                s = {}
                for t in set(grid.get(L, {})) & set(best.get(L, {})):
                    g, b = grid[L][t], best[L][t]
                    s[t] = {"tmp": g.get("tmp", b.get("tmp")), "pop": g.get("pop"), "pcp": b.get("pcp"),
                            "snow": b.get("snow"), "gust": g.get("gust", b.get("gust")), "wc": b.get("wc")}
                self.series[L] = s
            self.snow_ratio = 7.0

    def val(self, L, t, k):
        return (self.series.get(L, {}).get(t) or {}).get(k)

    def agg(self, L, hours, k, fn, need=0.8):
        vals = [self.val(L, t, k) for t in hours]
        vals = [v for v in vals if v is not None]
        if not vals or len(vals) < need * len(hours) and self.sid != "nws":
            return None
        return fn(vals)

    # 12-hour period ending at `end`
    def period(self, L, end):
        hours = window_hours(end)
        if self.sid == "nws":
            p = self.p12.get(L, {}).get(end) or {}
            letters = defaultdict(str)
            for t in hours:
                rec = self.val(L, t, "rain"), self.val(L, t, "sn"), self.val(L, t, "fzra"), self.val(L, t, "sleet")
                for name, v in zip(("rain", "snow", "ice", "ice"), rec):
                    if v and v in "CLDO":
                        letters[name] += v
            ty = "ice" if letters["ice"] else "mix" if letters["rain"] and letters["snow"] else \
                 "snow" if letters["snow"] else "rain" if letters["rain"] else None
            sn = p.get("snow")
            return {"pcp": p.get("qpf"), "pop": p.get("pop"), "ty": ty,
                    "snow": (sn[0] + sn[1]) / 2 if sn else None}
        pcp = self.agg(L, hours, "pcp", sum)
        snow = self.agg(L, hours, "snow", sum)
        pop = self.agg(L, hours, "pop", max, need=0.5)
        ice = any((self.val(L, t, "wc") or 0) in (56, 57, 66, 67) for t in hours)
        syms = "".join(self.val(L, t, "sym") or "" for t in hours)
        if self.sid == "metno" and pcp is not None and pcp >= 0.005:
            ty = "mix" if "sleet" in syms or ("snow" in syms and "rain" in syms) else \
                 "snow" if "snow" in syms else "rain" if "rain" in syms else None
        else:
            ty = category_from_amounts(pcp, (snow or 0) / self.snow_ratio if snow is not None else None, ice)
        return {"pcp": pcp, "pop": pop, "ty": ty, "snow": snow}

    def hilo(self, L, d):
        if self.sid == "nws":
            # The forecast table's columns sit on fixed UTC hours (00Z / 12Z), so their local hour depends on
            # the office's time zone and daylight time. Accept the nearest evening / morning column.
            def pick(hours, k):
                for hh in hours:
                    v = (self.p12.get(L, {}).get(iso(datetime(d.year, d.month, d.day, hh, tzinfo=tz_of(self.st)))) or {}).get(k)
                    if v is not None:
                        return v
            # Offices put these columns at different local hours (Detroit 7 PM / 7 AM, San Francisco 4 PM / 4 AM).
            return pick((19, 20, 18, 21, 16, 17), "mx"), pick((7, 8, 6, 9, 4, 5), "mn")
        tz = tz_of(self.st)
        hi = self.agg(L, local_day_hours(d, 7, 19, tz), "tmp", max)
        lo = self.agg(L, local_day_hours(d - timedelta(days=1), 19, 32, tz), "tmp", min)
        # Past AccuWeather's 5-day hourly forecast, use its 15-day forecast's highs and lows.
        if hi is None and self.dhi:
            hi = self.dhi.get(L, {}).get(d)
        if lo is None and self.dlo:
            lo = self.dlo.get(L, {}).get(d)
        return hi, lo

    def gust(self, L, d):
        hrs = local_day_hours(d, 0, 23, tz_of(self.st))
        g = self.agg(L, hrs, "gust", max, need=0.5)
        if g is None and self.sid == "nws":
            g = self.agg(L, hrs, "wind", max, need=0.1)
        return g


# ---------------- aggregation ----------------
TB = (10, 32, 50, 70, 85)          # observed temperature edges, F: <10, 10-32, 32-50, 50-70, 70-85, 85+
PB = (0.10, 0.25, 0.50)            # observed 12 h precip edges, in: .01-.10, .10-.25, .25-.50, .50+
GB = (20, 35)                      # observed peak gust edges, mph: <20, 20-35, 35+
def bucket(v, edges):
    return sum(1 for e in edges if v >= e)
SEASON = {12: 0, 1: 0, 2: 0, 3: 1, 4: 1, 5: 1, 6: 2, 7: 2, 8: 2, 9: 3, 10: 3, 11: 3}


class Acc:
    def __init__(self):
        self.s = defaultdict(float)

    def add(self, k, v=1.0):
        self.s[k] += v

    def out(self):
        s = self.s
        r = {}
        def mae(p):
            n = s[p + "_n"]
            return [round(s[p + "_ae"] / n, 2), round(s[p + "_e"] / n, 2), int(n)] if n else None
        for p in ("t", "hi", "lo", "sn"):
            r[p] = mae(p)
        h, m, f, c = s["p_h"], s["p_m"], s["p_f"], s["p_c"]
        r["p"] = [round(h / (h + m), 3) if h + m else None, round(f / (h + f), 3) if h + f else None,
                  round(h / (h + m + f), 3) if h + m + f else None, int(h + m), int(h + m + f + c)] if h + m + f + c else None
        r["pa"] = [round(s["pa_ae"] / s["pa_n"], 3), int(s["pa_n"])] if s["pa_n"] else None
        r["b"] = [round(s["b_se"] / s["b_n"], 3), int(s["b_n"])] if s["b_n"] else None
        r["ty"] = [round(s["ty_ok"] / s["ty_n"], 3), int(s["ty_n"])] if s["ty_n"] else None
        r["g"] = [round(s["g_ae"] / s["g_n"], 1), int(s["g_n"])] if s["g_n"] else None
        # accuracy broken out by what actually happened
        for key, nb, kind in (("tb", len(TB) + 1, "ae"), ("hs", 4, "ae"), ("gb", len(GB) + 1, "ae"), ("pb", len(PB) + 1, "hit")):
            row = []
            for i in range(nb):
                n = s[f"{key}{i}_n"]
                row.append(None if not n else [round(s[f"{key}{i}_{kind}"] / n, 3 if kind == "hit" else 2), int(n)])
            if any(row):
                r[key] = row
        return {k: v for k, v in r.items() if v}


MATCH_ANCHOR = os.environ.get("WX_MATCH_ANCHOR", "accuweather")

def run(through=None):
    QC.clear()
    today = datetime.now(UTC).date()
    through = through or today - timedelta(days=1)
    daily = load_daily()
    daily_st = {}
    cache, days_out = {}, defaultdict(dict)
    longacc = defaultdict(lambda: [0.0, 0.0, 0])
    bias_out = {}
    acc = defaultdict(Acc)                 # (window, st, src, L)
    rel = defaultdict(lambda: [[0, 0] for _ in range(11)])  # (window, st, src) -> bins of [n, wet]
    first_day = None
    for st in config.STATIONS:
        sid_st = st["id"]
        asos, s4 = load_obs(sid_st)
        daily_st[sid_st] = _months(["obs", "daily_st", sid_st])
        if not asos:
            log("no observations for", sid_st)
            continue
        d0 = parse_iso(min(asos)).astimezone(tz_of(sid_st)).date() + timedelta(days=1)
        first_day = min(first_day or d0, d0)
        srcs = {sid: Source(sid, sid_st, cache) for sid in config.SOURCES}
        if "clearsky_bc" in srcs:
            # The blend after the app's own correction, rebuilt day by day from errors known at the time.
            bc = srcs["clearsky_bc"]
            bc.series = biascorr.corrected_series(srcs["clearsky_blend"].series, asos, tz_of(sid_st), through)
            bc.snow_ratio = 7.0
            bias_out[sid_st] = biascorr.table(srcs["clearsky_blend"].series, asos, tz_of(sid_st), through)
        d = d0
        while d <= through:
            age = (through - d).days
            wins = [w for w, n in WINDOWS.items() if n is None or age < n]
            wins.append(f"y{d.year}")  # per-year scores, for "is it getting better?"
            ob = {}
            # --- temperatures
            tzs = tz_of(sid_st)
            hi_h, lo_h = local_day_hours(d, 7, 19, tzs), local_day_hours(d - timedelta(days=1), 19, 32, tzs)
            hv = [asos[t]["tmp"] for t in hi_h if t in asos and asos[t].get("tmp") is not None]
            lv = [asos[t]["tmp"] for t in lo_h if t in asos and asos[t].get("tmp") is not None]
            ob["hi"] = max(hv) if len(hv) >= 10 else None
            ob["lo"] = min(lv) if len(lv) >= 11 else None
            day_hours = local_day_hours(d, 0, 23, tzs)
            gv = [max(asos[t].get("gust") or 0, asos[t].get("wind") or 0) for t in day_hours if t in asos]
            ob["g"] = max(gv) if len(gv) >= 18 else None
            # --- precipitation, two 12 h periods ending 7 AM and 7 PM local (12Z / 00Z)
            ends = [iso(datetime(d.year, d.month, d.day, 12, tzinfo=UTC)), iso(datetime(d.year, d.month, d.day, 0, tzinfo=UTC) + timedelta(days=1))]
            per_obs = {}
            for e in ends:
                hrs = window_hours(e)
                sv = [s4[t]["p"] for t in hrs if t in s4 and s4[t].get("p") is not None]
                av = [asos[t]["pcp"] for t in hrs if t in asos and asos[t].get("pcp") is not None]
                amt = sum(sv) if len(sv) >= 11 else (sum(av) if len(av) >= 10 else None)
                per_obs[e] = {"pcp": amt, "ty": obs_type(hrs, asos) if amt and amt >= 0.01 else None}
            # --- snowfall: volunteer reports dated d cover ~7 AM d-1 to 7 AM d
            dd = (daily_st.get(sid_st) or {}).get(d.isoformat())
            if dd is None and sid_st in ("MTC", "DTW"):  # older days: the shared area around home
                dd = daily.get(d.isoformat())
            reps = [r["snow"] for r in (dd or {}).values() if r.get("snow") is not None]
            ob["sn"] = round(sum(reps) / len(reps), 1) if reps else None
            ob["p"] = round(sum(v["pcp"] for v in per_obs.values()), 2) if all(v["pcp"] is not None for v in per_obs.values()) else None
            ob["ty"] = next((v["ty"] for v in per_obs.values() if v["ty"]), None)
            replay = {"obs": ob, "f": {}}
            AW = srcs.get("accuweather")
            if AW is not None:
                for L in range(8, 15):
                    for k, fv in (("hi", AW.dhi.get(L, {}).get(d)), ("lo", AW.dlo.get(L, {}).get(d))):
                        if fv is not None and ob.get(k) is not None:
                            x = longacc[(sid_st, L, k)]
                            x[0] += abs(fv - ob[k]); x[1] += fv - ob[k]; x[2] += 1
            snow_end = iso(datetime(d.year, d.month, d.day, 12, tzinfo=UTC))
            # Same-days comparison ("aw" window): every source scored only where the anchor source
            # (AccuWeather) also has a forecast for that hour, day or rain period, at the same lead.
            G = {}
            A = srcs.get(MATCH_ANCHOR)
            if A is not None and (A.series or A.p12):
                for L in range(0, 8):
                    if not A.series.get(L) and not A.p12.get(L) and not A.dhi.get(L):
                        continue
                    ahi, alo = A.hilo(L, d)
                    G[L] = {"t": {t for t in day_hours if A.val(L, t, "tmp") is not None},
                            "hi": ahi is not None, "lo": alo is not None,
                            "p": {e for e in ends if A.period(L, e)["pcp"] is not None or A.period(L, e)["pop"] is not None},
                            "g": A.gust(L, d) is not None,
                            "sn": A.agg(L, window_hours(snow_end, 24), "snow", sum) is not None}
            for sid, S in srcs.items():
                for L in range(0, 8):
                    if not S.series.get(L) and not S.p12.get(L) and not S.dhi.get(L):
                        continue
                    a = [acc[(w, sid_st, sid, L)] for w in wins]
                    g_ = G.get(L)
                    am = [acc[("aw", sid_st, sid, L)]] if g_ else []
                    fr = {}
                    # hourly temperature
                    for t in day_hours:
                        fv, ovr = S.val(L, t, "tmp"), (asos.get(t) or {}).get("tmp")
                        if fv is not None and ovr is not None:
                            kb = f"tb{bucket(ovr, TB)}"
                            for x in a + (am if g_ and t in g_["t"] else []):
                                x.add("t_ae", abs(fv - ovr)); x.add("t_e", fv - ovr); x.add("t_n")
                                x.add(kb + "_ae", abs(fv - ovr)); x.add(kb + "_n")
                    hi, lo = S.hilo(L, d)
                    fr["hi"], fr["lo"] = hi, lo
                    for k, fv in (("hi", hi), ("lo", lo)):
                        if fv is not None and ob[k] is not None:
                            ks = f"hs{SEASON[d.month]}"
                            for x in a + (am if g_ and g_[k] else []):
                                x.add(k + "_ae", abs(fv - ob[k])); x.add(k + "_e", fv - ob[k]); x.add(k + "_n")
                                x.add(ks + "_ae", abs(fv - ob[k])); x.add(ks + "_n")
                    # precipitation periods
                    pers = {e: S.period(L, e) for e in ends}
                    pops = [p["pop"] for p in pers.values() if p["pop"] is not None]
                    for e in ends:
                        fp, op = pers[e], per_obs[e]
                        if op["pcp"] is None:
                            continue
                        ow = op["pcp"] >= 0.01
                        fw = fp["pcp"] >= 0.01 if fp["pcp"] is not None else (fp["pop"] >= 50 if fp["pop"] is not None else None)
                        ap = a + (am if g_ and e in g_["p"] else [])
                        if fw is not None:
                            for x in ap:
                                x.add("p_h" if fw and ow else "p_m" if ow else "p_f" if fw else "p_c")
                            if ow:
                                kp = f"pb{bucket(op['pcp'], PB)}"
                                for x in a:
                                    x.add(kp + "_hit", 1.0 if fw else 0.0); x.add(kp + "_n")
                        if fp["pcp"] is not None and (ow or fp["pcp"] >= 0.01):
                            for x in ap:
                                x.add("pa_ae", abs(fp["pcp"] - op["pcp"])); x.add("pa_n")
                        if fp["pop"] is not None:
                            for x in ap:
                                x.add("b_se", (fp["pop"] / 100 - ow) ** 2); x.add("b_n")
                            if 1 <= L <= 3:
                                for w in wins:
                                    b = rel[(w, sid_st, sid)][min(10, int(round(fp["pop"] / 10)))]
                                    b[0] += 1; b[1] += ow
                        if op["ty"] and fp["ty"]:
                            for x in ap:
                                x.add("ty_ok", fp["ty"] == op["ty"]); x.add("ty_n")
                    amts = [p["pcp"] for p in pers.values()]
                    fr["p"] = round(sum(amts), 2) if all(v is not None for v in amts) else None
                    fr["pop"] = max(pops) if pops else None
                    fr["ty"] = next((p["ty"] for p in pers.values() if p["ty"]), None)
                    # snowfall (24 h ending 7 AM)
                    if S.sid == "nws":
                        parts = [S.period(L, iso(parse_iso(snow_end) - timedelta(hours=12)))["snow"], S.period(L, snow_end)["snow"]]
                        fs = sum(parts) if all(p is not None for p in parts) else None
                    else:
                        fs = S.agg(L, window_hours(snow_end, 24), "snow", sum)
                    fr["sn"] = round(fs, 1) if fs is not None else None
                    if fs is not None and ob["sn"] is not None and (fs >= 0.1 or ob["sn"] >= 0.1):
                        for x in a + (am if g_ and g_["sn"] else []):
                            x.add("sn_ae", abs(fs - ob["sn"])); x.add("sn_e", fs - ob["sn"]); x.add("sn_n")
                    g = S.gust(L, d)
                    fr["g"] = round(g) if g is not None else None
                    if g is not None and ob["g"] is not None:
                        kg = f"gb{bucket(ob['g'], GB)}"
                        for x in a + (am if g_ and g_["g"] else []):
                            x.add("g_ae", abs(g - ob["g"])); x.add("g_n")
                            x.add(kg + "_ae", abs(g - ob["g"])); x.add(kg + "_n")
                    if any(v is not None for v in fr.values()) and L >= 1:
                        if sid == "accuweather":
                            continue  # not republished; only aggregate scores
                        replay["f"].setdefault(sid, {})[str(L)] = {k: (round(v, 1) if isinstance(v, float) else v) for k, v in fr.items() if v is not None}
            days_out[d.isoformat()][sid_st] = replay
            d += timedelta(days=1)

    m = defaultdict(lambda: defaultdict(lambda: defaultdict(dict)))
    for (w, s, src, L), x in acc.items():
        o = x.out()
        if o:
            m[w][s][src][str(L)] = o
    rl = defaultdict(lambda: defaultdict(dict))
    for (w, s, src), bins in rel.items():
        if w.startswith("y"):
            continue
        rl[w][s][src] = [[k * 10, n, round(wet / n, 3) if n else None] for k, (n, wet) in enumerate(bins)]
    summary = {
        "generated": iso(datetime.now(UTC)), "through": through.isoformat(),
        "first": first_day.isoformat() if first_day else None,
        "windows": {w: {"days": n, "start": (through - timedelta(days=n - 1)).isoformat() if n else (first_day.isoformat() if first_day else None)} for w, n in WINDOWS.items()},
        "stations": [{"id": s["id"], "name": s["name"], "area": s.get("area", s["name"])} for s in config.STATIONS],
        "sources": {k: {"name": v[0], "kind": v[1]} for k, v in config.SOURCES.items()},
        "m": m, "rel": rl, "qc": QC,
        "aw_long": {s_: {str(L): {k: [round(v[0] / v[2], 2), round(v[1] / v[2], 2), v[2]]
                                  for (s2, L2, k), v in longacc.items() if s2 == s_ and L2 == L and v[2]}
                         for L in range(8, 15)} for s_ in {k[0] for k in longacc}},
        "matched": {"window": "aw", "anchor": MATCH_ANCHOR,
                    "about": "m['aw']: every source scored only on the hours, days and rain periods the anchor source also forecast, at the same lead."},
        "buckets": {"tb": TB, "pb": PB, "gb": GB, "hs": ["Winter", "Spring", "Summer", "Fall"]},
    }
    save(path("scores", "summary.json"), summary)
    stmeta = {s["id"]: s for s in config.STATIONS}
    save(path("scores", "bias.json"), {
        "generated": summary["generated"], "through": through.isoformat(),
        "about": "Subtract from the 5-model blend: per lead day (0 = today), daily high and overnight low. "
                 "Exponentially weighted recent error, 30-day half-life, shrunk toward zero.",
        "half_life": biascorr.HALF_LIFE,
        "stations": {k: dict(v, lat=stmeta[k]["lat"], lon=stmeta[k]["lon"], area=stmeta[k].get("area", stmeta[k]["name"]))
                     for k, v in bias_out.items()}})
    months = defaultdict(dict)
    for dkey, v in days_out.items():
        months[dkey[:7]][dkey] = v
    for mo, v in months.items():
        save(path("scores", "days", f"{mo}.json"), v)
    save(path("scores", "index.json"), {"months": sorted(months), "through": through.isoformat()})
    log(f"scored {len(days_out)} days through {through}")
    return summary
