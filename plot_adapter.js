// Turns one charts[] entry plus the response into plain plot data, for any chart library.
const get = (res, path) => path.split(".").reduce((o, k) => o[k], res);
const colorsOf = res => Object.fromEntries(res.meta.activity_legend.map(a => [a.name, a.color]));
const centres = bucketMin => Array.from({ length: 1440 / bucketMin }, (_, i) => (i + 0.5) * bucketMin / 60);
const scale = (v, k) => (v === null ? null : v * k);
const yRange = (res, y) => (y.range_path ? get(res, y.range_path) : { min: y.min, max: y.max });

function toPlot(res, c) {
  if (c.type === "panels") return { id: c.id, type: c.type, title: c.title,
    source: c.source_path ? get(res, c.source_path) : undefined, panels: c.panels.map(p => toPlot(res, p)) };
  const out = { id: c.id, type: c.type, title: c.title, missing: c.missing,
    missingColor: c.missing_color_path ? get(res, c.missing_color_path) : res.meta.style.missing_color };
  if (c.legend_path) out.legend = get(res, c.legend_path);
  if (c.support_path) out.support = get(res, c.support_path);
  if (c.x) { out.x = centres(c.x.bucket_minutes); out.xLabels = get(res, c.x.labels_path); }                       // hours 0..24
  if (c.y && c.y.unit) out.yRange = yRange(res, c.y);
  const col = () => colorsOf(res);
  switch (c.type) {
    case "band_line":
    case "line":
      out.series = c.series.map(s => ({ name: s.name, values: get(res, s.path), color: get(res, s.color_path), width: s.width,
        dash: s.dash_path ? get(res, s.dash_path) : undefined }));
      if (c.fill_between) { out.fillBetween = c.fill_between; out.fillColor = get(res, c.fill_color_path); }
      break;
    case "day_lines": {
      const day = get(res, c.colors_path);
      out.series = get(res, c.series_path).map((s, i) => ({ name: s.date, values: s.values, missing: s.missing, validHalfHours: s.valid_half_hours, color: day[i] }));
      out.gaps = get(res, c.gaps_path);
      break;
    }
    case "heatmap":
      out.rows = res.meta.dates;
      out.cells = get(res, c.value_path);                               // [7][48]
      out.ramp = get(res, c.ramp_path);
      out.range = c.color_scale || get(res, c.color_scale_path) || { min: 0, max: 1 };
      out.missingMask = out.cells.map(row => row.map(v => v === null));
      if (c.cell_text_path) { out.text = get(res, c.cell_text_path);
        out.missingMask = out.text.map(row => row.map(v => v === 0)); }
      break;
    case "categorical_heatmap": {
      const colors = col();
      out.rows = res.meta.dates;
      out.categories = get(res, c.value_path);
      out.shares = get(res, c.tooltip_path);
      out.cells = out.categories.map(r => r.map(v => (v === null ? get(res, c.missing_color_path) : colors[v])));
      break;
    }
    case "top_two_lines": {
      const colors = col(), data = get(res, c.data_path);
      out.series = c.ranks.map(({ field, dash }) => ({
        name: field, dash, activities: data.map(d => d[field]?.activity ?? null),
        values: data.map(d => (d[field] ? d[field].probability * c.value_scale : null)),
        pointColors: data.map(d => (d[field] ? colors[d[field].activity] : null)),
      }));
      break;
    }
    case "stacked_bar": {
      const colors = col(), stacks = get(res, c.stacks_path);
      out.support = res.activity.expected_minutes_half_hour.n_days;
      out.series = get(res, c.stack_order_path).map(n => ({ name: n, values: stacks[n], color: colors[n] }));
      out.series.push({ name: "No data", values: get(res, c.unknown_path), color: get(res, c.missing_color_path) });
      break;
    }
    case "donut": {
      const colors = col();
      out.slices = Object.entries(get(res, c.values_path)).filter(([, v]) => v > 0)
        .map(([name, value]) => ({ name, value, color: colors[name] }));
      const unknown = get(res, c.unknown_path);
      if (unknown > 0) out.slices.push({ name: "No data", value: unknown, color: get(res, c.missing_color_path) });
      break;
    }
    case "multi_line": {
      const colors = col();
      out.series = Object.entries(get(res, c.series_map_path))
        .map(([name, v]) => ({ name, color: colors[name], values: v.map(p => scale(p, c.value_scale)) }));
      break;
    }
    case "small_multiples": {
      const colors = col();
      out.panels = get(res, c.series_path).map(s => ({
        name: s.date, activities: s.activity,
        values: s.probability.map(p => scale(p, c.value_scale)),
        pointColors: s.activity.map(a => (a === null ? null : colors[a])),
      }));
      break;
    }
    default:
      throw new Error("unknown chart type " + c.type);
  }
  return out;
}

if (typeof module !== "undefined") module.exports = { get, toPlot };
