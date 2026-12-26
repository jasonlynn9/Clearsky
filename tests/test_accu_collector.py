import json, os
from datetime import datetime, timedelta, timezone
import pytest
from wxhist import config, accu


@pytest.fixture
def fake(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(config, "ACCUWEATHER_KEY", "fake-test-key")
    calls = []

    def get(url, params=None, tries=2, headers=None):
        assert headers["Authorization"] == "Bearer fake-test-key"
        assert "apikey" not in (params or {})
        calls.append(url)
        if "geoposition" in url:
            return {"Key": "123", "LocalizedName": "X"}
        if "hourly" in url:
            t0 = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
            return [{"DateTime": (t0 + timedelta(hours=i)).isoformat(), "Temperature": {"Value": 30},
                     "PrecipitationProbability": 0, "TotalLiquid": {"Value": 0}, "Snow": {"Value": 0},
                     "WindGust": {"Speed": {"Value": 10}}, "HasPrecipitation": False} for i in range(120)]
        return [{"x": 1}]
    monkeypatch.setattr(accu, "get", get)
    return tmp_path, calls


def _usage(tmp):
    return os.path.join(tmp, "private", "accuweather", "usage.json")


def test_only_fetches_when_due(fake):
    tmp, calls = fake
    accu.run()
    first = len(calls)
    assert first >= 7 * 3                      # hourly, daily and observed for each station
    accu.run()
    assert len(calls) == first                 # nothing due again right away
    u = json.load(open(_usage(tmp)))
    u["last"]["hourly"] = "2026-01-01T00:00:00Z"
    json.dump(u, open(_usage(tmp), "w"))
    accu.run()
    assert len(calls) == first + len(config.STATIONS)   # only the overdue hourly forecasts


def test_failure_fails_job_and_retries(fake, monkeypatch):
    tmp, calls = fake
    good = accu.get

    def flaky(url, *a, **k):
        if "hourly" in url:
            raise RuntimeError("HTTP 503")
        return good(url, *a, **k)
    monkeypatch.setattr(accu, "get", flaky)
    with pytest.raises(SystemExit):
        accu.run()
    assert accu.Budget().due("hourly", 50)      # not marked done, so the next run retries


def test_data_is_sealed(fake):
    tmp, _ = fake
    accu.run()
    raw_dir = os.path.join(tmp, "private", "accuweather", "raw")
    for f in os.listdir(raw_dir):
        txt = open(os.path.join(raw_dir, f)).read()
        assert "Temperature" not in txt and "PrecipitationProbability" not in txt
