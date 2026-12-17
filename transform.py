"""7-day sensor payload -> graph-ready JSON for the 15 cattle analyses (spec v2)."""
import warnings
import math
import re
import numpy as np
import pandas as pd

SLOTS, HOURS, DAYS = 48, 24, 7
MAX_READINGS = 100_000
MIN_INTERVAL_MINUTES = 1 / 60  # one second; prevents overflow / nonsensical cadence
SIGNALS = ["body_temp_c", "heart_rate_bpm", "ambient_temp_c", "humidity_pct"]
LIMITS = {"body_temp_c": (15, 43), "heart_rate_bpm": (25, 200),
          "ambient_temp_c": (-5, 50), "humidity_pct": (0, 100)}
DEFAULT_ACTIVITY_CODES = {1: "Rumination", 2: "Lying", 3: "Walking",
                          4: "Sitting", 5: "Standing", 6: "Eating"}
ACTIVITY_COLORS = ["#2e7d32", "#1f66b5", "#e8820f", "#8a3ea0", "#c92c6d", "#00897b", "#6d4c41"]
DAY_COLORS = ["#2b5fa8", "#23876a", "#a97a1f", "#8055b0", "#00899c", "#e07b39", "#94497a"]
MISSING = "#d32f2f"
RAMPS = {"calendar": ["#e3f4e1", "#7fbf7b", "#17663a"],
         "body_temp_c": ["#fffbe0", "#fdbe4b", "#e8700c", "#6b2203"],
         "heart_rate_bpm": ["#f4f9fd", "#9ecae1", "#3182bd", "#08306b"]}
SPIKE_T = {"body_temp_c": 4.0, "heart_rate_bpm": 60.0, "ambient_temp_c": 4.0, "humidity_pct": 20.0}
HAMPEL_FLOOR = {"body_temp_c": 0.3, "heart_rate_bpm": 2.0, "ambient_temp_c": 0.5, "humidity_pct": 2.0}
AMBIENT_ZERO_NEIGHBOUR_C = 5.0       # open decision: see spec


class PayloadError(ValueError):
    """Bad request -> HTTP 422."""


# =============================================================== A. request
def check_request(p):
    if not isinstance(p, dict):
        raise PayloadError("request must be an object")
    for k in ("timezone", "window_start", "window_end", "interval_minutes", "sensor_data"):
        if k not in p:
            raise PayloadError(f"missing field: {k}")
    for k in ("timezone", "window_start", "window_end"):
        if not isinstance(p[k], str) or not p[k] or len(p[k]) > 128:
            raise PayloadError(f"{k} must be a nonempty string (max 128 characters)")
    for k in ("cattle_id", "breed"):
        v = p.get(k)
        if v is not None and (not isinstance(v, str) or len(v) > 128 or any(ord(c) < 32 for c in v)):
            raise PayloadError(f"{k} must be a single-line string (max 128 characters)")
    try:
        start = pd.Timestamp(p["window_start"]).tz_convert(p["timezone"]).as_unit("ns")
        end = pd.Timestamp(p["window_end"]).tz_convert(p["timezone"]).as_unit("ns")
        if isinstance(p["interval_minutes"], bool):
            raise ValueError("boolean interval")
        interval = float(p["interval_minutes"])
    except (ValueError, TypeError, OverflowError, KeyError, AttributeError) as e:
        raise PayloadError("bad timezone, window or interval") from e
    if not math.isfinite(interval) or not MIN_INTERVAL_MINUTES <= interval <= 30:
        raise PayloadError("interval_minutes must be between 1 second and 30 minutes")
    if pd.isna(start) or pd.isna(end) or start != start.normalize() or end != end.normalize() or end - start != pd.Timedelta(days=DAYS):
        raise PayloadError("window must be exactly 7 x 24 h with local midnight endpoints")
    # Fixed 7x48 matrices require clock time to advance uniformly.
    grid = pd.date_range(start, end, freq="30min", inclusive="left")
    if not grid.tz_localize(None).equals(pd.date_range(start.tz_localize(None), periods=DAYS*SLOTS, freq="30min")):
        raise PayloadError("DST-changing windows are not supported")
    supplied = p.get("activity_codes")
    if supplied is None:
        codes = DEFAULT_ACTIVITY_CODES.copy()
    else:
        if not isinstance(supplied, dict):
            raise PayloadError("activity_codes must be an object")
        codes = {}
        for k, v in supplied.items():
            if isinstance(k, bool) or not re.fullmatch(r"[+-]?\d+", str(k)):
                raise PayloadError("activity codes must be integers")
            try:
                code = int(k)
            except (ValueError, OverflowError) as e:
                raise PayloadError("invalid activity code") from e
            if not -(2**31) <= code < 2**31 or code in codes:
                raise PayloadError("activity codes must be distinct 32-bit integers")
            codes[code] = v
    if not 2 <= len(codes) <= len(ACTIVITY_COLORS):
        raise PayloadError("activity_codes needs 2 to 7 entries")
    if any(not isinstance(v, str) or not v.strip() or len(v) > 40 or any(ord(c) < 32 for c in v) for v in codes.values()) or len(set(codes.values())) != len(codes):
        raise PayloadError("activity names must be unique, nonempty single-line strings (max 40 characters)")
    rows = p["sensor_data"]
    if not isinstance(rows, list) or any(not isinstance(r, dict) for r in rows):
        raise PayloadError("sensor_data must be a list of objects")
    if len(rows) > MAX_READINGS:
        raise PayloadError(f"maximum {MAX_READINGS} readings per request")
    if any(isinstance(v, (dict, list)) for row in rows for v in row.values()):
        raise PayloadError("sensor readings must contain scalar values")
    return start, end, interval, codes


