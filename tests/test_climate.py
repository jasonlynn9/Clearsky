import os, sys, json, random, tempfile
from datetime import date, timedelta
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["WX_DATA_DIR"] = tempfile.mkdtemp()
from wxhist import climate

def fake_get(url, params=None, **kw):
    r = random.Random(1)
    if "oni.ascii" in url:
        return "SEAS  YR   TOTAL   ANOM\n" + "\n".join(f"OND  {y}  26.00  {(-0.7 if y==2025 else 0.1):.2f}" for y in range(2015, 2026))
    if "county" in url:
        p = url.split("/")[-5]
        return {"data": {f"{y}{m:02d}": {"value": (2.5 + r.random()) if p == "pcp" else 25 + 45 * (1 - abs(m - 7) / 6) + (y - 1895) * .02 + r.gauss(0, 2)} for y in range(1895, 2026) for m in range(1, 13)}}
    if "global" in url:
        return {"data": {str(y): {"departure": (y - 1900) * .01} for y in range(1850, 2026)}}
    rows, d = [], date(1950, 1, 1)
    while d < date(1960, 1, 1):
        t = 50 + 30 * (1 - abs(d.timetuple().tm_yday - 196) / 182) * 1.0 - 15 + r.gauss(0, 6)
        rows.append([d.isoformat(), str(round(t + 9)), str(round(t - 9)), "T" if r.random() < .1 else f"{max(0, r.gauss(0, .3)):.2f}", "0.0", "M" if d.month in (6, 7) else "0"])
        d += timedelta(days=1)
    return {"data": rows}

climate.get = fake_get
out = climate.run()
assert not out["errors"], out["errors"]
c = out["county"]
assert c["years"][0] == 1895 and c["trend"]["tavg"]["all"]["per_decade"] > 0
assert out["global"]["trend"]["all"]["per_decade"] > 0
s = out["stations"]["MTC"]
assert s["years"] == list(range(1950, 1960)), s["years"]
assert s["m"]["frost_free"]["v"][0] and 100 < s["m"]["frost_free"]["v"][0] < 250, s["m"]["frost_free"]["v"]
assert out["enso"]["state"] == "La Nina", out["enso"]
assert len(out["county"]["coupling"]) == 12 and len(s["daily"]["rhi"]) == 365
print("ok climate", c["trend"]["tavg"]["all"], s["m"]["hot90"]["v"][:3], s["m"]["snow"]["years"][:3])
