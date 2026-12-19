"""Places, sources and settings. Edit here, not in the code."""
import os

HOME = {"id": "home", "name": "Macomb 48044", "lat": 42.6442, "lon": -82.8985}

# Scoring happens at real weather stations, because that is where "what happened" is measured.
STATIONS = [
    {"id": "MTC", "name": "Selfridge ANGB", "lat": 42.6080, "lon": -82.8355,
     "pfm": "Mt. Clemens-Macomb", "pfm_pil": "PFMDTX"},
    {"id": "DTW", "name": "Detroit Metro", "lat": 42.2124, "lon": -83.3534,
     "pfm": "Romulus-Wayne", "pfm_pil": "PFMDTX"},
]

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
    "clearsky_blend": ("Clearsky, blend setting (default)", "derived"),
    "clearsky": ("Clearsky, NWS setting", "derived"),
    "blend": ("5-model average (raw)", "derived"),
    **{f"om:{k}": (v, "model") for k, v in MODELS.items()},
}

USER_AGENT = os.environ.get("WX_USER_AGENT", "Clearsky-history/0.1 (personal weather app; github actions)")
DATA_DIR = os.environ.get("WX_DATA_DIR", os.path.join(os.path.dirname(os.path.dirname(__file__)), "data"))
TZ = "America/Detroit"

# AccuWeather: personal developer key, kept in the repo secret ACCUWEATHER_KEY (never in code or the app)
ACCUWEATHER_KEY = os.environ.get("WX_ACCUWEATHER_KEY", "").strip()
