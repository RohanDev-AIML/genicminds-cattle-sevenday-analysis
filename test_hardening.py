import warnings
import pytest
from fastapi.testclient import TestClient
from api import app
from test_transform import payload, row, random_payload
from transform import analyze
from render import figure, plt

@pytest.mark.parametrize("kw", [
    {"interval_minutes": True}, {"interval_minutes": 1e-300},
    {"activity_codes": {}}, {"activity_codes": {"1": "a", "01": "b"}},
    {"timezone": "Invalid/Zone"}, {"window_start": "NaT"},
    {"window_end": "9999-01-01T00:00:00+05:30"},
    {"cattle_id": ["bad"]}, {"sensor_data": [{"body_temp_c": {"bad": 1}}]},
    {"window_start": "2026-03-05T00:00:00-05:00",
     "window_end": "2026-03-12T00:00:00-04:00", "timezone": "America/New_York"},
])
def test_bad_inputs_return_422(kw):
    with TestClient(app) as client:
        assert client.post("/v1/cattle/analysis", json=payload([row()], **kw)).status_code == 422

def test_boolean_is_not_a_measurement():
    r = analyze(payload([row(body_temp_c=True, heart_rate_bpm=True, activity=True)]))
    assert r["quality"]["flags"]["body_temp_c"]["invalid_nulled"] == 1
    assert r["quality"]["flags"]["heart_rate_bpm"]["invalid_nulled"] == 1
    assert r["quality"]["audit"]["activity_invalid_code"] == 1

def test_invalid_timestamp_is_counted():
    r = analyze(payload([row(t="9999-01-01T00:00:00+05:30"), row()]))
    assert r["quality"]["audit"]["rejected_timestamps"] == 1

def test_health_and_invalid_pdf_request():
    with TestClient(app) as client:
        assert client.get("/health").json()["status"] == "ok"
        assert client.post("/v1/cattle/analysis/pdf").status_code == 422
        assert client.post("/v1/cattle/analysis/pdf", json=payload([]), params={"analysis_id": "bad"}).status_code == 422

def test_small_multiple_layout():
    r = analyze(random_payload())
    with warnings.catch_warnings():
        warnings.filterwarnings("error", message="constrained_layout not applied.*")
        f = figure(r, r["charts"][-1], (10, 6))
        try:
            f.canvas.draw()
            assert len(f.axes) == 7
        finally:
            plt.close(f)
