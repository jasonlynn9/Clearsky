"""Print the next 12 hours of precipitation/snow for Macomb from each model Clearsky blends, the NWS,
and the latest observations at Selfridge (KMTC). Public data only."""
import json, sys, urllib.request, urllib.parse
LAT, LON = 42.6442, -82.8985
UA = {"User-Agent": "Clearsky personal weather app (github.com/jasonlynn9/Clearsky)"}
def get(url):
    return json.load(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40))
M = ["ecmwf_ifs025", "gfs_seamless", "ncep_nbm_conus", "gem_seamless", "icon_seamless", "ncep_hrrr_conus", "best_match"]
q = dict(latitude=LAT, longitude=LON, hourly="temperature_2m,precipitation,snowfall,precipitation_probability,weather_code",
         models=",".join(M), temperature_unit="fahrenheit", precipitation_unit="inch", timezone="America/Detroit",
         forecast_days=2, past_hours=3)
js = get("https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(q))
h = js["hourly"]; t = h["time"]
import datetime as dt
now = dt.datetime.now(dt.timezone(dt.timedelta(hours=-5))).replace(tzinfo=None)
idx = [i for i, x in enumerate(t) if now - dt.timedelta(hours=3) <= dt.datetime.fromisoformat(x) <= now + dt.timedelta(hours=14)]
print("hour  " + " ".join(f"{m[:10]:>11}" for m in M) + "   (precip in / snow in / code)")
for i in idx:
    row = []
    for m in M:
        p = h.get(f"precipitation_{m}", [None]*len(t))[i]; s = h.get(f"snowfall_{m}", [None]*len(t))[i]; c = h.get(f"weather_code_{m}", [None]*len(t))[i]
        row.append("       -   " if p is None else f"{p:.3f}/{(s or 0):.2f}/{c if c is not None else '-':>2}")
    print(t[i][11:16], " ".join(f"{r:>11}" for r in row))
print("\n12h totals (precip in, snow in):")
for m in M:
    P = [h.get(f"precipitation_{m}", [None]*len(t))[i] for i in idx if dt.datetime.fromisoformat(t[i]) >= now]
    S = [h.get(f"snowfall_{m}", [None]*len(t))[i] for i in idx if dt.datetime.fromisoformat(t[i]) >= now]
    print(f"  {m:18} {sum(x or 0 for x in P):.3f}  {sum(x or 0 for x in S):.2f}  wet hours>=0.002: {sum(1 for x in P if (x or 0) >= 0.002)}")
try:
    pt = get(f"https://api.weather.gov/points/{LAT},{LON}")
    fh = get(pt["properties"]["forecastHourly"])
    print("\nNWS hourly:")
    for p in fh["properties"]["periods"][:12]:
        print(" ", p["startTime"][11:16], p["temperature"], "pop", (p.get("probabilityOfPrecipitation") or {}).get("value"), p["shortForecast"])
    fd = get(pt["properties"]["forecast"])
    for p in fd["properties"]["periods"][:2]:
        print("NWS", p["name"] + ":", p["detailedForecast"])
except Exception as e:
    print("NWS failed", e)
try:
    u = "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py?" + urllib.parse.urlencode(dict(station="MTC,DTW,DET", data="metar", tz="America/Detroit", format="onlycomma", hours=6))
    u = u.replace("hours=6", "") + "&" + urllib.parse.urlencode(dict(year1=now.year, month1=now.month, day1=now.day, year2=now.year, month2=now.month, day2=now.day + 1))
    txt = urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40).read().decode()
    print("\nRecent observations (METAR):"); print("\n".join(txt.strip().splitlines()[-12:]))
except Exception as e:
    print("obs failed", e)
try:
    rad = get("https://api.weather.gov/alerts/active?point=%s,%s" % (LAT, LON))
    print("\nAlerts:", [f["properties"]["headline"] for f in rad.get("features", [])] or "none")
except Exception as e:
    print("alerts failed", e)