def parse_time(t):
    """A timestamp without a UTC offset is rejected (returns NaT), never assumed to be UTC."""
    try:
        if not isinstance(t, str) or len(t) > 128:
            return pd.NaT
        ts = pd.Timestamp(t)
        return ts.tz_convert("UTC").as_unit("ns") if ts.tzinfo else pd.NaT
    except (ValueError, TypeError, OverflowError, AttributeError):
        return pd.NaT


def parse_rows(p, start, end):
    """Parse, keep start <= t < end, drop exact duplicates, null conflicting duplicates."""
    cols = ["timestamp"] + SIGNALS + ["activity", "gps_available"]
    df = pd.DataFrame(p["sensor_data"]).reindex(columns=cols)
    n_raw = len(df)
    df["timestamp"] = pd.to_datetime(df["timestamp"].map(parse_time), utc=True)
    n_bad_time = int(df["timestamp"].isna().sum())
    df = df.dropna(subset=["timestamp"]).drop_duplicates().set_index("timestamp")
    df.index = df.index.tz_convert(p["timezone"])
    df = df[(df.index >= start) & (df.index < end)].sort_index()
    grouped = df.groupby(level=0)
    conflicts = grouped.nunique().gt(1)
    x = grouped.first().mask(conflicts)
    audit = dict(raw_rows=n_raw, rejected_timestamps=n_bad_time, rows_in_window=len(df),
                 unique_timestamps=len(x), conflicting_timestamps=int(conflicts.any(axis=1).sum()))
    return x, audit


# =============================================================== B. cleaning
def validate_signal(raw, name, gps_ok=None):
    """Null only impossible or confirmed-failed values. Returns (clean, invalid_mask, range_suspect)."""
    x = pd.to_numeric(raw, errors="coerce").astype(float).replace([np.inf, -np.inf], np.nan)
    bad = (raw.notna() & x.isna()) | raw.map(lambda v: isinstance(v, (bool, np.bool_)))                              # text, inf
    if name in ("heart_rate_bpm", "body_temp_c"):
        bad |= x.le(0)                                        # dropout
    # Broad engineering corruption guards, not normal physiological ranges.
    hard = {"body_temp_c": (0, 100), "heart_rate_bpm": (0, 500), "ambient_temp_c": (-100, 100), "humidity_pct": (0, 100)}
    lo_h, hi_h = hard[name]
    bad |= x.lt(lo_h) | x.gt(hi_h)
    if name == "ambient_temp_c" and len(x):
        zero = x.eq(0)
        if gps_ok is not None:
            bad |= zero & gps_ok.eq(False)                    # corroborated by GPS failure
        neighbours = x.mask(zero).rolling("60min", center=True, min_periods=1).median()
        bad |= zero & neighbours.gt(AMBIENT_ZERO_NEIGHBOUR_C) # corroborated by neighbours
    clean = x.mask(bad)
    lo, hi = LIMITS[name]
    return clean, bad, clean.notna() & ~clean.between(lo, hi)


