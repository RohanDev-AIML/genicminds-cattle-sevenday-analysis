"""python -m pytest -q   (self-contained: builds its own payloads)"""
import numpy as np
import pandas as pd
import pytest
from transform import analyze, PayloadError
from render import get, render_pdf


def payload(rows, **kw):
    p = dict(timezone="Asia/Kolkata", interval_minutes=3, window_start="2026-12-04T00:00:00+05:30",
             window_end="2026-12-11T00:00:00+05:30", sensor_data=rows)
    p.update(kw)
    return p


def row(t="2026-12-04T00:01:00+05:30", **kw):
    r = dict(timestamp=t, body_temp_c=36.0, heart_rate_bpm=70, activity=1, ambient_temp_c=20.0, humidity_pct=60)
    r.update(kw)
    return r


def random_payload(seed=1):
    g = np.random.default_rng(seed)
    start = pd.Timestamp("2026-12-04T00:00:00+05:30")
    rows = [row((start + pd.Timedelta(minutes=int(m))).isoformat(), body_temp_c=float(g.uniform(30, 40)),
                heart_rate_bpm=int(g.integers(60, 90)), activity=int(g.integers(1, 6)))
            for m in range(0, 7 * 1440, 7) if not 2000 < m < 3500]
    return payload(rows)


def test_invariants():
    r = analyze(random_payload())
    for h, n in enumerate(r["activity"]["hourly_probabilities"]["n_days"]):
        if n:
            assert sum(v[h] for v in r["activity"]["hourly_probabilities"]["data"].values()) == pytest.approx(1, abs=1e-3)
    assert r["activity"]["daily_distribution"]["total_hours"] == pytest.approx(24, abs=1e-3)
    assert len(r["charts"]) == 15
    assert np.sum(r["calendar"]["counts"]) == r["quality"]["audit"]["unique_timestamps"]


def test_every_chart_path_resolves():
    r = analyze(random_payload())

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k == "path" or k.endswith("_path"):
                    get(r, v)
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(r["charts"])


def test_median_and_envelope_by_hand():
    rows = [row("2026-12-04T00:01:00+05:30", body_temp_c=38.0), row("2026-12-04T00:04:00+05:30", body_temp_c=25.0),
            row("2026-12-04T00:07:00+05:30", body_temp_c=38.2), row("2026-12-05T00:01:00+05:30", body_temp_c=37.0)]
    h = analyze(payload(rows))["neck_temperature"]["half_hour"]
    assert (h["min"][0], h["mean"][0], h["max"][0], h["n_days"][0]) == (37.0, 37.5, 38.0, 2)


def test_bad_values_are_nulled_and_counted():
    rows = [row(heart_rate_bpm=0), row("2026-12-04T00:04:00+05:30", body_temp_c="abc"),
            row("2026-12-04T00:07:00+05:30", ambient_temp_c=0, gps_available=False), row("2026-12-04T00:10:00+05:30")]
    f = analyze(payload(rows))["quality"]["flags"]
    assert [f[k]["invalid_nulled"] for k in ("heart_rate_bpm", "body_temp_c", "ambient_temp_c")] == [1, 1, 1]


def test_real_cold_zero_is_kept():
    rows = [row(f"2026-12-04T00:{m:02d}:00+05:30", ambient_temp_c=v) for m, v in ((1, 1.0), (4, 0.0), (7, 1.0))]
    assert analyze(payload(rows))["quality"]["flags"]["ambient_temp_c"]["invalid_nulled"] == 0


def test_timestamps():
    a = analyze(payload([row(), row("2026-12-04T02:00:00.500+05:30"), row("2026-12-04T03:00:00")]))["quality"]["audit"]
    assert (a["rows_in_window"], a["rejected_timestamps"]) == (2, 1)


@pytest.mark.parametrize("bad", [dict(window_start="2026-12-04T05:00:00+05:30", window_end="2026-12-11T05:00:00+05:30"),
                                 dict(window_end="2026-12-10T00:00:00+05:30"), dict(interval_minutes=0)])
def test_bad_requests(bad):
    with pytest.raises(PayloadError):
        analyze(payload([row()], **bad))


def test_empty_week_renders():
    r = analyze(payload([]))
    assert r["activity"]["daily_distribution"]["unknown_hours"] == 24
    assert render_pdf(r)[:4] == b"%PDF"


def test_forecast_interpolation_and_bias_sign():
    hourly = dict(ambient_temp_c=list(range(25)), humidity_pct=[50] * 25)
    r = analyze(payload([row(ambient_temp_c=12)]), hourly, provider_history=[10.0] * 168)
    assert r["environment"]["forecast"]["ambient_temp_c"][1] == 2.5    # 0.5 + (12 - 10)


def test_http():
    from fastapi.testclient import TestClient
    import api
    c = TestClient(api.app)
    p = payload([row()])
    assert c.post("/v1/cattle/analysis", json=p).status_code == 200
    res = c.post("/v1/cattle/analysis/pdf", json=p)
    assert res.headers["content-type"] == "application/pdf"
    assert c.post("/v1/cattle/analysis", json=payload([], interval_minutes=0)).status_code == 422
