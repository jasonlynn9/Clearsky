"""python -m wxhist backfill --days 365 | daily | score | snapshot"""
import argparse
from datetime import datetime, timedelta
from .common import UTC, log
from . import obs, forecasts, snapshots, score


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["backfill", "daily", "score", "snapshot"])
    ap.add_argument("--days", type=int, default=365)
    ap.add_argument("--skip", default="", help="comma list: obs,stage4,models,nws")
    a = ap.parse_args()
    skip = set(filter(None, a.skip.split(",")))
    today = datetime.now(UTC).date()
    if a.cmd == "snapshot":
        snapshots.collect()
        return
    if a.cmd in ("backfill", "daily"):
        start = today - timedelta(days=a.days if a.cmd == "backfill" else 4)
        end = today - timedelta(days=1)
        if a.cmd == "daily":
            snapshots.collect()
        steps = [("obs", lambda: obs.collect(start, end, stage4_points="stage4" not in skip)),
                 ("models", lambda: forecasts.collect_models(start if a.cmd == "backfill" else today.replace(day=1) if today.day > 8 else (today.replace(day=1) - timedelta(days=1)).replace(day=1), today)),
                 ("nws", lambda: forecasts.collect_nws(start - timedelta(days=8) if a.cmd == "backfill" else start, today))]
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
