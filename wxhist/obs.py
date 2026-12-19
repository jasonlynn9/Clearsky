"""What actually happened: airport stations, radar-gauge rainfall at points, and volunteer daily reports."""
import csv, io
from datetime import datetime, timedelta, timezone
from . import config
from .common import get, log, num, HourSeries, iso, path, load, save, months_between, UTC

IEM = "https://mesonet.agron.iastate.edu"
KT_TO_MPH = 1.15078


def parse_asos_csv(text):
    """IEM asos.py CSV (format=onlycomma, tz=Etc/UTC) -> {iso_hour: record}. Routine reports at :5x
    describe the hour ending at the next top of the hour, so they are keyed to that hour."""
    rows = {}
    rdr = csv.DictReader(io.StringIO(text))
    for r in rdr:
        if not r.get("valid"):
            continue
        t = datetime.strptime(r["valid"], "%Y-%m-%d %H:%M").replace(tzinfo=UTC)
        hour = t.replace(minute=0) + (timedelta(hours=1) if t.minute >= 30 else timedelta(0))
        sk, gu = num(r.get("sknt")), num(r.get("gust"))
        wx = r.get("wxcodes")
        rows[iso(hour)] = {
            "tmp": num(r.get("tmpf")), "dwp": num(r.get("dwpf")),
            "wind": round(sk * KT_TO_MPH, 1) if sk is not None else None,
            "gust": round(gu * KT_TO_MPH, 1) if gu is not None else None,
            "pcp": num(r.get("p01i")), "pres": num(r.get("mslp")), "vis": num(r.get("vsby")),
            "sky": None if r.get("skyc1") in (None, "M", "") else r.get("skyc1"),
            "wx": None if wx in (None, "M", "") else wx,
        }
    return rows


def fetch_asos(station, start, end):
    text = get(f"{IEM}/cgi-bin/request/asos.py", {
        "station": station, "data": ["tmpf", "dwpf", "sknt", "gust", "p01i", "mslp", "vsby", "skyc1", "wxcodes"],
        "sts": start.strftime("%Y-%m-%dT00:00Z"), "ets": (end + timedelta(days=1)).strftime("%Y-%m-%dT00:00Z"),
        "tz": "Etc/UTC", "format": "onlycomma", "latlon": "no", "missing": "M", "trace": "T",
        "direct": "no", "report_type": "3"}, as_json=False)
    return parse_asos_csv(text)


def parse_stage4(js):
    out = {}
    for d in js.get("data", []):
        t = d["end_valid"].replace(":00:00Z", ":00Z")
        out[t] = {"p": d.get("precip_in")}
    return out


def fetch_stage4(lat, lon, day):
    return parse_stage4(get(f"{IEM}/json/stage4.py", {"lat": lat, "lon": lon, "valid": day.strftime("%Y-%m-%d"), "tz": "UTC"}))


def parse_acis(js):
    """MultiStnData/StnData -> {date: {sid: {...}}}."""
    out = {}
    stns = js.get("data", [])
    if isinstance(stns, list) and stns and isinstance(stns[0], list):  # StnData shape
        stns = [{"meta": js.get("meta", {}), "data": stns}]
    for s in stns:
        meta = s.get("meta", {})
        sid = (meta.get("sids") or ["?"])[0].split(" ")[0]
        for row in s.get("data", []):
            date, vals = (row[0], list(row[1:])) if len(row) == 4 else (None, row)
            if date is None:
                continue
            p, sn, sd, *_ = vals + [None] * 3
            if all(num(v) is None for v in (p, sn, sd)):
                continue
            out.setdefault(date, {})[sid] = {"name": meta.get("name"), "ll": meta.get("ll"),
                                             "pcpn": num(p), "snow": num(sn), "snwd": num(sd)}
    return out


def fetch_acis(start, end, bbox=None, official=True):
    import json
    elems = [{"name": "pcpn"}, {"name": "snow"}, {"name": "snwd"}]
    p = {"bbox": bbox or config.ACIS_BBOX, "sdate": start.isoformat(), "edate": end.isoformat(), "elems": elems,
         "meta": ["name", "sids", "ll"]}
    js = get("https://data.rcc-acis.org/MultiStnData", {"params": json.dumps(p)})
    # MultiStnData rows have no date; rebuild them.
    days = [(start + timedelta(days=k)).isoformat() for k in range((end - start).days + 1)]
    for s in js.get("data", []):
        s["data"] = [[d] + list(v) for d, v in zip(days, s.get("data", []))]
    out = parse_acis(js)
    if not official:
        return out
    try:  # official Detroit Metro daily snowfall
        q = {"sid": "DTW 3", "sdate": start.isoformat(), "edate": end.isoformat(), "elems": elems, "meta": ["name", "sids", "ll"]}
        for d, recs in parse_acis(get("https://data.rcc-acis.org/StnData", {"params": json.dumps(q)})).items():
            for v in recs.values():
                out.setdefault(d, {})["DTW"] = v
    except Exception as e:
        log("ACIS DTW skipped:", e)
    return out


def collect(start, end, stage4_points=True):
    """Collect observations for whole days start..end (dates)."""
    for a, b in months_between(start, end):
        for st in config.STATIONS:
            n = HourSeries("obs", "asos", st["id"]).merge(fetch_asos(st["id"], a, b))
            log(f"asos {st['id']} {a}..{b}: {n} hours")
        daily = {} if getattr(config, "ONLY_STATIONS", False) else fetch_acis(a, b)
        for d, recs in daily.items():
            p = path("obs", "daily", f"{d[:7]}.json")
            cur = load(p, {})
            cur.setdefault(d, {}).update(recs)
            save(p, dict(sorted(cur.items())))
        log(f"acis {a}..{b}: {len(daily)} days")
        # volunteer reports around each station, for that station's snowfall truth
        for st in config.STATIONS:
            try:
                dst = fetch_acis(a, b, config.acis_bbox(st), official=False)
            except Exception as e:
                log("acis skipped", st["id"], e)
                continue
            for d, recs in dst.items():
                p = path("obs", "daily_st", st["id"], f"{d[:7]}.json")
                cur = load(p, {})
                cur.setdefault(d, {}).update(recs)
                save(p, dict(sorted(cur.items())))
    if stage4_points:
        pts = config.STATIONS if getattr(config, "ONLY_STATIONS", False) else [config.HOME] + config.STATIONS
        day = start
        while day <= end:
            for pt in pts:
                try:
                    HourSeries("obs", "stage4", pt["id"]).merge(fetch_stage4(pt["lat"], pt["lon"], day))
                except Exception as e:
                    log("stage4 skipped", pt["id"], day, e)
            day += timedelta(days=1)
        log(f"stage4 {start}..{end} done")