def anomaly_flags(x, name, interval):
    """Flags only, nothing is removed. Local tests never run across an outage."""
    x = x.dropna()
    out = dict(iqr=0, spike=0, hampel=0, flatline=0)
    if x.empty:
        return out
    q1, q3 = x.quantile([.25, .75])
    if len(x) >= 7 and q3 > q1:
        out["iqr"] = int((x.lt(q1 - 3 * (q3 - q1)) | x.gt(q3 + 3 * (q3 - q1))).sum())
    gap = pd.Timedelta(minutes=max(3 * interval, 10))
    segment = x.index.to_series().diff().gt(gap).cumsum()
    T = SPIKE_T[name]
    for _, s in x.groupby(segment):
        prev, nxt = s.shift(1), s.shift(-1)
        out["spike"] += int(((s - prev).abs().gt(T) & (s - nxt).abs().gt(T)
                             & (prev - nxt).abs().lt(T / 2)).sum())
        roll = s.rolling(7, center=True, min_periods=5)
        med = roll.median()
        mad = roll.apply(lambda a: np.median(np.abs(a - np.median(a))), raw=True)
        out["hampel"] += int((s - med).abs().gt(5 * (1.4826 * mad).clip(lower=HAMPEL_FLOOR[name])).sum())
        if name in ("body_temp_c", "heart_rate_bpm"):      # weather is whole degrees: repeats are normal
            out["flatline"] += int(s.rolling(6, min_periods=6).std().lt(1e-9).sum())
    return out


def clean_rows(x, codes, interval):
    flags = {}
    gps = x["gps_available"]
    for col in SIGNALS:
        x[col], bad, suspect = validate_signal(x[col], col, gps)
        flags[col] = dict(invalid_nulled=int(bad.sum()), range_suspect=int(suspect.sum()),
                          **anomaly_flags(x[col], col, interval))
    act = pd.to_numeric(x["activity"], errors="coerce")
    valid_act = act.isin(list(codes)) & ~x["activity"].map(lambda v: isinstance(v, (bool, np.bool_)))
    bad_act = int((x["activity"].notna() & ~valid_act).sum())
    x["activity"] = act.where(valid_act)
    return x, flags, bad_act


# =============================================================== C. 7 x 48 grid
def build_grid(x, codes, start, end):
    """count, median of each vital, activity share and latest activity per (day, half-hour)."""
    grid = pd.date_range(start, end, freq="30min", inclusive="left")
    r = dict(rule="30min", origin=start)
    shape = (DAYS, SLOTS)
    count = x.resample(**r).size().reindex(grid, fill_value=0).to_numpy().reshape(shape)
    med = x[SIGNALS].resample(**r).median().reindex(grid)
    V = {k: med[k].to_numpy(dtype=float).reshape(shape) for k in SIGNALS}
    act = x["activity"]
    states = pd.DataFrame({c: act.eq(c).astype(float).where(act.notna()) for c in codes}, index=x.index)
    S = states.resample(**r).mean().reindex(grid).to_numpy(dtype=float).reshape(DAYS, SLOTS, len(codes))
    last = act.dropna().resample(**r).last().reindex(grid).to_numpy(dtype=float).reshape(shape)
    return count, V, S, last


# =============================================================== D. shared maths
def nanmean(a, axis):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return np.nanmean(a, axis=axis)


def to_hourly(M):
    """(..., 48, ...) on axis 1 -> 24: mean of the half-hours that exist."""
    return nanmean(M.reshape(M.shape[0], HOURS, 2, *M.shape[2:]), axis=2)


def y_axis(values, pad_min, step=0.5):
    v = np.asarray(values, dtype=float)
    v = v[~np.isnan(v)]
    if not v.size:
        return dict(min=0.0, max=1.0)
    pad = max(pad_min, 0.05 * (v.max() - v.min()))
    return dict(min=float(np.floor((v.min() - pad) / step) * step),
                max=float(np.ceil((v.max() + pad) / step) * step))


