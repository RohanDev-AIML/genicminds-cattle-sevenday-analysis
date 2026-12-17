"""Run: uvicorn api:app --host 0.0.0.0 --port 8000"""
import os
import threading
import time
import uuid
from collections import OrderedDict
from typing import Any
import httpx
import pandas as pd
import numpy as np
from fastapi import FastAPI, HTTPException, Body, Query
from fastapi.responses import Response
from transform import analyze, check_request, PayloadError
from render import render_pdf

app = FastAPI(title="Cattle analytics", version="2.1")
WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
CACHE_TTL = 900
CACHE_MAX = 32
cache = OrderedDict()
lock = threading.Lock()
render_lock = threading.Lock()


def fetch_forecast(payload):
    if os.getenv("WEATHER_ENABLED", "false").lower() != "true" or not payload.get("location"):
        return None
    _, end, _, _ = check_request(payload)
    fmt = "%Y-%m-%dT%H:%M"
    try:
        res = httpx.get(WEATHER_URL, timeout=5, params=dict(
            latitude=payload["location"]["latitude"], longitude=payload["location"]["longitude"],
            hourly="temperature_2m,relative_humidity_2m", timezone=payload["timezone"],
            start_hour=end.strftime(fmt), end_hour=(end + pd.Timedelta(hours=24)).strftime(fmt)))
        res.raise_for_status()
        h = res.json()["hourly"]
        expected = [(end + pd.Timedelta(hours=i)).strftime(fmt) for i in range(25)]
        if h["time"] != expected:
            return None
        vals = [h["temperature_2m"], h["relative_humidity_2m"]]
        if any(len(v) != 25 or not np.isfinite(np.asarray(v, dtype=float)).all() for v in vals):
            return None
        return dict(source="open-meteo", ambient_temp_c=vals[0], humidity_pct=vals[1])
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return None


def run(payload):
    try:
        check_request(payload)
        location = payload.get("location")
        if location is not None:
            if not isinstance(location, dict):
                raise PayloadError("location must be an object")
            for key, limit in [("latitude", 90), ("longitude", 180)]:
                val = location.get(key)
                if isinstance(val, bool) or not isinstance(val, (int, float)) or not -limit <= val <= limit:
                    raise PayloadError(f"invalid location.{key}")
        result = analyze(payload, fetch_forecast(payload))
    except PayloadError as e:
        raise HTTPException(422, str(e)) from e
    result["analysis_id"] = uuid.uuid4().hex
    with lock:
        now = time.monotonic()
        for k in list(cache):
            if cache[k][0] <= now:
                del cache[k]
        cache[result["analysis_id"]] = (now + CACHE_TTL, result)
        while len(cache) > CACHE_MAX:
            cache.popitem(last=False)
    return result


@app.get("/health", include_in_schema=False)
def health():
    return {"status": "ok", "version": app.version}


@app.post("/v1/cattle/analysis")
def analysis(payload: dict[str, Any]):
    return run(payload)


@app.post("/v1/cattle/analysis/pdf")
def analysis_pdf(payload: dict[str, Any] | None = Body(None), analysis_id: str | None = Query(None)):
    if analysis_id is not None:
        if payload is not None:
            raise HTTPException(422, "send either analysis_id or request body, not both")
        with lock:
            entry = cache.get(analysis_id)
            if entry is None or entry[0] <= time.monotonic():
                raise HTTPException(404, "analysis snapshot expired or unavailable")
            result = entry[1]
    elif payload is not None:
        result = run(payload)
    else:
        raise HTTPException(422, "request body or analysis_id required")
    with render_lock:
        pdf = render_pdf(result)
    return Response(pdf, media_type="application/pdf", headers={
        "Content-Disposition": 'attachment; filename="cattle_analysis.pdf"',
        "X-Analysis-ID": result["analysis_id"], "Cache-Control": "no-store"})
