"""Score the study per PROTOCOL.md and write data/study/results.json."""
import glob, os
from datetime import date, timedelta
import numpy as np
from common import DATA, MODELS, LEADS, YEAR, REGIONS, load_gz, log, save_json

HALF_LIFE, PRIOR, CAP = 30.0, 10.0, 8.0
SOURCES = ["clearsky", "blend"] + MODELS
REF = "clearsky"
GROUPS = {"1-3": [1, 2, 3], "4-7": [4, 5, 6, 7]}
REPS = int(os.environ.get("STUDY_REPS", 2000))
DAYS = [date(YEAR, 1, 1) + timedelta(days=i) for i in range((date(YEAR + 1, 1, 1) - date(YEAR, 1, 1)).days)]
DI = {d.isoformat(): i for i, d in enumerate(DAYS)}
RNAMES = list(REGIONS)


def self_correct(blend, obs, L, kind):
    """Causal exponentially weighted error of the blend at this station and lead, subtracted per day."""
    a = 0.5 ** (1 / HALF_LIFE)
    se = sn = 0.0
    hist, out = {}, {}
    fc = blend.get(kind, {})
    for d in DAYS:
        k = d.isoformat()
        se, sn = se * a, sn * a
        if k in fc and k in obs.get(kind, {}):
            se += fc[k] - obs[kind][k]; sn += 1
        hist[k] = max(-CAP, min(CAP, se / (sn + PRIOR)))
    for k, v in fc.items():
        known = (date.fromisoformat(k) - timedelta(days=L + 1)).isoformat()
        out[k] = round(v - hist.get(known, 0.0), 2)
    return out


def load():
    files = sorted(glob.glob(os.path.join(DATA, "daily", "*.json.gz")))
    st = []
    for f in files:
        s = load_gz(f)
        for L in map(str, LEADS):
            b = s["f"]["blend"][L]
            s["f"].setdefault("clearsky", {})[L] = dict(b, hi=self_correct(b, s["obs"], int(L), "hi"),
                                                        lo=self_correct(b, s["obs"], int(L), "lo"))
        st.append(s)
    return st


def tables(stations, leads):
    """Per measure and source: arrays over (day, region) of sums, on cases every source has."""
    D, R = len(DAYS), len(RNAMES)
    T = {m: {s: {k: np.zeros((D, R)) for k in (("ae", "e", "n") if m != "p12" else ("h", "m", "f", "c"))}
             for s in SOURCES} for m in ("hi", "lo", "g", "p12")}
    for st in stations:
        r = RNAMES.index(st["region"])
        for L in map(str, leads):
            for m in ("hi", "lo", "g", "p12"):
                ob = st["obs"].get(m, {})
                fs = [st["f"][s][L].get(m, {}) for s in SOURCES]
                for k, o in ob.items():
                    if m == "g" and (o is None or o != o):
                        continue
                    vals = [f.get(k) for f in fs]
                    if any(v is None for v in vals):
                        continue
                    di = DI.get(k[:10])
                    if di is None:
                        continue
                    for s, v in zip(SOURCES, vals):
                        t = T[m][s]
                        if m == "p12":
                            fw, ow = v >= 0.01, o >= 0.01
                            t["h" if fw and ow else "m" if ow else "f" if fw else "c"][di, r] += 1
                        else:
                            t["ae"][di, r] += abs(v - o); t["e"][di, r] += v - o; t["n"][di, r] += 1
    return T


def metric(m, t, w=None):
    """Regional values then equal-weight mean across regions. w = day weights (bootstrap)."""
    S = (lambda a: a.sum(0)) if w is None else (lambda a: w @ a)
    if m == "p12":
        H, M, F, C = (S(t[k]) for k in "hmfc")
        Tt = H + M + F + C
        Hr = (H + M) * (H + F) / np.where(Tt > 0, Tt, 1)
        with np.errstate(all="ignore"):
            reg = (H - Hr) / (H + M + F - Hr)
    else:
        with np.errstate(all="ignore"):
            reg = S(t["ae"]) / S(t["n"])
    return float(np.nanmean(reg)), reg


def run():
    stations = load()
    log("stations scored:", len(stations), {r: sum(1 for s in stations if s["region"] == r) for r in RNAMES})
    rng = np.random.default_rng(20270101)
    out = {"protocol": "study/PROTOCOL.md", "stations": len(stations),
           "per_region_stations": {r: sum(1 for s in stations if s["region"] == r) for r in RNAMES},
           "regions": RNAMES, "groups": {}, "per_lead": {}}
    for g, leads in GROUPS.items():
        T = tables(stations, leads)
        res = {}
        idx = rng.integers(0, len(DAYS), size=(REPS, len(DAYS)))
        W = np.stack([np.bincount(i, minlength=len(DAYS)) for i in idx]).astype(float)
        for m in ("hi", "lo", "p12", "g"):
            ref_boot = np.array([metric(m, T[m][REF], w)[0] for w in W])
            ref_val, _ = metric(m, T[m][REF])
            res[m] = {}
            for s in SOURCES:
                val, reg = metric(m, T[m][s])
                boot = np.array([metric(m, T[m][s], w)[0] for w in W]) - ref_boot
                lo, hi = np.nanpercentile(boot, [2.5, 97.5])
                diff = val - ref_val
                better_is_lower = m != "p12"
                flag = None
                if s != REF and (lo > 0 or hi < 0):
                    worse = (lo > 0) if better_is_lower else (hi < 0)
                    flag = "clearly worse than Clearsky" if worse else "clearly better than Clearsky"
                e = {"value": round(val, 3), "diff": round(diff, 3), "ci": [round(float(lo), 3), round(float(hi), 3)],
                     "flag": flag, "regions": {r: (None if v != v else round(float(v), 3)) for r, v in zip(RNAMES, reg)}}
                if m == "p12":
                    H, M, F = (T[m][s][k].sum() for k in "hmf")
                    e["freq_bias"] = round(float((H + F) / max(H + M, 1)), 3)
                    e["cases"] = int(sum(T[m][s][k].sum() for k in "hmfc"))
                    e["wet"] = int(H + M)
                else:
                    e["cases"] = int(T[m][s]["n"].sum())
                    e["bias"] = round(float(T[m][s]["e"].sum() / max(T[m][s]["n"].sum(), 1)), 3)
                res[m][s] = e
            log(g, m, {s: res[m][s]["value"] for s in SOURCES})
        out["groups"][g] = res
    for L in LEADS:
        T = tables(stations, [L])
        for m in ("hi", "lo", "p12", "g"):
            for s in SOURCES:
                out["per_lead"].setdefault(m, {}).setdefault(s, []).append(round(metric(m, T[m][s])[0], 3))
    save_json(os.path.join(DATA, "results.json"), out)
    log("saved results.json")


if __name__ == "__main__":
    run()
