"""Capture the exact API responses the app requests for Macomb 48044, so the Claude artifact demo
can replay real data (the demo page cannot reach the internet itself)."""
import json, time
from .common import get, log, save, path

LAT, LON = 42.6442, -82.8985
MODELS = "ecmwf_ifs025,gfs_seamless,ncep_nbm_conus,gem_seamless,icon_seamless"
HV = ("direct_normal_irradiance,direct_radiation,diffuse_radiation,temperature_2m,temperature_925hPa,temperature_850hPa,precipitation,rain,showers,snowfall,precipitation_probability,"
      "weather_code,cloud_cover,wind_speed_10m,wind_gusts_10m,wind_direction_10m,relative_humidity_2m,dew_point_2m,"
      "pressure_msl,visibility,uv_index,cape,is_day")
U = "&temperature_unit=fahrenheit&wind_speed_unit=mph&precipitation_unit=inch&timezone=auto"


def run():
    ll = f"latitude={LAT}&longitude={LON}"
    p4 = f"{LAT:.4f},{LON:.4f}"
    urls = {
        "fc": f"https://api.open-meteo.com/v1/forecast?{ll}&current=temperature_2m&hourly={HV}&minutely_15=precipitation&daily=sunrise,sunset&forecast_days=16&past_days=1{U}",
        "en": f"https://ensemble-api.open-meteo.com/v1/ensemble?{ll}&hourly=precipitation,temperature_2m&models=gfs_seamless,ecmwf_ifs025&forecast_days=16&past_days=1{U}",
        "aq": f"https://air-quality-api.open-meteo.com/v1/air-quality?{ll}&current=us_aqi,pm2_5&timezone=auto",
        "pt": f"https://api.weather.gov/points/{p4}",
        "al": f"https://api.weather.gov/alerts/active?point={p4}",
        "md": f"https://api.open-meteo.com/v1/forecast?{ll}&daily=temperature_2m_max,temperature_2m_min,precipitation_sum,snowfall_sum,wind_gusts_10m_max,precipitation_probability_max&models={MODELS}&forecast_days=8{U}",
        "mh": f"https://api.open-meteo.com/v1/forecast?{ll}&hourly=temperature_2m,precipitation,wind_gusts_10m,relative_humidity_2m,dew_point_2m,pressure_msl,cloud_cover,snowfall&models={MODELS}&forecast_days=8{U}",
        "pm": f"https://api.open-meteo.com/v1/forecast?{ll}&daily=temperature_2m_max,temperature_2m_min,precipitation_sum,snowfall_sum&past_days=45&forecast_days=1{U}",
        "met": f"https://api.met.no/weatherapi/locationforecast/2.0/compact?lat={LAT:.4f}&lon={LON:.4f}",
    }
    out = {"captured": int(time.time() * 1000), "place": {"lat": LAT, "lon": LON}, "r": {}}
    for k, u in urls.items():
        try:
            out["r"][k] = get(u)
        except Exception as e:
            log("preview", k, "failed", e)
    pp = (out["r"].get("pt") or {}).get("properties") or {}
    for k, key in (("fd", "forecast"), ("fh", "forecastHourly")):
        if pp.get(key):
            try:
                out["r"][k] = get(pp[key])
            except Exception as e:
                log("preview", k, "failed", e)
    if pp.get("cwa"):
        try:
            lst = get(f"https://api.weather.gov/products/types/AFD/locations/{pp['cwa']}")
            out["r"]["afdlist"] = {"@graph": lst.get("@graph", [])[:1]}
            pid = out["r"]["afdlist"]["@graph"][0]["@id"]
            out["r"]["afd"] = get(pid)
        except Exception as e:
            log("preview", "afd", "failed", e)
    save(path("preview", "capture.json"), out)
    log("preview captured:", ", ".join(sorted(out["r"])))
