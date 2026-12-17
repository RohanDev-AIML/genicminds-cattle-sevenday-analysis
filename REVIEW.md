# Pre-Docker review — Cattle Analytics API v2.1
## Verification performed
- Original 15 pytest tests passed on Python 3.12.16.
- Original real sample: 1,637 unique readings, no humidity; both endpoints returned HTTP 200.
- Revised transform returned exactly the same graph-ready JSON as the original on that real request (before the API-generated analysis_id).
- Revised suite: 29 passed; two dependency deprecation warnings remain (AnyIO pytest plugin alias, Starlette TestClient/httpx).
- Actual local Uvicorn HTTP requests: GET /health, POST analysis, POST PDF with analysis_id, POST PDF with raw request all HTTP 200. PDF header and matching snapshot ID verified.
- 15 JavaScript chart adapters rendered to plot data; representative shape, missing-data and source checks passed.
- Generated PDF: 16 pages (cover + 15 graph sections); inspected all pages in a rendered contact sheet. Fixed the constrained-layout warning on 5.5.
- No Docker CLI/daemon is available in the review environment; Docker targets and runtime have NOT been built or run. No live weather call, registry push, or GitHub push was performed.

## File-by-file review
| File | Result / change |
|---|---|
| api.py | Existing two routes and per-process TTL cache retained; GET /health added. Request validation moved to transform where feasible. No auth; do not expose publicly. |
| transform.py | Normalized the uploaded (1) filename; statistical aggregation unchanged; strict validation for invalid windows, cadence (minimum 1 second), invalid codes and scalar fields; boolean sensor readings now flagged invalid. |
| charts.py | No changes. 15 manifest entries; paths tested. |
| render.py | Small-multiple figure layout adjusted to avoid collapse; legend wraps. |
| plot_adapter.js | Normalized filename; preserves prior data shapes while adding missing masks, x labels, support, category names, bands, dashes and weather source. It is still an adapter, not a full UI. |
| requirements.txt | Direct dependencies pinned to versions installed in this review; tzdata added for timezone resolution. Transitive packages and Python image tag are not immutable. |
| requirements-dev.txt | pytest separate from runtime. |
| Dockerfile | Python 3.12 slim, test target, non-root runtime, health check, one worker, weather disabled default, explicit runtime file list. |
| test_transform.py | Original tests retained. |
| test_api_v21.py | Snapshot test now uses synthetic public fixture instead of relying on real animal data. |
| test_hardening.py | Regression checks for malformed input, boolean readings, invalid timestamps, health, PDF request handling, layout. |
| sample_request.json | Replaced only in this new archive with fully synthetic example: 312 timestamps, 24 missing buckets, simulated humidity. No real farm/device coordinates. Original supplied sample remains untouched. |
| README.md | Added Docker build/run/test, endpoint and GitHub steps. |
| smoke_test.py / test_plot_adapter.js | Added actual HTTP smoke check and JS adapter checks. |
| .gitignore / .dockerignore | Exclude local outputs, private fixture conventions, caches and secrets; only explicitly permitted files enter Docker context. Always inspect staged files. |

## Deliberately unchanged / decisions required
- Input body_temp_c is neck surface temperature, not core. Range/IQR/Hampel/spike/flatline flags are deliberately permissive and do not delete statistical outliers. Broad engineering corruption guards remove confirmed invalids. Validate hardware-specific sentinel and temperature limits before any veterinary use; ambient-zero GPS/neighbor rule is only a heuristic.
- Age/breed/location are not statistical model features. Breed is displayed, location only used if weather is enabled. No trained forecast, confidence calibration, or biological risk inference is implemented.
- Activity minutes are estimated from observation shares. Within-bucket ordering is absent. The top two and dominant activity plots show empirically observed probabilities, not future certainty. Confirm actual firmware activity code mapping.
- Missing values are retained; per-signal support and arrival coverage are distinct. Raw batches are capped at 100,000 readings; safe production ingress byte limits and load testing remain necessary.
- For live deployment use authenticated/authorized endpoints, private/shared snapshot storage, ingress/request constraints, rate limits and monitoring. Current snapshot cache is process-local (15 minutes, max 32), hence one worker. Weather provider integration defaults off and needs end-to-end verification. A private GitHub repo does not make the service itself secure.
- Do not publish or push data and images without approval. First build/test locally with the README commands, then create a private repository and review staged files.
