"""Draws the 15 graphs using ONLY the API response (meta, charts and the data paths they name)."""
import io
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.colors import LinearSegmentedColormap, ListedColormap
from matplotlib.patches import Patch, Rectangle
from matplotlib.lines import Line2D


def get(r, path):
    for part in path.split("."):
        r = r[part]
    return r


def arr(v):
    return np.array([np.nan if i is None else i for i in v], dtype=float)


def centres(n):
    return (np.arange(n) + 0.5) * 24 / n


def x_axis(ax, spec, label=True):
    ax.set_xlim(0, 24)
    ax.set_xticks(range(0, 25, spec["tick_every_hours"]))
    ax.set_xticklabels([f"{h:02d}:00" for h in range(0, 25, spec["tick_every_hours"])], fontsize=7)
    if label:
        ax.set_xlabel(spec["title"], fontsize=8)


def y_range(r, y):
    rng = get(r, y["range_path"]) if "range_path" in y else y
    return rng["min"], rng["max"]


def y_axis(ax, r, y):
    ax.set_ylim(*y_range(r, y))
    ax.set_ylabel(f'{y["title"]} ({y["unit"]})', fontsize=8)
    ax.tick_params(labelsize=7)
    ax.grid(alpha=.2)


def activity_colors(r):
    return {a["name"]: a["color"] for a in r["meta"]["activity_legend"]}


def activity_legend(ax, r, extra=()):
    h = [Patch(color=c, label=n) for n, c in activity_colors(r).items()] + list(extra)
    ax.legend(handles=h, loc="lower center", bbox_to_anchor=(.5, 1.0), ncol=min(6, len(h)), fontsize=6.5, frameon=False)


def red_cells(ax, mask, color):
    for d, s in zip(*np.nonzero(mask)):
        ax.add_patch(Rectangle((s / 2, d), .5, 1, fc=color, ec="#ffffff", hatch="////", lw=0))


def date_axis(ax, r):
    ax.set_ylim(7, 0)
    ax.set_yticks(np.arange(7) + .5)
    ax.set_yticklabels(r["meta"]["dates"], fontsize=7)


def draw_heatmap(r, c, fig):
    ax = fig.subplots()
    M = np.array([arr(row) for row in get(r, c["value_path"])])
    scale = c.get("color_scale") or get(r, c["color_scale_path"]) or dict(min=0, max=1)
    ramp = LinearSegmentedColormap.from_list("r", get(r, c["ramp_path"]))
    im = ax.pcolormesh(np.arange(49) / 2, np.arange(8), np.ma.masked_invalid(M), cmap=ramp,
                       vmin=scale["min"], vmax=scale["max"])
    miss = get(r, c["missing_color_path"])
    if c["key"] == "calendar":
        counts = np.array(get(r, c["cell_text_path"]))
        red_cells(ax, counts == 0, miss)
        for (d, s), n in np.ndenumerate(counts):
            ax.text(s / 2 + .25, d + .5, n, ha="center", va="center", fontsize=3.8,
                    color="white" if M[d, s] > .5 or n == 0 else "black")
    else:
        red_cells(ax, np.isnan(M), miss)
    date_axis(ax, r)
    x_axis(ax, c["x"])
    fig.colorbar(im, ax=ax, pad=.01).set_label(c.get("colorbar_unit", "completeness (0-1)"), fontsize=7)


def draw_band(r, c, ax):
    ys = {s["name"]: arr(get(r, s["path"])) for s in c["series"]}
    x = centres(48)
    for s in c["series"]:
        ax.plot(x, ys[s["name"]], color=get(r, s["color_path"]), lw=s["width"], label=s["name"],
                marker=".", ms=2.5)
    ax.fill_between(x, ys["Min"], ys["Max"], color=get(r, c["fill_color_path"]), zorder=0)
    for i in np.nonzero(np.array(get(r, c["support_path"])) == 0)[0]:
        ax.axvspan(i / 2, i / 2 + .5, color=r["meta"]["style"]["missing_color"], alpha=.25, lw=0)
    y_axis(ax, r, c["y"])
    x_axis(ax, c["x"])
    ax.legend(fontsize=7, ncol=3, frameon=False, loc="upper left")