# =============================================================== E. one function per graph
def calendar(count, interval):
    # Expected schedule anchored at window_start; supports non-divisors of 30.
    edges = np.arange(DAYS * SLOTS + 1) * 30
    cumulative = np.ceil(edges / interval - 1e-10).astype(int)
    expected = np.diff(cumulative).reshape(DAYS, SLOTS)
    status = np.where(count == 0, "missing", np.where(count >= expected, "complete", "partial"))
    return dict(counts=count, expected_per_bucket=int(expected.flat[0]) if np.all(expected == expected.flat[0]) else None, expected_counts=expected,
                completeness=np.minimum(count / expected, 1.0), status=status)


def envelope(M, pad_min):
    """Analyses 2, 3, 4: per half-hour min / mean / max across the days with data."""
    df = pd.DataFrame(M)
    return dict(min=df.min().to_numpy(), mean=df.mean().to_numpy(), max=df.max().to_numpy(),
                n_days=df.count().to_numpy(), y_axis=y_axis(M, pad_min))


def heatmap(M):
    """Analyses 2.2, 3.2."""
    v = M[~np.isnan(M)]
    scale = dict(min=float(np.floor(v.min())), max=float(np.ceil(v.max()))) if v.size else None
    if scale and scale["min"] == scale["max"]:
        scale = dict(min=scale["min"] - 0.5, max=scale["max"] + 0.5)
    return dict(daily_matrix=M, color_scale=scale)


def daily_lines(M, dates, pad_min):
    """Analyses 2.1, 3.1: hourly value per day plus gap records."""
    H = to_hourly(M)
    series, gaps = [], []
    for d, date in enumerate(dates):
        miss = np.isnan(H[d])
        series.append(dict(date=date, values=H[d], missing=miss, valid_half_hours=(~np.isnan(M[d].reshape(HOURS, 2))).sum(axis=1)))
        h = 0
        while h < HOURS:
            if not miss[h]:
                h += 1
                continue
            a = h
            while h < HOURS and miss[h]:
                h += 1
            gaps.append(dict(date=date, first_missing_hour=a, last_missing_hour=h - 1,
                             draw_from_hour=a - 1 if a > 0 else None,
                             draw_to_hour=h if h < HOURS else None))
    return dict(series=series, gap_segments=gaps, y_axis=y_axis(H, pad_min))


def order_of(p):
    """Highest first; equal values (to 9 decimals) keep legend order."""
    return np.argsort(-np.round(p, 9), kind="stable")


def hourly_probabilities(S):
    """Analysis 5.4 (and the base of 5 and 5.5)."""
    Ph = to_hourly(S)                                     # (7, 24, A)
    return Ph, nanmean(Ph, axis=0), (~np.isnan(Ph[:, :, 0])).sum(axis=0)


def top_two(P, n_days, names):
    """Analysis 5."""
    out = []
    for h in range(HOURS):
        item = dict(hour=f"{h:02d}:00", n_days=int(n_days[h]), first=None, second=None)
        if n_days[h]:
            o = order_of(P[h])
            item["first"] = dict(activity=names[o[0]], probability=P[h, o[0]])
            if P[h, o[1]] > 0:
                item["second"] = dict(activity=names[o[1]], probability=P[h, o[1]])
        out.append(item)
    return out


def expected_minutes(S, names):
    """Analysis 5.1."""
    P = nanmean(S, axis=0)                                # (48, A)
    n = (~np.isnan(S[:, :, 0])).sum(axis=0)
    return dict(minutes={a: 30 * P[:, i] for i, a in enumerate(names)},
                unknown_minutes=np.where(n == 0, 30.0, 0.0), n_days=n)


def daily_distribution(em):
    """Analysis 5.2."""
    hours = {a: float(np.nansum(m) / 60) for a, m in em["minutes"].items()}
    unknown = float(em["unknown_minutes"].sum() / 60)
    return dict(hours=hours, unknown_hours=unknown, total_hours=sum(hours.values()) + unknown)


def timeline(S, last, codes):
    """Analysis 5.3: dominant activity per day and half-hour."""
    ids, names = list(codes), list(codes.values())
    dom = np.full((DAYS, SLOTS), None, dtype=object)
    share = np.full((DAYS, SLOTS), np.nan)
    for d in range(DAYS):
        for s in range(SLOTS):
            p = S[d, s]
            if np.isnan(p).any():
                continue
            ties = np.flatnonzero(np.isclose(p, p.max()))
            latest = ids.index(int(last[d, s]))
            pick = latest if latest in ties else ties[0]
            dom[d, s], share[d, s] = names[pick], p[pick]
    return dict(dominant=dom, dominant_share=share)


