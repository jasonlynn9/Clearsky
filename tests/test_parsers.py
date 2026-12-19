import json, sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from wxhist import forecasts, obs
F = os.path.join(os.path.dirname(__file__), "fixtures")

def test_pfm():
    r = forecasts.parse_pfm(open(f"{F}/pfm_dtx.txt").read(), "Mt. Clemens-Macomb")
    assert r["issued"] == "2026-12-15T19:39Z", r["issued"]
    h, p = r["h"], r["p12"]
    assert h["2026-12-15T21:00Z"]["tmp"] == 34
    assert h["2026-12-18T12:00Z"]["tmp"] == 27, "last 3-hourly column"
    assert p["2026-12-16T12:00Z"]["mn"] == 22 and p["2026-12-17T00:00Z"]["mx"] == 35
    assert p["2026-12-18T00:00Z"]["qpf"] == 0.02 and p["2026-12-18T00:00Z"]["pop"] == 20
    assert p["2026-12-16T12:00Z"]["snow"] == [0, 0]
    assert h["2026-12-17T18:00Z"]["gust"] == 19
    assert h["2026-12-18T00:00Z"].get("sn") == "S"
    # 6-hourly table continues after the 3-hourly one
    assert h["2026-12-18T18:00Z"]["tmp"] == 35, h.get("2026-12-18T18:00Z")
    assert p["2026-12-19T00:00Z"]["mx"] == 35 and p["2026-12-19T12:00Z"]["mn"] == 24
    assert p["2026-12-23T00:00Z"]["mx"] == 48 and p["2026-12-23T00:00Z"]["pop"] == 20
    assert forecasts.parse_pfm(open(f"{F}/pfm_dtx.txt").read(), "Nowhere") is None

def test_asos():
    r = obs.parse_asos_csv(open(f"{F}/asos.csv").read())
    assert r["2026-12-14T01:00Z"]["tmp"] == 38.3
    assert r["2026-12-14T05:00Z"]["pcp"] == 0.0001 and r["2026-12-14T05:00Z"]["wx"] == "-SN"
    assert r["2026-12-14T08:00Z"]["gust"] == round(22 * 1.15078, 1)

def test_prev_runs():
    r = forecasts.parse_previous_runs(json.load(open(f"{F}/prev_runs.json")), "gfs_seamless")
    assert r["start"] == "2026-12-14T00:00Z" and r["L"]["0"]["tmp"][0] == 38.2
    assert r["L"]["1"]["tmp"][2] == 35.2 and r["L"]["2"]["pcp"] == [0.0, 0.0, 0.004]

def test_stage4_acis():
    assert obs.parse_stage4(json.load(open(f"{F}/stage4.json")))["2026-12-14T14:00Z"]["p"] == 0.02
    a = obs.parse_acis(json.load(open(f"{F}/acis.json")))
    assert a["2026-12-15"]["US1MIMB0007"]["snow"] == 1.0 and a["2026-12-14"]["US1MIMB0016"]["pcpn"] == 0.0001

if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f(); print("ok", n)

def test_snapshots():
    from wxhist import snapshots
    g = snapshots.parse_nws_grid(json.load(open(f"{F}/nws_grid.json")))
    assert g["issued"] == "2026-12-17T03:12Z" and g["h"]["2026-12-17T04:00Z"]["tmp"] == 23.0
    assert abs(g["h"]["2026-12-17T08:00Z"]["pcp"] - 0.02) < 1e-6 and g["h"]["2026-12-18T03:00Z"]["pop"] == 40
    m = snapshots.parse_metno(json.load(open(f"{F}/metno.json")))
    assert m["h"]["2026-12-17T04:00Z"]["tmp"] == 24.8 and m["h"]["2026-12-17T05:00Z"]["sym"] == "snow"

if __name__ == "__main__":
    test_snapshots(); print("ok test_snapshots")

def test_pfm_old_all_caps():
    """Archive products before about 2017 are all capitals; the parser must read both."""
    t = open(f"{F}/pfm_dtx.txt").read()
    a = forecasts.parse_pfm(t, "Mt. Clemens-Macomb")
    b = forecasts.parse_pfm(t.upper(), "Mt. Clemens-Macomb")
    assert a == b, (len(a["h"]), len(b["h"]))

if __name__ == "__main__":
    test_pfm_old_all_caps(); print("ok test_pfm_old_all_caps")


def test_accuweather():
    from datetime import datetime
    from wxhist.snapshots import parse_accuweather
    from wxhist.common import UTC
    rows = [{"DateTime": "2026-12-19T19:00:00-05:00", "Temperature": {"Value": 31, "Unit": "F"}, "DewPoint": {"Value": 24},
             "PrecipitationProbability": 55, "Wind": {"Speed": {"Value": 9}}, "WindGust": {"Speed": {"Value": 18}}, "CloudCover": 96,
             "TotalLiquid": {"Value": 0.03}, "Snow": {"Value": 0.3}, "Ice": {"Value": 0}}]
    r = parse_accuweather(rows, datetime(2026, 12, 19, 4, 52, tzinfo=UTC))
    assert r["issued"] == "2026-12-19T04:00Z", r["issued"]
    assert r["h"]["2026-12-20T00:00Z"]["tmp"] == 31 and r["h"]["2026-12-20T00:00Z"]["pop"] == 55
    assert r["h"]["2026-12-20T01:00Z"]["pcp"] == 0.03 and r["h"]["2026-12-20T01:00Z"]["snow"] == 0.3
    print("ok test_accuweather")


test_accuweather()