def draw_day_lines(r, c, fig):
    ax, strip = fig.subplots(2, 1, height_ratios=[4, 1], sharex=True)
    cols, red = get(r, c["colors_path"]), r["meta"]["style"]["missing_color"]
    series = get(r, c["series_path"])
    x = centres(24)
    for i, s in enumerate(series):
        ax.plot(x, arr(s["values"]), color=cols[i], lw=1.2, marker="o", ms=2.5, label=s["date"][5:])
    dates = [s["date"] for s in series]
    for g in get(r, c["gaps_path"]):
        d = dates.index(g["date"])
        strip.add_patch(Rectangle((g["first_missing_hour"], d),
                                  g["last_missing_hour"] - g["first_missing_hour"] + 1, .8, color=red))
    y_axis(ax, r, c["y"])
    ax.legend(ncol=7, fontsize=6.5, frameon=False, loc="lower center", bbox_to_anchor=(.5, 1))
    date_axis(strip, r)
    strip.tick_params(labelsize=5.5)
    x_axis(strip, c["x"])


def draw_line(r, c, ax):
    for s in c["series"]:
        ax.plot(centres(48), arr(get(r, s["path"])), color=get(r, s["color_path"]),
                dashes=get(r, s["dash_path"]), lw=1.8)
    y_axis(ax, r, c["y"])
    x_axis(ax, c["x"])
    if all(v is None for v in get(r, c["series"][0]["path"])):
        ax.text(.5,.5,"No data available",transform=ax.transAxes,ha="center",color="#a22")


def segments(ax, x, y, names, colors, dash=(), lw=1.8):
    """Each segment takes its starting point's colour; markers keep isolated points visible."""
    style = (0, tuple(dash)) if dash else "-"
    for i, v in enumerate(y):
        if np.isnan(v):
            continue
        ax.plot(x[i], v, "o", ms=2.8, color=colors[names[i]])
        if i + 1 < len(y) and not np.isnan(y[i + 1]):
            ax.plot(x[i:i + 2], y[i:i + 2], color=colors[names[i]], lw=lw, ls=style)


def draw_top_two(r, c, fig):
    ax = fig.subplots()
    data, col = get(r, c["data_path"]), activity_colors(r)
    for rank in c["ranks"]:
        f = rank["field"]
        y = np.array([d[f]["probability"] * c["value_scale"] if d[f] else np.nan for d in data])
        segments(ax, centres(24), y, [d[f]["activity"] if d[f] else None for d in data], col, rank["dash"])
    y_axis(ax, r, c["y"])
    x_axis(ax, c["x"])
    activity_legend(ax, r, [Line2D([], [], color="k", label="solid = 1st"),
                            Line2D([], [], color="k", ls="--", label="dashed = 2nd")])


def draw_stacked(r, c, fig):
    ax = fig.subplots()
    col, stacks = activity_colors(r), get(r, c["stacks_path"])
    base = np.zeros(48)
    for name in get(r, c["stack_order_path"]):
        v = np.nan_to_num(arr(stacks[name]))
        ax.bar(centres(48), v, .48, bottom=base, color=col[name])
        base += v
    miss = get(r, c["missing_color_path"])
    ax.bar(centres(48), arr(get(r, c["unknown_path"])), .48, bottom=base, color=miss, hatch="////")
    y_axis(ax, r, c["y"])
    x_axis(ax, c["x"])
    activity_legend(ax, r, [Patch(color=miss, label="No data")])


def draw_donut(r, c, fig):
    ax = fig.subplots()
    hours, col = get(r, c["values_path"]), activity_colors(r)
    items = [(n, v, col[n]) for n, v in hours.items() if v > 0]
    unknown = get(r, c["unknown_path"])
    if unknown > 0:
        items.append(("No data", unknown, get(r, c["missing_color_path"])))
    if items:
        w, _ = ax.pie([i[1] for i in items], colors=[i[2] for i in items], startangle=90,
                      counterclock=False, wedgeprops=dict(width=.4, ec="white"))
        ax.legend(w, [f"{n}: {v:.2f} h ({v / 24:.1%})" for n, v, _ in items], loc="center left",
                  bbox_to_anchor=(1, .5), fontsize=8, frameon=False)
    ax.text(0, 0, c["center_text"], ha="center", va="center", fontsize=14)


