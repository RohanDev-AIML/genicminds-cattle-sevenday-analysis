"""Self-describing plot instructions: one entry per graph. Every *path is a location in the response."""


def X(title, labels, bucket_min):
    return dict(title=title, labels_path=labels, range_hours=[0, 24], bucket_minutes=bucket_min,
                point_position="bucket centre", tick_every_hours=2)


def Y(title, unit, lo=None, hi=None, path=None):
    d = dict(title=title, unit=unit)
    d.update(dict(range_path=path) if path else dict(min=lo, max=hi))
    return d


def chart_manifest(r):
    half = X("Local time (30-minute buckets)", "meta.slot_labels", 30)
    hour = X("Local time (1-hour buckets)", "meta.hour_labels", 60)
    days = dict(title="Date", labels_path="meta.dates", order="first date at top")
    red = "meta.style.missing_color"

    def band(path):
        return [dict(name=n.title(), path=f"{path}.{n}", color_path=f"meta.style.band.{n}",
                     width=2.5 if n == "mean" else 1.5) for n in ("min", "mean", "max")]

    def env(cid, key, title, path, ylab, unit):
        return dict(id=cid, key=key, title=title, type="band_line", x=half,
                    y=Y(ylab, unit, path=f"{path}.y_axis"), series=band(path),
                    fill_between=["Min", "Max"], fill_color_path="meta.style.band.fill",
                    support_path=f"{path}.n_days", missing="null = break the line and shade the slot red")

    def lines(cid, key, title, root, ylab, unit):
        return dict(id=cid, key=key, title=title, type="day_lines", x=hour,
                    y=Y(ylab, unit, path=f"{root}.y_axis"), series_path=f"{root}.series", value_field="values",
                    series_name_field="date", colors_path="meta.style.day_colors",
                    gaps_path=f"{root}.gap_segments",
                    missing="red strip under the plot (one row per date); break lines across gaps; draw point markers")

    def heat(cid, key, title, root, signal, unit):
        return dict(id=cid, key=key, title=title, type="heatmap", x=half, y=days,
                    value_path=f"{root}.daily_matrix", color_scale_path=f"{root}.color_scale",
                    ramp_path=f"meta.style.ramps.{signal}", colorbar_unit=unit,
                    missing="null = red cell with hatch", missing_color_path=red)

    n, h, e = "neck_temperature", "heart_rate", "environment.historical"
    a = "activity"
    return [
        dict(id="1", key="calendar", title="Seven-day completeness calendar", type="heatmap", x=half, y=days,
             value_path="calendar.completeness", color_scale=dict(min=0, max=1),
             ramp_path="meta.style.ramps.calendar", cell_text_path="calendar.counts",
             missing="count 0 = red cell", missing_color_path=red),
        env("2", "neck_envelope", "Neck temperature envelope", f"{n}.half_hour", "Neck surface temperature", "°C"),
        lines("2.1", "neck_lines", "Neck temperature, seven days", f"{n}.hourly_daily_lines", "Neck surface temperature", "°C"),
        heat("2.2", "neck_heatmap", "Neck temperature heatmap", f"{n}.half_hour", "body_temp_c", "°C"),
        env("3", "hr_envelope", "Heart-rate envelope", f"{h}.half_hour", "Heart rate", "bpm"),
        lines("3.1", "hr_lines", "Heart rate, seven days", f"{h}.hourly_daily_lines", "Heart rate", "bpm"),
        heat("3.2", "hr_heatmap", "Heart-rate heatmap", f"{h}.half_hour", "heart_rate_bpm", "bpm"),
        dict(id="4", key="environment_history", title="Ambient temperature and humidity, 7-day envelope",
             type="panels", panels=[
                 env("4a", "ambient", "Ambient temperature", f"{e}.ambient_temp_c", "Ambient", "°C"),
                 env("4b", "humidity", "Relative humidity", f"{e}.humidity_pct", "Humidity", "%")]),
        dict(id="4.1", key="environment_forecast", title="Next 24 hours: weather", type="panels",
             source_path="environment.forecast.source", panels=[
                 dict(id=f"4.1{p}", title=t, type="line", x=half,
                      y=Y(t, u, path=f"environment.forecast.y_axis.{k}"),
                      series=[dict(name=t, path=f"environment.forecast.{k}",
                                   color_path=f"meta.style.forecast.{k}", dash_path="meta.style.forecast.dash")])
                 for p, k, t, u in (("a", "ambient_temp_c", "Ambient", "°C"), ("b", "humidity_pct", "Humidity", "%"))]),
        dict(id="5", key="top_two", title="Top-two activity probabilities", type="top_two_lines", x=hour,
             y=Y("Observed probability", "%", 0, 100), value_scale=100, data_path=f"{a}.top_two_hourly",
             ranks=[dict(field="first", dash=[]), dict(field="second", dash=[5, 3])],
             color_by="activity name -> meta.activity_legend color; segment takes its starting point colour",
             missing="null rank = break the line", legend_path="meta.activity_legend"),
        dict(id="5.1", key="expected_minutes", title="Expected minutes per half-hour", type="stacked_bar", x=half,
             y=Y("Expected minutes per bucket", "min", 0, 30), stacks_path=f"{a}.expected_minutes_half_hour.minutes",
             stack_order_path=f"{a}.activities", unknown_path=f"{a}.expected_minutes_half_hour.unknown_minutes",
             legend_path="meta.activity_legend", missing_color_path=red),
        dict(id="5.2", key="daily_distribution", title="Expected daily activity distribution", type="donut",
             values_path=f"{a}.daily_distribution.hours", unknown_path=f"{a}.daily_distribution.unknown_hours",
             unit="h", center_text="24 h", start_angle="12 o'clock, clockwise", label="name: hours (percent of 24)",
             legend_path="meta.activity_legend", missing_color_path=red),
        dict(id="5.3", key="activity_timeline", title="Seven-day activity timeline", type="categorical_heatmap",
             x=half, y=days, value_path=f"{a}.historical_timeline_half_hour.dominant",
             tooltip_path=f"{a}.historical_timeline_half_hour.dominant_share",
             legend_path="meta.activity_legend", missing="null = red cell with hatch", missing_color_path=red),
        dict(id="5.4", key="all_activity_lines", title="All-activity probability", type="multi_line", x=hour,
             y=Y("Probability", "%", 0, 100), value_scale=100, series_map_path=f"{a}.hourly_probabilities.data",
             legend_path="meta.activity_legend", support_path=f"{a}.hourly_probabilities.n_days",
             missing="null = break the line"),
        dict(id="5.5", key="daily_activity_lines", title="Seven-day dominant-activity probability",
             type="small_multiples", x=hour, y=Y("Dominant-activity probability", "%", 0, 100), value_scale=100,
             series_path=f"{a}.daily_probability_lines_hourly.series", rows="one panel per date",
             color_by="series.activity[h] -> meta.activity_legend color",
             legend_path="meta.activity_legend", missing="null = red dot on the baseline", missing_color_path=red),
    ]
