"""Sources with no public history: save what they say now, so it can be scored later."""
import re
from datetime import datetime, timedelta
from . import config
from .common import get, log, iso, parse_iso, path, load, save, UTC

DUR = re.compile(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?)?")


def _hours(valid):
    start, dur = valid.split("/")
    m = DUR.fullmatch(dur)
    n = int(m.group(1) or 0) * 24 + int(m.group(2) or 0) if m else 1
    t0 = parse_iso(start).replace(minute=0, second=0)
    return [t0 + timedelta(hours=k) for k in range(max(n, 1))]


def parse_nws_grid(js, horizon_h=192):
    p = js["properties"]
    issued = parse_iso(p.get("updateTime") or p.get("validTimes").split("/")[0])
    c2f = lambda c: round(c * 9 / 5 + 32, 1)
    fields = {"temperature": ("tmp", c2f, False), "dewpoint": ("dwp", c2f, False),
              "probabilityOfPrecipitation": ("pop", lambda v: v, False),
              "quantitativePrecipitation": ("pcp", lambda mm: mm / 25.4, True),
              "snowfallAmount": ("snow", lambda mm: mm / 25.4, True),
              "windSpeed": ("wind", lambda k: round(k * 0.621371, 1), False),
              "windGust": ("gust", lambda k: round(k * 0.621371, 1), False),
              "skyCover": ("cc", lambda v: v, False)}
    h, limit = {}, issued + timedelta(hours=horizon_h)
    for src, (key, conv, accum) in fields.items():
        for v in p.get(src, {}).get("values", []):
            if v.get("value") is None:
                continue
            hrs = _hours(v["validTime"])
            val = conv(v["value"])
            if accum:
                val = round(val / len(hrs), 4)
            for t in hrs:
                if issued - timedelta(hours=1) <= t <= limit:
                    h.setdefault(iso(t), {})[key] = val
    return {"issued": iso(issued), "h": dict(sorted(h.items()))}


def parse_metno(js, horizon_h=192):
    issued = parse_iso(js["properties"]["meta"]["updated_at"])
    h = {}
    for row in js["properties"]["timeseries"]:
        t = parse_iso(row["time"])
        if t > issued + timedelta(hours=horizon_h):
            break
        d = row["data"]
        inst = d.get("instant", {}).get("details", {})
        rec = {}
        if "air_temperature" in inst:
            rec["tmp"] = round(inst["air_temperature"] * 9 / 5 + 32, 1)
        if "dew_point_temperature" in inst:
            rec["dwp"] = round(inst["dew_point_temperature"] * 9 / 5 + 32, 1)
        if "wind_speed" in inst:
            rec["wind"] = round(inst["wind_speed"] * 2.23694, 1)
        if "wind_speed_of_gust" in inst:
            rec["gust"] = round(inst["wind_speed_of_gust"] * 2.23694, 1)
        if "cloud_area_fraction" in inst:
            rec["cc"] = inst["cloud_area_fraction"]
        for span, n in (("next_1_hours", 1), ("next_6_hours", 6)):
            if span in d:
                amt = d[span].get("details", {}).get("precipitation_amount")
                sym = d[span].get("summary", {}).get("symbol_code", "")
                if amt is not None:
                    for k in range(n):
                        tt = iso(t + timedelta(hours=k + 1))  # amount for the hour ending tt
                        if k == 0 or tt not in h or "pcp" not in h[tt]:
                            h.setdefault(tt, {})["pcp"] = round(amt / 25.4 / n, 4)
                            if sym:
                                h[tt]["sym"] = sym
                break
        h.setdefault(iso(t), {}).update(rec)
    return {"issued": iso(issued), "h": dict(sorted(h.items()))}


def _store(src, st, rec):
    p = path("snap", src, st["id"], f"{rec['issued'][:7]}.json")
    cur = {r["issued"]: r for r in load(p, [])}
    new = rec["issued"] not in cur
    cur[rec["issued"]] = rec
    save(p, [cur[k] for k in sorted(cur)])
    return new


def collect():
    for st in config.STATIONS:
        try:
            pts = get(f"https://api.weather.gov/points/{st['lat']:.4f},{st['lon']:.4f}")
            grid = get(pts["properties"]["forecastGridData"])
            log("nws_grid", st["id"], "new" if _store("nws_grid", st, parse_nws_grid(grid)) else "unchanged")
        except Exception as e:
            log("nws_grid failed", st["id"], e)
        try:
            js = get("https://api.met.no/weatherapi/locationforecast/2.0/compact",
                     {"lat": round(st["lat"], 4), "lon": round(st["lon"], 4)})
            log("metno", st["id"], "new" if _store("metno", st, parse_metno(js)) else "unchanged")
        except Exception as e:
            log("metno failed", st["id"], e)
