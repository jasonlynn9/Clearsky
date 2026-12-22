from datetime import datetime, timedelta, date
from wxhist import biascorr
from wxhist.common import iso, tz_of

def _hours(d0, n_days, f):
    tz = tz_of("MTC")
    out = {}
    for k in range(n_days * 24):
        t = datetime(d0.year, d0.month, d0.day, tzinfo=tz) + timedelta(hours=k)
        out[iso(t)] = f(t)
    return out

def test_learns_cold_highs_without_peeking():
    tz = tz_of("MTC")
    d0 = date(2026, 1, 1)
    curve = lambda t: 30 + 10 * max(0, 1 - abs(t.astimezone(tz).hour - 15) / 8)
    asos = {k: {"tmp": v} for k, v in _hours(d0, 120, curve).items()}
    # forecast highs 3 degrees too cold, lows right
    fc = {k: {"tmp": v - 3 * max(0, (v - 30) / 10)} for k, v in _hours(d0, 120, curve).items()}
    series = {L: fc for L in range(8)}
    through = d0 + timedelta(days=119)
    tab = biascorr.table(series, asos, tz, through)
    assert -3.1 < tab["hi"][1] < -2.0 and abs(tab["lo"][1]) < 0.3
    cs = biascorr.corrected_series(series, asos, tz, through)
    late = [k for k in cs[1] if k > iso(datetime(2026, 4, 1, tzinfo=tz))]
    hi_t = [k for k in late if k.endswith("T20:00:00Z") or "T20:00" in k]
    assert any(cs[1][k]["tmp"] > fc[k]["tmp"] + 1.5 for k in late)
    # the first days have no history, so nothing moves
    early = [k for k in cs[1] if k < iso(datetime(2026, 1, 2, tzinfo=tz))]
    assert all(cs[1][k]["tmp"] == round(fc[k]["tmp"], 1) for k in early)