def daily_probability_lines(Ph, dates, names):
    """Analysis 5.5."""
    series = []
    for d, date in enumerate(dates):
        act, prob = [None] * HOURS, [None] * HOURS
        for h in range(HOURS):
            if not np.isnan(Ph[d, h]).any():
                i = order_of(Ph[d, h])[0]
                act[h], prob[h] = names[i], Ph[d, h, i]
        series.append(dict(date=date, activity=act, probability=prob))
    return dict(series=series)


def forecast(end, hourly, history_mean, provider_history=None, sensor_hourly=None):
    """Analysis 4.1. hourly: 25 values from window_end. None -> 7-day mean fallback."""
    times = [(end + pd.Timedelta(minutes=30 * s)).isoformat() for s in range(SLOTS)]
    keys = ("ambient_temp_c", "humidity_pct")
    ok = hourly is not None and all(
        len(hourly.get(k, [])) == 25 and np.isfinite(np.asarray(hourly[k], dtype=float)).all() for k in keys)
    if not ok:
        out = dict(source="historical_mean_fallback", **{k: history_mean[k] for k in keys})
    else:
        xi = np.arange(SLOTS) / 2
        out = dict(source=hourly.get("source", "weather_provider"),
                   **{k: np.interp(xi, np.arange(25), np.asarray(hourly[k], float)) for k in keys})
        if provider_history is not None:                  # optional bias correction
            diff = sensor_hourly - np.asarray(provider_history, float).reshape(DAYS, HOURS)
            if (~np.isnan(diff)).any():
                out["ambient_temp_c"] = out["ambient_temp_c"] + float(np.nanmean(diff))
        out["humidity_pct"] = np.clip(out["humidity_pct"], 0, 100)
    out["slot_times"] = times
    out["y_axis"] = {k: y_axis(out[k], 1.0, 1.0) for k in keys}
    return out


def quality(audit, flags, count, V, S, x, interval):
    def coverage(M):
        ok = ~np.isnan(M).reshape(-1)
        run = best = 0
        for v in ok:
            run = 0 if v else run + 1
            best = max(best, run)
        return dict(valid_slots=int(ok.sum()), expected_slots=int(ok.size),
                    coverage_pct=round(float(100 * ok.mean()), 2), longest_missing_run_slots=best)
    gaps = x.index.to_series().diff().dt.total_seconds() / 60
    observed = float(gaps.median()) if gaps.notna().any() else None
    warns = []
    if observed and not 0.5 <= observed / interval <= 2:
        warns.append(f"declared interval_minutes={interval:g} but observed about {observed:g}")
    return dict(audit=audit, flags=flags, observed_interval_minutes=observed, warnings=warns,
                coverage={**{k: coverage(V[k]) for k in SIGNALS}, "activity": coverage(S[:, :, 0])},
                empty_buckets=int((count == 0).sum()), total_buckets=int(count.size))


# =============================================================== F. assemble
def clean_json(o):
    """NaN -> null, numpy -> python, 4 decimals."""
    if isinstance(o, dict):
        return {k: clean_json(v) for k, v in o.items()}
    if isinstance(o, np.ndarray):
        return clean_json(o.tolist())
    if isinstance(o, (list, tuple)):
        return [clean_json(v) for v in o]
    if isinstance(o, (bool, np.bool_)):
        return bool(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (float, np.floating)):
        return round(float(o), 4) if np.isfinite(o) else None
    return str(o) if isinstance(o, np.str_) else o


