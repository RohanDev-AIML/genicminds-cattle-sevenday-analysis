import json
from pathlib import Path
from fastapi.testclient import TestClient
from test_transform import payload, row
from transform import analyze
import api


def test_nondivisor_and_partial_hour():
    r = analyze(payload([row()], interval_minutes=7))
    assert set(sum(r['calendar']['expected_counts'], [])) == {4, 5}
    assert r['neck_temperature']['hourly_daily_lines']['series'][0]['valid_half_hours'][0] == 1
    assert r['quality']['reading_completeness_pct'] > 0


def test_corrupt_and_suspicious():
    r = analyze(payload([row(body_temp_c=1000, heart_rate_bpm=210)]))
    assert r['neck_temperature']['half_hour']['mean'][0] is None
    assert r['heart_rate']['half_hour']['mean'][0] == 210
    assert r['quality']['flags']['heart_rate_bpm']['range_suspect'] == 1


def test_snapshot_and_synthetic_sample(monkeypatch):
    monkeypatch.setenv('WEATHER_ENABLED', 'false')
    client = TestClient(api.app)
    p = json.loads(Path('sample_request.json').read_text())
    response = client.post('/v1/cattle/analysis', json=p)
    assert response.status_code == 200
    r = response.json()
    assert len(r['charts']) == 15
    assert r['quality']['audit']['unique_timestamps'] == 312
    assert 0 < r['quality']['coverage']['humidity_pct']['valid_slots'] < 312
    assert r['quality']['empty_buckets'] == 24
    pdf = client.post('/v1/cattle/analysis/pdf', params={'analysis_id': r['analysis_id']})
    assert pdf.status_code == 200 and pdf.content.startswith(b'%PDF')
    assert pdf.headers['X-Analysis-ID'] == r['analysis_id']
    assert client.post('/v1/cattle/analysis/pdf', params={'analysis_id': 'unknown'}).status_code == 404
