"""Download a year of observations and 1-7 day model forecasts for each study station and reduce them
to the scored quantities (daily high, overnight low, 12-hour precipitation, daily peak gust).

Resumable: each finished station is saved to data/study/daily/<ID>.json.gz and skipped next time.
Stays inside Open-Meteo's free-tier limits by budgeting weighted calls (more than 10 variables or more
than 2 weeks of data count as several calls) and stops cleanly on a 429."""
import math, os, sys, time
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import numpy as np
from common import DATA, MODELS, LEADS, YEAR, RateLimited, get, load_gz, load_json, log, save_gz, save_json

UTC = timezone.utc
START = datetime(YEAR - 1, 12, 30, tzinfo=UTC)
END = datetime(YEAR + 1, 1, 2, tzinfo=UTC)          # exclusive
N = int((END - START).total_seconds() // 3600)
VARS = ["temperature_2m", "precipitation", "wind_gusts_10m"]
DAY_CAP = int(os.environ.get("STUDY_DAY_UNITS", 9000))
RUN_CAP = int(os.environ.get("STUDY_RUN_UNITS", 3800))
DEADLINE = time.time() + float(os.environ.get("STUDY_MINUTES", 300)) * 60


def hour_index(dt):
    return int((dt - START).total_seconds() // 3600)


# ---------------- observations (Iowa Environmental Mesonet) ----------------
def fetch_obs(st):
    txt = get("https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py", {
        "station": st["id"], "data": ["tmpf", "p01i", "gust"], "tz": "Etc/UTC", "format": "onlycomma",
        "latlon": "no", "missing": "empty", "trace": "0.0001", "report_type": "3",
        "year1": START.year, "month1": START.month, "day1": START.day,
        "year2": END.year, "month2": END.month, "day2": END.day}, raw=True)
    T = np.full(N, np.nan); P = np.full(N, np.nan); G = np.full(N, np.nan)
    for line in txt.splitlines()[1:]:
        parts = line.split(",")
        if len(parts) < 5 or not parts[2]:
            continue
        t = datetime.strptime(parts[1], "%Y-%m-%d %H:%M").replace(tzinfo=UTC)
        t = t.replace(minute=0) + timedelta(hours=1 if t.minute >= 30 else 0)
        i = hour_index(t)
        if not 0 <= i < N:
            continue
        T[i] = float(parts[2])
        P[i] = float(parts[3]) if parts[3] else 0.0           # no precip group = no precip that hour
        if parts[4]:
            G[i] = float(parts[4]) * 1.15078                  # knots -> mph
    return T, P, G


# ---------------- model forecasts (Open-Meteo Previous Runs) ----------------
def months():
    d = date(START.year, START.month, 1)
    while datetime(d.year, d.month, d.day, tzinfo=UTC) < END:
        nxt = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
        a = max(d, START.date()); b = min(nxt - timedelta(days=1), (END - timedelta(hours=1)).date())
        yield a, b
        d = nxt


def units(nvars, days):
    return max(1.0, nvars / 10) * max(1.0, days / 14)


def fetch_models(st, budget):
    F = {(m, v, L): np.full(N, np.nan) for m in MODELS for v in VARS for L in LEADS}
    hourly = [f"{v}_previous_day{L}" for v in VARS for L in LEADS]
    for a, b in months():
        u = units(len(hourly) * len(MODELS), (b - a).days + 1)
        budget.spend(u)
        js = get("https://previous-runs-api.open-meteo.com/v1/forecast", {
            "latitude": st["lat"], "longitude": st["lon"], "hourly": ",".join(hourly), "models": ",".join(MODELS),
            "start_date": a.isoformat(), "end_date": b.isoformat(), "timezone": "GMT",
            "temperature_unit": "fahrenheit", "precipitation_unit": "inch", "wind_speed_unit": "mph"})
        h = js["hourly"]
        idx = [hour_index(datetime.fromisoformat(t).replace(tzinfo=UTC)) for t in h["time"]]
        for m in MODELS:
            for v in VARS:
                for L in LEADS:
                    col = h.get(f"{v}_previous_day{L}_{m}")
                    if col is None:
                        continue
                    arr = F[(m, v, L)]
                    for i, x in zip(idx, col):
                        if x is not None and 0 <= i < N:
                            arr[i] = x
        time.sleep(3)   # stay well under the per-minute limit
    return F


# ---------------- reduce to scored quantities ----------------
def windows(tzname):
    """Local-day windows (hour indexes) for the study year."""
    tz = ZoneInfo(tzname)
    out = {}
    d = date(YEAR, 1, 1)
    while d.year == YEAR:
        def rng(day, h0, h1):        # local hours h0..h1 inclusive (h1 may exceed 23)
            base = datetime(day.year, day.month, day.day, tzinfo=tz)
            return [hour_index((base + timedelta(hours=h)).astimezone(UTC)) for h in range(h0, h1 + 1)]
        out[d.isoformat()] = {"hi": rng(d, 7, 19), "lo": rng(d - timedelta(days=1), 19, 32), "g": rng(d, 0, 23)}
        d += timedelta(days=1)
    return out


def p12_windows():
    out = {}
    for k in range(0, 365 * 2 + 2):
        t0 = datetime(YEAR, 1, 1, tzinfo=UTC) + timedelta(hours=12 * k)
        if t0.year != YEAR:
            break
        out[t0.strftime("%Y-%m-%dT%H")] = [hour_index(t0 + timedelta(hours=h)) for h in range(1, 13)]   # hours ending 01..12
    return out


def reduce(T, P, G, series, tzname):
    W, W12 = windows(tzname), p12_windows()
    def agg(arr, idx, fn, need):
        v = arr[idx]
        ok = ~np.isnan(v)
        return round(float(fn(v[ok])), 2) if ok.sum() >= need else None
    def block(t, p, g, gneed=20):
        o = {"hi": {}, "lo": {}, "g": {}, "p12": {}}
        for d, w in W.items():
            for k, fn, need in (("hi", np.max, 10), ("lo", np.min, 11)):
                x = agg(t, w[k], fn, need)
                if x is not None:
                    o[k][d] = x
            if g is not None:
                x = agg(g, w["g"], np.max, gneed)
                if x is not None:
                    o["g"][d] = x
        for k, idx in W12.items():
            x = agg(p, idx, np.sum, 10)
            if x is not None:
                o["p12"][k] = round(x, 3)
        return o
    obs = block(T, P, G, gneed=1)     # stations report a gust only when it's gusty: score days with one
    f = {}
    for src, (t, p, g) in series.items():
        f[src] = {str(L): block(t[L], p[L], g[L]) for L in t}
    return obs, f


def build_series(F):
    series = {}
    for m in MODELS:
        series[m] = tuple({L: F[(m, v, L)] for L in LEADS} for v in VARS)
    # Clearsky blend: hour-by-hour average of the five models, when at least four have a value
    bl = []
    for v in VARS:
        byL = {}
        for L in LEADS:
            stack = np.vstack([F[(m, v, L)] for m in MODELS])
            cnt = (~np.isnan(stack)).sum(0)
            with np.errstate(all="ignore"):
                mean = np.nanmean(stack, 0)
            mean[cnt < 4] = np.nan
            byL[L] = mean
        bl.append(byL)
    series["blend"] = tuple(bl)
    return series


class Budget:
    def __init__(self):
        self.p = os.path.join(DATA, "budget.json")
        self.b = load_json(self.p, {})
        self.today = datetime.now(UTC).date().isoformat()
        self.run = 0.0

    def spend(self, u):
        used = self.b.get(self.today, 0.0)
        if used + u > DAY_CAP or self.run + u > RUN_CAP or time.time() > DEADLINE:
            raise BudgetDone(f"budget: today {used:.0f}/{DAY_CAP}, this run {self.run:.0f}/{RUN_CAP}")
        self.b[self.today] = used + u
        self.run += u
        save_json(self.p, self.b)


class BudgetDone(Exception):
    pass


def main():
    stations = load_json(os.path.join(DATA, "stations.json"))["stations"]
    only = set(sys.argv[1:])
    budget = Budget()
    done = 0
    for st in stations:
        if only and st["id"] not in only:
            continue
        dest = os.path.join(DATA, "daily", f"{st['id']}.json.gz")
        if os.path.exists(dest):
            continue
        try:
            T, P, G = fetch_obs(st)
            F = fetch_models(st, budget)
        except BudgetDone as e:
            log("stopping:", e); break
        except RateLimited as e:
            log("stopping: Open-Meteo rate limit reached", e); break
        except Exception as e:
            log("station failed", st["id"], str(e)[:200]); continue
        obs, f = reduce(T, P, G, build_series(F), st["tz"])
        save_gz(dest, {"id": st["id"], "region": st["region"], "obs": obs, "f": f})
        done += 1
        log("saved", st["id"], st["region"], "highs", len(obs["hi"]), "wet periods",
            sum(1 for v in obs["p12"].values() if v >= 0.01))
    left = sum(1 for st in stations if not os.path.exists(os.path.join(DATA, "daily", f"{st['id']}.json.gz")))
    log(f"this run: {done} stations, {budget.run:.0f} units; stations left: {left}")
    save_json(os.path.join(DATA, "progress.json"), {"left": left, "total": len(stations), "updated": datetime.now(UTC).isoformat()})


if __name__ == "__main__":
    main()
