import os
from datetime import date
from wxhist import config, score
from wxhist.common import save_sealed


def test_reads_15_day_highs_and_lows(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(config, "ACCUWEATHER_KEY", "fake-test-key")
    os.makedirs(tmp_path / "private" / "accuweather" / "raw")
    days = [{"Date": f"2026-12-{d:02d}T07:00:00-05:00",
             "Temperature": {"Maximum": {"Value": 30 + d}, "Minimum": {"Value": d}}} for d in range(20, 35 - 1) if d <= 31]
    raw = {"0600 daily MTC": {"DailyForecasts": days}, "0600 hourly MTC": [], "0600 daily DTW": {"DailyForecasts": []}}
    save_sealed(str(tmp_path / "private" / "accuweather" / "raw" / "2026-12-20.sealed.json"), raw, "fake-test-key")
    hi, lo = score.aw_daily("MTC")
    # issued 06Z Dec 20 (1 AM Detroit): Dec 21's high is 1 day ahead, Dec 27's is 7 days ahead
    assert hi[1][date(2026, 12, 21)] == 51 and hi[7][date(2026, 12, 27)] == 57
    # a daily minimum belongs to the night after its date, so Dec 21's minimum is the low for Dec 22
    assert lo[2][date(2026, 12, 22)] == 21
    assert max(hi) <= 14 and all(L >= 0 for L in hi)
