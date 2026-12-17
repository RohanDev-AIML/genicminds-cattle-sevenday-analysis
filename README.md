# Cattle analytics service v2.1

One animal, seven complete local calendar days, 15 chart sections. Both APIs use the same transformation. Python 3.12 is the tested runtime. The two main endpoint contracts remain schema 2.0 / calculation 2.1.

## Start

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
uvicorn api:app --host 0.0.0.0 --port 8000
```

Swagger: http://localhost:8000/docs

## Endpoints

POST /v1/cattle/analysis: send sample_request.json or equivalent JSON. Returns schema_version, calculation_version, analysis_id, meta, quality, calendar, neck_temperature, heart_rate, environment, activity, next_24h, charts. Use plot_adapter.js as a data adapter for your chart library (not a complete UI). All missing values are null. Render calendar zero counts red, missing numeric lines as gaps, and use supplied chart metadata. The adapter must be paired with a renderer that implements hatching, labels, tooltips and bands.

POST /v1/cattle/analysis/pdf: send the same raw request as JSON to generate a report, or POST with query `analysis_id=<ID returned by first API>` and no body to reproduce the exact dashboard data. Returns application/pdf attachment. Snapshot cache is per process, 15 minutes, max 32 entries. Use one worker for local testing; use authenticated persistent/shared storage in deployment.

```bash
curl -X POST http://localhost:8000/v1/cattle/analysis -H 'Content-Type: application/json' --data-binary @sample_request.json -o response.json
curl -X POST http://localhost:8000/v1/cattle/analysis/pdf -H 'Content-Type: application/json' --data-binary @sample_request.json -o report.pdf
```

## Data and decisions
- Exactly 7 days of 24 hours each, midnight-aligned local time. DST-changing windows are not supported. Device interval from 1 second up to 30 minutes; expected schedule anchored at window_start. Non-divisor intervals produce varying expected_counts. Extra observations do not inflate completeness above 100%.
- Activity code mapping supplied in request; default is provisional. Body temperature field is interpreted as neck surface temperature. Confirm sensor semantics and code mapping before use.
- IQR (3), Hampel (5 robust scales), spike (4 C/60 bpm), flatline (6) are flags, not removal. No interpolation of history. Broad corruption guards (temperature >100 C, HR >500 bpm, ambient outside -100..100 C) are provisional engineering choices. The ambient-zero corroboration heuristic is inherited from v2 and needs device validation. Raw request is not modified; anomaly counts are returned, not full per-row masks.
- Hourly means weight available half-hours equally; valid_half_hours identifies partial hours. Cross-day averages give each available day equal weight. Activity probabilities are observation frequencies, not calibrated probabilities or measured duration. Stacked bars show allocations, not event order.
- Weather is off by default. Set WEATHER_ENABLED=true to attempt Open-Meteo; provider timestamps must match requested hours. Historical fallback is labelled. Live integration has not been tested here; missing humidity is never synthesized. Historical requests may fall outside forecast provider horizon.
- Security before deployment: authentication/authorization, per-tenant snapshots, ingress byte limits, rate limiting, logging and shared cache. Current service is a tested local reference, not hardened production deployment.

## Docker (Windows PowerShell / Docker Desktop)
Run the following commands from this folder (Docker Desktop must be running):

```powershell
docker version
docker build --target test -t cattle-analytics-test:2.1 .
docker build -t cattle-analytics:2.1 .
docker run -d --name cattle-analytics -p 127.0.0.1:8000:8000 cattle-analytics:2.1
docker ps
docker logs cattle-analytics
Invoke-RestMethod http://localhost:8000/health
python smoke_test.py
# Optional JavaScript adapter checks if Node.js is installed:
node test_plot_adapter.js
```

Health endpoint: GET /health. Swagger: http://localhost:8000/docs.
The smoke script tests both PDF modes and writes response.json, report.pdf and report_raw.pdf.
Do not run on an existing port 8000; stop the local Uvicorn server first or map a different host port (e.g. 8001) and pass http://localhost:8001 to smoke_test.py.
Stop and remove the container: `docker rm -f cattle-analytics`.
The test image installs pytest and executes the test suite during build. The final image runs as non-root, excludes test tools/data, defaults to weather disabled and uses a single worker so snapshot reuse works. Only the direct dependency versions are pinned; the base tag and transitive dependencies are not immutable. Real Docker validation remains to be performed on a machine with Docker.

## Tests
`pip install -r requirements-dev.txt` then `python -m pytest -q`.
The bundled sample_request.json is a NEW SYNTHETIC fixture: 312 timestamps out of 336 expected, 24 missing; humidity is simulated with occasional missing values. The original real Sahiwal sample is not included in this GitHub-ready archive. Keep it privately and use it only with appropriate authorization. Tests cover invariants, bad inputs, missing data, JSON and PDF endpoints, 15 chart paths, and snapshot reuse.

## GitHub
After tests pass, create an empty PRIVATE repository first (no initial README), then:
```powershell
git init
git add .
git status
git commit -m "Add cattle analytics API v2.1"
git branch -M main
git remote add origin https://github.com/YOUR-ACCOUNT/YOUR-REPO.git
git push -u origin main
```
Review staged content before committing. No real cattle requests, secrets, generated responses, or PDFs should be committed. A GitHub code push is different from a Docker registry image push; publish the image separately only after approval. Do not expose this unauthenticated development service to the internet.
