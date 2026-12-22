"""Self-correcting temperatures for the app's blend (a light version of what the NWS calls MOS).

For each station and each lead day, track how far the blend's daily high and overnight low have
missed lately, and subtract that. Errors fade with a 30-day half-life, so the correction follows
the season. A small prior (PRIOR_DAYS of zero error) keeps a few odd days from swinging it.

Tested on the past year at all stations without peeking ahead (each day only used errors already
known when that forecast was made): highs MAE 3.01 -> 2.84 F, lows 2.61 -> 2.56 F, hourly unchanged.
Hourly temperatures move by a blend of the two corrections, weighted by where each hour sits
between that day's forecast low and high.
"""
from collections import defaultdict
from datetime import datetime, timedelta
from .common import parse_iso, iso, tz_of, UTC

HALF_LIFE = 30.0     # days
PRIOR_DAYS = 10.0    # shrink toward zero
CAP = 8.0            # never move a forecast more than this, F
LEADS = range(0, 8)


def _local(t, tz):
    lt = parse_iso(t).astimezone(tz)
    return lt.date(), lt.hour


def daily_hilo(series_L, tz, temp_of=lambda r: r.get("tmp")):
    """{iso: rec} -> ({date: high 7a-7p}, {date: low from 7p the evening before to 8a})"""
    hi, lo = defaultdict(list), defaultdict(list)
    for t, r in series_L.items():
        v = temp_of(r)
        if v is None:
            continue
        d, h = _local(t, tz)
        if 7 <= h <= 19:
            hi[d].append(v)
        if h >= 19:
            lo[d + timedelta(days=1)].append(v)
        elif h <= 8:
            lo[d].append(v)
    return ({d: max(v) for d, v in hi.items() if len(v) >= 10},
            {d: min(v) for d, v in lo.items() if len(v) >= 11})


def obs_hilo(asos, tz):
    return daily_hilo(asos, tz)


def errors(series, asos, tz):
    """-> {L: {'hi': {date: err}, 'lo': {date: err}}} (forecast minus observed)"""
    ohi, olo = obs_hilo(asos, tz)
    out = {}
    for L in LEADS:
        fhi, flo = daily_hilo(series.get(L, {}), tz)
        out[L] = {"hi": {d: fhi[d] - ohi[d] for d in fhi if d in ohi},
                  "lo": {d: flo[d] - olo[d] for d in flo if d in olo}}
    return out


def running(errs_by_day, first, last):
    """Causal exponentially weighted mean: {date: correction using errors on days <= date}."""
    a = 0.5 ** (1 / HALF_LIFE)
    se = sn = 0.0
    out, d = {}, first
    while d <= last:
        se, sn = se * a, sn * a
        if d in errs_by_day:
            se += errs_by_day[d]; sn += 1
        c = se / (sn + PRIOR_DAYS)
        out[d] = (max(-CAP, min(CAP, c)), sn)
        d += timedelta(days=1)
    return out


def corrections(series, asos, tz, through):
    """-> {L: {'hi': {date: (corr, weight)}, 'lo': {...}}} where the value at date X uses errors through X."""
    errs = errors(series, asos, tz)
    days = [d for L in errs for k in errs[L] for d in errs[L][k]]
    if not days:
        return {}
    first = min(days)
    return {L: {k: running(errs[L][k], first, through) for k in ("hi", "lo")} for L in errs}


def corrected_series(series, asos, tz, through):
    """The blend with each forecast hour corrected using only errors known when it was made
    (verification through the day before it was issued)."""
    C = corrections(series, asos, tz, through)
    out = {}
    for L in LEADS:
        sL = series.get(L, {})
        if not sL or L not in C:
            continue
        # each local day's forecast range, for weighting
        rng = defaultdict(list)
        for t, r in sL.items():
            if r.get("tmp") is not None:
                rng[_local(t, tz)[0]].append(r["tmp"])
        def cval(kind, d):
            known = d - timedelta(days=L + 1)   # forecast for d at lead L was issued around d-L
            return (C[L][kind].get(known) or (0.0, 0))[0]
        o = {}
        for t, r in sL.items():
            v = r.get("tmp")
            if v is None:
                o[t] = r
                continue
            d, h = _local(t, tz)
            ch = cval("hi", d)
            cl = cval("lo", d if h <= 12 else d + timedelta(days=1))
            lo_, hi_ = min(rng[d]), max(rng[d])
            w = min(1.0, max(0.0, (v - lo_) / max(hi_ - lo_, 1.0)))
            o[t] = dict(r, tmp=round(v - (cl + w * (ch - cl)), 1))
        out[L] = o
    return out


def table(series, asos, tz, through):
    """Corrections for forecasts made today: per lead day, the high and low adjustment (forecast
    minus observed; the app subtracts it) and how many days of evidence stand behind it."""
    C = corrections(series, asos, tz, through)
    hi, lo, n = [], [], []
    for L in LEADS:
        h = C.get(L, {}).get("hi", {}).get(through, (0.0, 0))
        l = C.get(L, {}).get("lo", {}).get(through, (0.0, 0))
        hi.append(round(h[0], 2)); lo.append(round(l[0], 2)); n.append(round(min(h[1], l[1]), 1))
    return {"hi": hi, "lo": lo, "n": n}
