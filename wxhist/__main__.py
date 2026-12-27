"""python -m wxhist backfill --days 365 | daily | score | snapshot"""
import argparse
from datetime import datetime, timedelta
from .common import UTC, log
from . import obs, forecasts, snapshots, score


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["backfill", "daily", "score", "snapshot", "climate", "preview", "accu", "awcheck"])
    ap.add_argument("--days", type=int, default=365)
    ap.add_argument("--start", default="", help="YYYY-MM-DD, overrides --days")
    ap.add_argument("--end", default="", help="YYYY-MM-DD, default yesterday")
    ap.add_argument("--skip", default="", help="comma list: obs,stage4,models,nws")
    ap.add_argument("--stations", default="", help="comma list of station ids to limit a backfill to, e.g. DET,FNT")
    a = ap.parse_args()
    if a.stations:
        from . import config
        keep = set(a.stations.upper().split(","))
        config.STATIONS[:] = [st for st in config.STATIONS if st["id"] in keep]
        config.ONLY_STATIONS = True
        log("limited to stations", [st["id"] for st in config.STATIONS])
    skip = set(filter(None, a.skip.split(",")))
    today = datetime.now(UTC).date()
    if a.cmd == "preview":
        from . import preview, climate
        preview.run()
        climate.monthly_export()
        try:  # climate summary alongside the capture, so the demo's Climate and Why-today pages match
            from .common import save, path
            save(path("preview", "climate_summary.json"), climate.run())
        except Exception as e:
            print("climate summary for preview failed:", e)
        return
    if a.cmd == "climate":
        from . import climate
        climate.run()
        return
    if a.cmd == "awcheck":
        # Which night does AccuWeather's daily minimum describe? Compare both readings with
        # AccuWeather's own hourly forecasts at the same lead. Prints averages only.
        from . import score, config as cfg
        from .common import tz_of
        res = {0: [0.0, 0], 1: [0.0, 0]}
        cov = {}
        for st in cfg.STATIONS:
            S = score.Source("accuweather", st["id"], {})
            for shift in (0, 1):
                score.AW_LOW_SHIFT = shift
                hi, lo = score.aw_daily(st["id"])
                for L in range(0, 5):
                    for d, v in lo.get(L, {}).items():
                        tz = tz_of(st["id"])
                        h = S.agg(L, score.local_day_hours(d - score.timedelta(days=1), 19, 32, tz), "tmp", min)
                        if h is not None:
                            res[shift][0] += abs(v - h); res[shift][1] += 1
                if shift == 1:
                    cov[st["id"]] = {L: (len(hi.get(L, {})), len(lo.get(L, {}))) for L in range(0, 15)}
        for shift, (e, n) in res.items():
            print(f"low alignment shift={shift}: mean gap to hourly-derived low {e / n:.2f} F over {n} days" if n else f"shift={shift}: no data")
        print("days with daily highs/lows per lead:", cov.get("MTC"))
        return
    if a.cmd == "accu":
        from . import accu
        accu.run()
        return
    if a.cmd == "snapshot":
        snapshots.collect()
        return
    if a.cmd in ("backfill", "daily"):
        start = today - timedelta(days=a.days if a.cmd == "backfill" else 4)
        end = today - timedelta(days=1)
        if a.cmd == "backfill" and a.start:
            start = datetime.strptime(a.start, "%Y-%m-%d").date()
        if a.cmd == "backfill" and a.end:
            end = datetime.strptime(a.end, "%Y-%m-%d").date()
        if a.cmd == "daily":
            snapshots.collect()
        if a.cmd == "backfill":
            m_start, m_end, n_start = start, min(end + timedelta(days=1), today), start - timedelta(days=8)
        else:
            first = today.replace(day=1)
            m_start = first if today.day > 8 else (first - timedelta(days=1)).replace(day=1)
            m_end, n_start = today, start
        steps = [("obs", lambda: obs.collect(start, end, stage4_points="stage4" not in skip)),
                 ("models", lambda: forecasts.collect_models(m_start, m_end, skip_complete=a.cmd == "backfill")),
                 ("nws", lambda: forecasts.collect_nws(n_start, min(end + timedelta(days=1), today)))]
        for name, fn in steps:
            if name in skip:
                continue
            try:
                fn()
            except Exception as e:  # keep going so one outage doesn't block the rest
                log(f"step {name} failed: {e}")
    score.run()


if __name__ == "__main__":
    main()
