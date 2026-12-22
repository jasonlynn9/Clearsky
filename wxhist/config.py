"""Places, sources and settings. Edit here, not in the code."""
import os

HOME = {"id": "home", "name": "Macomb 48044", "lat": 42.6442, "lon": -82.8985}

# Scoring happens at real weather stations, because that is where "what happened" is measured.
STATIONS = [
    {"id": "MTC", "name": "Selfridge ANGB", "area": "Macomb, MI", "lat": 42.6080, "lon": -82.8355,
     "pfm": "Mt. Clemens-Macomb", "pfm_pil": "PFMDTX", "tz": "America/Detroit"},
    {"id": "DTW", "name": "Detroit Metro", "area": "Romulus, MI", "lat": 42.2124, "lon": -83.3534,
     "pfm": "Romulus-Wayne", "pfm_pil": "PFMDTX", "tz": "America/Detroit"},
    {"id": "DET", "name": "Detroit City Airport", "area": "Sterling Heights, MI", "lat": 42.4092, "lon": -83.0099,
     "pfm": "Detroit-Wayne", "pfm_pil": "PFMDTX", "tz": "America/Detroit"},
    {"id": "FNT", "name": "Flint Bishop Airport", "area": "Davison, MI", "lat": 42.9654, "lon": -83.7436,
     "pfm": "Flint-Genesee", "pfm_pil": "PFMDTX", "tz": "America/Detroit"},
    {"id": "TOL", "name": "Toledo Express Airport", "area": "Holland, OH", "lat": 41.5868, "lon": -83.8078,
     "pfm": "Toledo-Lucas", "pfm_pil": "PFMCLE", "tz": "America/New_York"},
    {"id": "JAX", "name": "Jacksonville Intl Airport", "area": "Jacksonville, FL", "lat": 30.4941, "lon": -81.6879,
     "pfm": "Jacksonville-Duval", "pfm_pil": "PFMJAX", "tz": "America/New_York"},
    {"id": "SFO", "name": "San Francisco Intl Airport", "area": "San Francisco, CA", "lat": 37.6197, "lon": -122.3647,
     "pfm": "San Francisco Airport-San Mateo", "pfm_pil": "PFMMTR", "tz": "America/Los_Angeles"},
]
STATION = {s["id"]: s for s in STATIONS}


def acis_bbox(st, dlat=0.15, dlon=0.2):
    """Box of volunteer (CoCoRaHS / co-op) daily reports around a station: W,S,E,N."""
    return f"{st['lon'] - dlon:.2f},{st['lat'] - dlat:.2f},{st['lon'] + dlon:.2f},{st['lat'] + dlat:.2f}"

# Open-Meteo models scored through the Previous Runs API.
MODELS = {
    "best_match": "Open-Meteo best match (GFS in archive)",
    "ecmwf_ifs025": "ECMWF (European)",
    "gfs_seamless": "GFS (US global)",
    "ncep_nbm_conus": "NBM (NOAA blend)",
    "gem_seamless": "GEM (Canada)",
    "icon_seamless": "ICON (Germany)",
}
OM_VARS = ["temperature_2m", "dew_point_2m", "precipitation", "snowfall",
           "wind_speed_10m", "wind_gusts_10m", "cloud_cover", "weather_code"]
LEADS = list(range(0, 8))
BLEND_MODELS = ["ecmwf_ifs025", "gfs_seamless", "ncep_nbm_conus", "gem_seamless", "icon_seamless"]  # 0 = same day, 1..7 days ahead

# Box for CoCoRaHS / co-op daily reports (snowfall truth near home): W,S,E,N
ACIS_BBOX = "-83.10,42.52,-82.72,42.78"

SOURCES = {
    # id: (display name, kind)
    "nws": ("NWS official", "nws"),
    "nws_grid": ("NWS app forecast", "snapshot"),
    "metno": ("MET Norway", "snapshot"),
    "accuweather": ("AccuWeather", "snapshot"),
    "clearsky_bc": ("Clearsky, self-correcting blend (default)", "derived"),
    "clearsky_blend": ("Clearsky, blend before correction", "derived"),
    "clearsky": ("Clearsky, NWS setting", "derived"),
    "blend": ("5-model average (raw)", "derived"),
    **{f"om:{k}": (v, "model") for k, v in MODELS.items()},
}

USER_AGENT = os.environ.get("WX_USER_AGENT", "Clearsky-history/0.1 (personal weather app; github actions)")
DATA_DIR = os.environ.get("WX_DATA_DIR", os.path.join(os.path.dirname(os.path.dirname(__file__)), "data"))
TZ = "America/Detroit"

# AccuWeather: personal developer key, kept in the repo secret ACCUWEATHER_KEY (never in code or the app)
ACCUWEATHER_KEY = os.environ.get("WX_ACCUWEATHER_KEY", "").strip()
