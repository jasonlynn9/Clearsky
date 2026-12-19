"""AccuWeather collection during the developer trial (Dec 18, 2026 to Jan 2, 2027).

Everything AccuWeather returns is sealed (see common.seal) before it is committed, because their data may not
be republished in this public repo. Only aggregate accuracy scores are published.

Per run (every 2 hours), for each of the 7 stations (about 130 calls a day):
  hourly 120 h forecast            every run                -> scoring, and how forecasts change as an hour approaches
  daily 15 day forecast            runs at 00/06/12/18 UTC  -> day/night phrases, snow and ice amounts, type odds
  observed last 24 h               once a day (12 UTC)       -> their own observations, to compare with ASOS
  MinuteCast (home only)           when rain or snow is due  -> compare with our 2-hour timeline
A daily cap keeps total use far under the plan limit (500 core calls, 50 MinuteCast calls a day).
"""
from datetime import datetime, timedelta
from . import config
from .common import get, log, iso, parse_iso, path, load, save, load_sealed, save_sealed, UTC
from .snapshots import parse_accuweather

BASE = "https://dataservice.accuweather.com"
CAP_CORE, CAP_MINUTE = 250, 20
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

    for st in list(config.STATIONS) + [HOME]:
        try:
            if st["id"] not in locs:
                js = call("/locations/v1/cities/geoposition/search", {"q": f"{st['lat']:.4f},{st['lon']:.4f}"})
                locs[st["id"]] = {"key": js["Key"], "name": js.get("LocalizedName"), "lat": st["lat"], "lon": st["lon"]}
                save(locs_p, locs)
            lk = locs[st["id"]]["key"]
            if st["id"] != "HOME":
                rows = call(f"/forecasts/v1/hourly/120hour/{lk}", {"details": "true", "metric": "false"})
                keep(f"hourly {st['id']}", rows)
                snap = parse_accuweather(rows, now)
                p = path("snap", "accuweather", st["id"], f"{snap['issued'][:7]}.sealed.json")
                cur = {r["issued"]: r for r in load_sealed(p, [], key)}
                cur[snap["issued"]] = snap
                save_sealed(p, [cur[k] for k in sorted(cur)], key)
                if now.hour % 6 == 0 or now.hour % 6 == 1:
                    keep(f"daily {st['id']}", call(f"/forecasts/v1/daily/15day/{lk}", {"details": "true", "metric": "false"}))
                if now.hour in (12, 13):
                    keep(f"observed {st['id']}", call(f"/currentconditions/v1/{lk}/historical/24", {"details": "true"}))
                log("accuweather", st["id"], f"{len(rows)} hours saved")
            else:
                # MinuteCast at home, only when the last saved hourly forecast shows rain or snow soon
                last = raw.get(f"{stamp} hourly MTC") or []
                soon = [r for r in last[:3] if (r.get("PrecipitationProbability") or 0) >= 40 or r.get("HasPrecipitation")]
                if soon and B.ok("minute"):
                    keep("minutecast HOME", call("/forecasts/v1/minute", {"q": f"{st['lat']:.4f},{st['lon']:.4f}", "details": "true"}, kind="minute"))
                    log("accuweather minutecast saved")
        except Exception as e:
            log("accuweather failed", st["id"], str(e).split("?")[0][:200])
    save_sealed(raw_p, raw, key)
    B.save()
    log("accuweather calls today", B.u[B.day])
