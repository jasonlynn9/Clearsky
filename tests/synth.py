"""Synthetic dataset in the stored formats, for testing the scorer and showing the review screen layout.
Numbers are made up. Never publish them as results."""
import json, math, os, random, sys
from datetime import datetime, timedelta, timezone
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
UTC = timezone.utc

def build(root, days=40, end=datetime(2026, 12, 16, tzinfo=UTC)):
    os.environ["WX_DATA_DIR"] = root
    import importlib, wxhist.config as cfg
    importlib.reload(cfg)
    from wxhist import common, score
    importlib.reload(common); importlib.reload(score)
    rnd = random.Random(7)
    t0 = (end - timedelta(days=days)).replace(hour=0, minute=0)
    hours = [t0 + timedelta(hours=k) for k in range(days * 24 + 24 * 8)]
    def truth(t):
        d = (t - t0).total_seconds() / 86400
        temp = 34 + 8 * math.sin(d / 5) + 7 * math.sin((t.hour - 14) / 24 * 2 * math.pi)
        storm = math.sin(d * 1.3) > 0.82
        p = round(0.03 + 0.04 * rnd.random(), 3) if storm else 0.0
        return temp, p, storm
    T = {t: truth(t) for t in hours}
    for st in ("MTC", "DTW"):
        asos, s4 = {}, {}
        for t in hours:
            if t >= end:
                break
            temp, p, storm = T[t]
            wx = ("-SN" if temp < 32 else "-RA") if p else None
            asos[common.iso(t)] = {"tmp": round(temp + rnd.gauss(0, .5), 1), "dwp": round(temp - 5, 1), "wind": 8.0,
                                   "gust": 20.0 if storm else None, "pcp": p, "wx": wx}
            s4[common.iso(t)] = {"p": p}
        for name, obj in (("asos", asos), ("stage4", s4)):
            by = {}
            for k, v in obj.items():
                by.setdefault(k[:7], {})[k] = v
            for m, v in by.items():
                common.save(common.path("obs", name, st, f"{m}.json"), v)
        # models: error grows with lead; each model has its own bias
        for model, bias, sd in (("best_match", 0.3, 1.2), ("gfs_seamless", 1.5, 1.8), ("ecmwf_ifs025", -0.4, 1.1),
                                ("ncep_nbm_conus", 0.2, 1.0), ("gem_seamless", -1.2, 1.9), ("icon_seamless", 0.8, 1.5)):
            by = {}
            for t in hours:
                m = t.strftime("%Y-%m")
                f = by.setdefault(m, {"start": common.iso(t), "n": 0, "L": {str(L): {"tmp": [], "pcp": [], "snow": [], "gust": []} for L in range(8)}})
                f["n"] += 1
                temp, p, storm = T[t]
                for L in range(8):
                    e = rnd.gauss(bias, sd * (1 + L * .35))
                    miss = rnd.random() < .08 * (1 + L)
                    fp = 0.0 if miss else (p * rnd.uniform(.6, 1.4) if p else (0.01 if rnd.random() < .03 * (1 + L) else 0.0))
                    c = f["L"][str(L)]
                    c["tmp"].append(round(temp + e, 1)); c["pcp"].append(round(fp, 3))
                    c["snow"].append(round(fp * 7, 3) if temp + e < 32 else 0.0); c["gust"].append(round(18 + rnd.gauss(0, 4), 1))
            for m, f in by.items():
                common.save(common.path("fc", "om", model, st, f"{m}.json"), f)
        # NWS text forecasts twice a day, snapshots once a day
        nws, grid, met = {}, {}, {}
        d = t0
        while d < end:
            for hr, store in ((8, nws), (20, nws)):
                iss = d + timedelta(hours=hr)
                rec = {"issued": common.iso(iss), "h": {}, "p12": {}}
                for k in range(1, 7 * 8):
                    t = iss.replace(minute=0) + timedelta(hours=3 * k - iss.hour % 3)
                    if t not in T: continue
                    L = (t - iss).days
                    rec["h"][common.iso(t)] = {"tmp": round(T[t][0] + rnd.gauss(0.2, 1.0 * (1 + L * .3)))}
                    if t.hour in (0, 12):
                        win = [t - timedelta(hours=j) for j in range(12)]
                        tot = sum(T[w][1] for w in win if w in T)
                        temps = [T[w][0] for w in win if w in T]
                        pop = min(100, max(0, int(round((80 if tot else 10) + rnd.gauss(0, 15 * (1 + L * .2))) / 10) * 10))
                        rec["p12"][common.iso(t)] = {"pop": pop, "qpf": round(tot * rnd.uniform(.7, 1.2), 2) if L < 3 else None,
                                                     "mx" if t.hour == 0 else "mn": round((max if t.hour == 0 else min)(temps) + rnd.gauss(0, 1.5))}
                store[rec["issued"]] = rec
            for src, store, bias in (("nws_grid", grid, .1), ("metno", met, -.6)):
                iss = d + timedelta(hours=11)
                rec = {"issued": common.iso(iss), "h": {}}
                for k in range(1, 24 * 7):
                    t = iss.replace(minute=0) + timedelta(hours=k)
                    if t not in T: continue
                    L = (t - iss).days
                    temp, p, _ = T[t]
                    h = {"tmp": round(temp + rnd.gauss(bias, 1.1 * (1 + L * .3)), 1), "pcp": round(p * rnd.uniform(.5, 1.3), 4)}
                    if src == "nws_grid":
                        h["pop"] = 70 if p else 10
                        h["snow"] = round(h["pcp"] * 10, 3) if temp < 32 else 0
                    else:
                        h["sym"] = ("snow" if temp < 32 else "rain") if p else "cloudy"
                    rec["h"][common.iso(t)] = h
                store[rec["issued"]] = rec
            d += timedelta(days=1)
        for src, kind, store in (("nws", "fc", nws), ("nws_grid", "snap", grid), ("metno", "snap", met)):
            by = {}
            for k, v in store.items():
                by.setdefault(k[:7], []).append(v)
            for m, v in by.items():
                common.save(common.path(kind, src, st, f"{m}.json"), v)
    daily = {}
    day = t0.date()
    while day < end.date():
        tm = [T[t] for t in T if t.date() == day]
        sn = round(sum(p for temp, p, _ in tm if temp < 32) * 10, 1)
        daily.setdefault(day.strftime("%Y-%m"), {})[day.isoformat()] = {"US1MIMB0007": {"name": "SHELBY", "snow": sn, "pcpn": 0}}
        day += timedelta(days=1)
    for m, v in daily.items():
        common.save(common.path("obs", "daily", f"{m}.json"), v)
    return score.run(through=(end - timedelta(days=1)).date())

if __name__ == "__main__":
    s = build(sys.argv[1] if len(sys.argv) > 1 else "/tmp/wxsynth")
    m = s["m"]["30"]["MTC"]
    for src in m:
        print(src, json.dumps(m[src].get("1")))
