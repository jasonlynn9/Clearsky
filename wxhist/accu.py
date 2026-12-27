"""AccuWeather collection during the developer trial (Dec 18, 2026 to Jan 2, 2027).

Everything AccuWeather returns is sealed (see common.seal) before it is committed, because their data may not
be republished in this public repo. Only aggregate accuracy scores are published.

The workflow runs as a self-starting chain about every 52 minutes (GitHub dropped most scheduled runs),
with the cron as a watchdog; each fetch only happens when it is due, so extra runs cost nothing. For each of the 7 stations
(about 210 calls a day):
  hourly 120 h forecast            when 50+ minutes since the last one  -> scoring, and how forecasts change as an hour approaches
  daily 15 day forecast            when 5.5+ hours since the last one   -> day/night phrases, snow and ice amounts, type odds
  observed last 24 h               when 20+ hours since the last one    -> their own observations, to compare with ASOS
  MinuteCast (home only)           when rain or snow is due  -> compare with our 2-hour timeline
A daily cap keeps total use far under the plan limit (500 core calls, 50 MinuteCast calls a day).
"""
from datetime import datetime, timedelta
from . import config
from .common import get, log, iso, parse_iso, path, load, save, load_sealed, save_sealed, UTC
from .snapshots import parse_accuweather

BASE = "https://dataservice.accuweather.com"
CAP_CORE, CAP_MINUTE = 400, 20   # plan limits: 500 core and 50 MinuteCast calls a day
HOME = {"id": "HOME", "lat": config.HOME["lat"], "lon": config.HOME["lon"]}


class Budget:
    def __init__(self):
        self.p = path("private", "accuweather", "usage.json")
        self.u = load(self.p, {})
        self.day = datetime.now(UTC).strftime("%Y-%m-%d")
        self.u.setdefault(self.day, {"core": 0, "minute": 0})

    def ok(self, kind="core"):
        return self.u[self.day][kind] < (CAP_CORE if kind == "core" else CAP_MINUTE)

    def spend(self, kind="core"):
        self.u[self.day][kind] += 1

    def due(self, what, minutes):
        last = self.u.get("last", {}).get(what)
        return last is None or (datetime.now(UTC) - parse_iso(last)).total_seconds() >= minutes * 60

    def done(self, what):
        self.u.setdefault("last", {})[what] = iso(datetime.now(UTC))

    def save(self):
        save(self.p, self.u)


def run():
    key = config.ACCUWEATHER_KEY
    if not key:
        log("accuweather: no key set (repo secret ACCUWEATHER_KEY); skipping")
        return
    hdr = {"Authorization": f"Bearer {key}"}
    B = Budget()
    now = datetime.now(UTC)
    stamp = now.strftime("%H%M")
    raw_p = path("private", "accuweather", "raw", f"{now:%Y-%m-%d}.sealed.json")
    raw = load_sealed(raw_p, {}, key)
    locs_p = path("private", "accuweather", "locations.json")
    locs = load(locs_p, {})

    def call(url, params=None, kind="core"):
        if not B.ok(kind):
            raise RuntimeError(f"daily {kind} cap reached")
        B.spend(kind)
        return get(BASE + url, params, tries=2, headers=hdr)

    def keep(name, js):
        raw[f"{stamp} {name}"] = js

    do_hourly, do_daily, do_obs = B.due("hourly", 50), B.due("daily", 330), B.due("observed", 1200)
    if not (do_hourly or do_daily or do_obs):
        log("accuweather: nothing due yet", B.u.get("last"))
        return
    failed, saved = [], 0
    for st in list(config.STATIONS) + [HOME]:
        try:
            if st["id"] not in locs:
                js = call("/locations/v1/cities/geoposition/search", {"q": f"{st['lat']:.4f},{st['lon']:.4f}"})
                locs[st["id"]] = {"key": js["Key"], "name": js.get("LocalizedName"), "lat": st["lat"], "lon": st["lon"]}
                save(locs_p, locs)
            lk = locs[st["id"]]["key"]
            if st["id"] != "HOME" and not do_hourly:
                if do_daily:
                    keep(f"daily {st['id']}", call(f"/forecasts/v1/daily/15day/{lk}", {"details": "true", "metric": "false"}))
                if do_obs:
                    keep(f"observed {st['id']}", call(f"/currentconditions/v1/{lk}/historical/24", {"details": "true"}))
                saved += 1
            elif st["id"] != "HOME":
                rows = call(f"/forecasts/v1/hourly/120hour/{lk}", {"details": "true", "metric": "false"})
                keep(f"hourly {st['id']}", rows)
                snap = parse_accuweather(rows, now)
                p = path("snap", "accuweather", st["id"], f"{snap['issued'][:7]}.sealed.json")
                cur = {r["issued"]: r for r in load_sealed(p, [], key)}
                cur[snap["issued"]] = snap
                save_sealed(p, [cur[k] for k in sorted(cur)], key)
                if do_daily:
                    keep(f"daily {st['id']}", call(f"/forecasts/v1/daily/15day/{lk}", {"details": "true", "metric": "false"}))
                if do_obs:
                    keep(f"observed {st['id']}", call(f"/currentconditions/v1/{lk}/historical/24", {"details": "true"}))
                if len(rows) < 100:
                    raise RuntimeError(f"only {len(rows)} hours returned")
                saved += 1
                log("accuweather", st["id"], f"{len(rows)} hours saved")
            else:
                # MinuteCast at home, only when the last saved hourly forecast shows rain or snow soon
                last = raw.get(f"{stamp} hourly MTC") or []
                soon = [r for r in last[:3] if (r.get("PrecipitationProbability") or 0) >= 40 or r.get("HasPrecipitation")]
                if soon and B.ok("minute"):
                    keep("minutecast HOME", call("/forecasts/v1/minute", {"q": f"{st['lat']:.4f},{st['lon']:.4f}", "details": "true"}, kind="minute"))
                    log("accuweather minutecast saved")
        except Exception as e:
            failed.append(st["id"])
            log("accuweather failed", st["id"], str(e).split("?")[0][:200])
    stations = len(config.STATIONS)
    if saved == stations:
        for what, on in (("hourly", do_hourly), ("daily", do_daily), ("observed", do_obs)):
            if on:
                B.done(what)
    save_sealed(raw_p, raw, key)
    B.save()
    log("accuweather calls today", B.u[B.day], "saved", saved, "of", stations, "failed", failed)
    if failed:
        # Fail the job so the check-ins see it; what was collected is still committed.
        raise SystemExit(f"accuweather: {len(failed)} station(s) failed: {', '.join(failed)}")
