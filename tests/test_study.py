import sys, os
from datetime import timedelta
from zoneinfo import ZoneInfo
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "study"))
import fetch, score  # noqa: E402


def test_local_windows_and_gusts():
    N, tz = fetch.N, ZoneInfo("America/Detroit")
    T = np.array([(fetch.START + timedelta(hours=i)).astimezone(tz).hour for i in range(N)], float)
    G = np.full(N, np.nan); G[5000] = 30
    obs, f = fetch.reduce(T, np.full(N, 0.01), G, {"blend": ({1: T}, {1: np.full(N, 0.01)}, {1: np.full(N, 25.0)})}, "America/Detroit")
    assert obs["hi"]["2026-07-04"] == 19 and obs["lo"]["2026-07-04"] == 0
    assert obs["p12"]["2026-07-04T00"] == 0.12
    assert len(obs["g"]) == 1 and len(f["blend"]["1"]["g"]) == 365


def test_self_correction_is_causal():
    days = [d.isoformat() for d in score.DAYS]
    obs = {"hi": {d: 50.0 for d in days}}
    blend = {"hi": {d: 47.0 for d in days}}          # always 3 degrees cold
    out = score.self_correct(blend, obs, 2, "hi")
    assert out[days[0]] == 47.0                       # nothing known yet on day one
    assert out[days[2]] == 47.0                       # lead 2: day 3 may only use errors from before day 1, and there are none
    assert 49.0 < out[days[-1]] < 50.0                # learned most of the cold lean by year end
