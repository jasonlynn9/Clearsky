"""Shared helpers for the forecast study (see study/PROTOCOL.md)."""
import gzip, json, os, time, urllib.error, urllib.parse, urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("STUDY_DATA", os.path.join(os.path.dirname(ROOT), "data", "study"))
UA = {"User-Agent": "Clearsky forecast study (personal, non-commercial; github.com/jasonlynn9/Clearsky)"}

REGIONS = {
    "Northeast": "CT DE ME MD MA NH NJ NY PA RI VT",
    "Upper Midwest": "IA MI MN WI",
    "Ohio Valley": "IL IN KY MO OH TN WV",
    "Southeast": "AL FL GA NC SC VA",
    "Northern Rockies and Plains": "MT NE ND SD WY",
    "South": "AR KS LA MS OK TX",
    "Southwest": "AZ CO NM UT",
    "Northwest": "ID OR WA",
    "West": "CA NV",
}
MODELS = ["ecmwf_ifs025", "gfs_seamless", "ncep_nbm_conus", "gem_seamless", "icon_seamless"]
LEADS = list(range(1, 8))
YEAR = 2026


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def get(url, params=None, tries=4, raw=False):
    if params:
        url = url + "?" + urllib.parse.urlencode(params, doseq=True)
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
                body = r.read()
            return body.decode() if raw else json.loads(body)
        except urllib.error.HTTPError as e:
            if e.code == 429:
                raise RateLimited(e.read()[:300].decode(errors="replace"))
            if e.code in (400, 404) or i == tries - 1:
                raise RuntimeError(f"HTTP {e.code} for {url[:150]}: {e.read()[:300]!r}") from None
        except (urllib.error.URLError, TimeoutError) as e:
            if i == tries - 1:
                raise
        time.sleep(5 * (i + 1))


class RateLimited(Exception):
    pass


def save_gz(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with gzip.open(tmp, "wt") as f:
        json.dump(obj, f, separators=(",", ":"))
    os.replace(tmp, path)


def load_gz(path, default=None):
    try:
        with gzip.open(path, "rt") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def save_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(obj, f, indent=1)


def load_json(path, default=None):
    try:
        return json.load(open(path))
    except FileNotFoundError:
        return default