def analyze(payload, forecast_hourly=None, provider_history=None):
    from charts import chart_manifest
    start, end, interval, codes = check_request(payload)
    names = list(codes.values())
    x, audit = parse_rows(payload, start, end)
    x, flags, audit["activity_invalid_code"] = clean_rows(x, codes, interval)
    count, V, S, last = build_grid(x, codes, start, end)
    dates = [(start + pd.Timedelta(days=d)).strftime("%Y-%m-%d") for d in range(DAYS)]

    def vital(k, unit, pad):
        return dict(unit=unit, half_hour={**envelope(V[k], pad), **heatmap(V[k])},
                    hourly_daily_lines=daily_lines(V[k], dates, pad))

    neck, hr = vital("body_temp_c", "°C", 0.5), vital("heart_rate_bpm", "bpm", 2.0)
    env = {"ambient_temp_c": envelope(V["ambient_temp_c"], 1.0), "humidity_pct": envelope(V["humidity_pct"], 2.0)}
    fc = forecast(end, forecast_hourly, {k: env[k]["mean"] for k in env},
                  provider_history, to_hourly(V["ambient_temp_c"]))
    Ph, P, n_hour = hourly_probabilities(S)
    em = expected_minutes(S, names)
    hours = [f"{h:02d}:00" for h in range(HOURS)]
    legend = [dict(code=c, name=n, color=ACTIVITY_COLORS[i]) for i, (c, n) in enumerate(codes.items())]

    out = dict(
        schema_version="2.0", cattle_id=payload.get("cattle_id"), breed=payload.get("breed"),
        meta=dict(timezone=payload["timezone"], window_start=start.isoformat(), window_end=end.isoformat(),
                  days=DAYS, bucket_minutes=30, dates=dates, hour_labels=hours,
                  slot_labels=[f"{s // 2:02d}:{30 * (s % 2):02d}" for s in range(SLOTS)],
                  activity_legend=legend,
                  activity_mapping_source="request" if payload.get("activity_codes") else "provisional_default",
                  style=dict(missing_color=MISSING, day_colors=DAY_COLORS, ramps=RAMPS,
                             band=dict(min="#3b7fb6", mean="#157a5b", max="#b97a2a", fill="#d3ebe2"),
                             forecast=dict(ambient_temp_c="#b97a2a", humidity_pct="#2b5fa8", dash=[6, 4]))),
        quality=quality(audit, flags, count, V, S, x, interval),
        calendar=calendar(count, interval),
        neck_temperature=neck, heart_rate=hr,
        environment=dict(historical=env, forecast=fc),
        activity=dict(
            activities=names,
            hourly_probabilities=dict(hours=hours, n_days=n_hour, data={a: P[:, i] for i, a in enumerate(names)}),
            top_two_hourly=top_two(P, n_hour, names),
            expected_minutes_half_hour=em,
            daily_distribution=daily_distribution(em),
            historical_timeline_half_hour=timeline(S, last, codes),
            daily_probability_lines_hourly=daily_probability_lines(Ph, dates, names)),
        next_24h=dict(basis="same clock time over the previous 7 days; a historical pattern, not a model forecast",
                      slot_times=fc["slot_times"],
                      neck_temperature={k: neck["half_hour"][k] for k in ("min", "mean", "max", "n_days")},
                      heart_rate={k: hr["half_hour"][k] for k in ("min", "mean", "max", "n_days")},
                      activity_minutes=em["minutes"]))
    expected = out["calendar"]["expected_counts"]
    out["quality"]["reading_completeness_pct"] = 100 * np.minimum(count, expected).sum() / expected.sum()
    out["quality"]["arrival_bucket_coverage_pct"] = 100 * (count > 0).mean()
    out["quality"]["fully_complete_bucket_pct"] = 100 * (count >= expected).mean()
    out["quality"]["daily_reading_completeness_pct"] = 100 * np.minimum(count, expected).sum(axis=1) / expected.sum(axis=1)
    out["quality"]["valid_reading_counts"] = {k: int(x[k].notna().sum()) for k in SIGNALS + ["activity"]}
    out["meta"]["sampling_interval_minutes"] = interval
    out["calculation_version"] = "2.1"
    out["environment"]["historical"]["humidity_pct"]["y_axis"] = dict(min=0, max=100)
    out["environment"]["forecast"]["y_axis"]["humidity_pct"] = dict(min=0, max=100)
    out["next_24h"]["activity_unknown_minutes"] = em["unknown_minutes"]
    out["next_24h"]["activity_n_days"] = em["n_days"]
    out["next_24h"]["environment"] = fc
    if not payload.get("activity_codes"):
        out["quality"]["warnings"].append("Activity code mapping is provisional; confirm with device team.")
    out["charts"] = chart_manifest(out)
    return clean_json(out)