def draw_timeline(r, c, fig):
    ax = fig.subplots()
    names = [a["name"] for a in r["meta"]["activity_legend"]]
    dom = get(r, c["value_path"])
    M = np.array([[names.index(v) if v else np.nan for v in row] for row in dom])
    ax.pcolormesh(np.arange(49) / 2, np.arange(8), np.ma.masked_invalid(M),
                  cmap=ListedColormap(list(activity_colors(r).values())), vmin=-.5, vmax=len(names) - .5)
    miss = get(r, c["missing_color_path"])
    red_cells(ax, np.isnan(M), miss)
    date_axis(ax, r)
    x_axis(ax, c["x"])
    activity_legend(ax, r, [Patch(color=miss, label="Missing")])


def draw_multi(r, c, fig):
    ax = fig.subplots()
    col = activity_colors(r)
    for name, v in get(r, c["series_map_path"]).items():
        ax.plot(centres(24), arr(v) * c["value_scale"], color=col[name], marker="o", ms=2.5, lw=1.3)
    y_axis(ax, r, c["y"])
    x_axis(ax, c["x"])
    activity_legend(ax, r)


def draw_small(r, c, fig):
    axes = fig.subplots(7, 1, sharex=True)
    col, red = activity_colors(r), get(r, c["missing_color_path"])
    for ax, s in zip(axes, get(r, c["series_path"])):
        y = arr(s["probability"]) * c["value_scale"]
        segments(ax, centres(24), y, s["activity"], col, lw=1.4)
        miss = np.isnan(y)
        ax.plot(centres(24)[miss], np.zeros(miss.sum()), "o", color=red, ms=3, clip_on=False)
        ax.set_ylim(*y_range(r, c["y"]))
        ax.set_yticks([0, 50, 100])
        ax.tick_params(labelsize=6)
        ax.set_ylabel(s["date"][5:], fontsize=7)
        ax.grid(alpha=.2)
    activity_legend(axes[0], r)
    fig.supylabel(f'{c["y"]["title"]} (%)', fontsize=8)
    x_axis(axes[-1], c["x"])


def figure(r, c, size=(10, 4.2)):
    fig = plt.figure(figsize=(size[0], 8 if c["type"] == "small_multiples" else size[1]),
                     layout=None if c["type"] == "small_multiples" else "constrained")
    if c["type"] == "small_multiples":
        fig.subplots_adjust(left=.12, right=.97, bottom=.09, top=.86, hspace=.35)
    t = c["type"]
    if t == "panels":
        for p, ax in zip(c["panels"], fig.subplots(len(c["panels"]), 1)):
            (draw_band if p["type"] == "band_line" else draw_line)(r, p, ax)
    elif t == "band_line":
        draw_band(r, c, fig.subplots())
    else:
        {"heatmap": draw_heatmap, "day_lines": draw_day_lines, "top_two_lines": draw_top_two,
         "stacked_bar": draw_stacked, "donut": draw_donut, "categorical_heatmap": draw_timeline,
         "multi_line": draw_multi, "small_multiples": draw_small}[t](r, c, fig)
    title = f'Analysis {c["id"]}: {c["title"]}'
    if c.get("source_path"):
        title += f'  [source: {get(r, c["source_path"])}]'
    fig.suptitle(title, fontsize=10)
    return fig


def render_pdf(r):
    buf = io.BytesIO()
    with PdfPages(buf) as pdf:
        fig = plt.figure(figsize=(10, 6))
        q = r["quality"]
        lines = [f'Cattle 7-day analysis: {r.get("cattle_id") or "-"}  ({r.get("breed") or "-"})',
                 f'{r["meta"]["dates"][0]} to {r["meta"]["dates"][-1]}  ({r["meta"]["timezone"]})', "",
                 *[f'{k}: {v["coverage_pct"]}% of half-hours have data' for k, v in q["coverage"].items()],
                 f'Forecast source: {r["environment"]["forecast"]["source"]}',
                 f'Activity mapping: {r["meta"]["activity_mapping_source"]}', *q["warnings"], "",
                 "Observed frequencies and ranges from 7 days. Not a veterinary diagnosis or a calibrated forecast."]
        fig.text(.06, .94, "\n".join(lines), va="top", fontsize=11, linespacing=1.6)
        pdf.savefig(fig)
        plt.close(fig)
        for c in r["charts"]:
            fig = figure(r, c, (10, 6))
            pdf.savefig(fig)
            plt.close(fig)
    return buf.getvalue()
