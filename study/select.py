"""Pick study stations by the rules in PROTOCOL.md and save data/study/stations.json.
Run once; if the file exists it is never overwritten (the list is fixed before scoring)."""
import math, os, sys
from common import DATA, REGIONS, get, log, save_json, load_json

PER_REGION, MIN_KM = 10, 160
FORCE = {"Upper Midwest": ["MTC"]}


def km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a["lat"], a["lon"], b["lat"], b["lon"]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))


def candidates(state):
    js = get(f"https://mesonet.agron.iastate.edu/geojson/network/{state}_ASOS.geojson")
    out = []
    for f in js.get("features", []):
        p = f["properties"]
        begin = p.get("archive_begin") or "9999"
        end = p.get("archive_end")
        if end and end[:4] < "2027":
            continue
        lon, lat = f["geometry"]["coordinates"][:2]
        out.append({"id": p["sid"], "name": p.get("sname", ""), "state": state, "lat": round(lat, 4), "lon": round(lon, 4),
                    "tz": p.get("tzname") or "", "begin": str(begin)[:10]})
    return out


def main():
    dest = os.path.join(DATA, "stations.json")
    if load_json(dest) and "--force" not in sys.argv:
        log("stations.json already exists; keeping it")
        return
    chosen = []
    for region, states in REGIONS.items():
        pool = [c for s in states.split() for c in candidates(s)]
        pool = [c for c in pool if c["tz"] and c["begin"] <= "2005-01-01"]
        pool.sort(key=lambda c: (c["begin"], c["id"]))
        pick = [c for c in pool if c["id"] in FORCE.get(region, [])]
        for c in pool:
            if len(pick) >= PER_REGION:
                break
            if c in pick or any(km(c, p) < MIN_KM for p in pick):
                continue
            pick.append(c)
        for p in pick:
            p["region"] = region
        log(region, len(pool), "candidates ->", " ".join(p["id"] for p in pick))
        chosen += pick
    save_json(dest, {"rules": f"{PER_REGION} per region, >= {MIN_KM} km apart, longest record first, record since 2005 or earlier",
                     "stations": chosen})
    log("saved", len(chosen), "stations")


if __name__ == "__main__":
    main()
