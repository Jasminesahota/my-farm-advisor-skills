"""Render one aligned four-panel field-season dashboard."""

from __future__ import annotations

import textwrap
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.patches import Patch

from .storyline import (
    COOL_NIGHT_C,
    GDD_BASE_C,
    GDD_CAP_C,
    HEAVY_RAIN_MM,
    HOT_DAY_C,
    YearData,
)


COLORS = {
    "ndvi": "#1b9e77",
    "rain": "#2b6cb0",
    "heavy_rain": "#c53030",
    "temp_mean": "#b7791f",
    "temp_band": "#f6ad55",
    "hot": "#c53030",
    "cool": "#63b3ed",
    "gdd": "#6b46c1",
    "grid": "#dddddd",
    "text": "#333333",
}

plt.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "font.size": 9.5,
        "axes.titlesize": 11,
        "axes.labelsize": 9.5,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "savefig.facecolor": "white",
        "legend.frameon": False,
    }
)


def _panel_header(ax, title: str, caption: str) -> None:
    ax.text(
        0.0,
        1.155,
        title,
        transform=ax.transAxes,
        ha="left",
        va="bottom",
        fontsize=11,
        fontweight="bold",
        color=COLORS["text"],
    )
    wrapped = textwrap.fill(caption, width=112)
    ax.text(
        0.0,
        1.012,
        wrapped,
        transform=ax.transAxes,
        ha="left",
        va="bottom",
        fontsize=8.2,
        color="#444444",
        linespacing=1.25,
    )


def _annotate(ax, x, y, text, offset=(0, 14), color="#222222"):
    ax.annotate(
        text,
        xy=(x, y),
        xytext=offset,
        textcoords="offset points",
        ha="center",
        va="bottom" if offset[1] >= 0 else "top",
        fontsize=7.8,
        color=color,
        bbox={
            "boxstyle": "round,pad=0.25",
            "facecolor": "white",
            "edgecolor": "#bbbbbb",
            "alpha": 0.90,
            "linewidth": 0.6,
        },
        arrowprops={"arrowstyle": "-", "color": "#777777", "linewidth": 0.7},
        zorder=6,
    )


def render_dashboard(data: YearData, out_path: str | Path) -> Path:
    out = Path(out_path).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)

    weather = data.weather.copy()
    scenes = data.scenes.copy()
    events = data.events
    ndvi_events = events["ndvi"]

    plt.rcParams["axes.titlesize"] = 11
    fig = plt.figure(figsize=(12.8, 15.4))
    gs = fig.add_gridspec(
        4,
        1,
        height_ratios=[1.12, 0.95, 1.15, 1.0],
        hspace=0.78,
        left=0.085,
        right=0.975,
        top=0.905,
        bottom=0.055,
    )
    axes = [fig.add_subplot(gs[i, 0]) for i in range(4)]
    ax_ndvi, ax_rain, ax_temp, ax_gdd = axes
    xlim = (data.season_start, data.season_end)

    # 1) NDVI
    ax_ndvi.plot(
        scenes["date"],
        scenes["ndvi"],
        color=COLORS["ndvi"],
        linewidth=1.8,
        marker="o",
        markersize=5.8,
        markerfacecolor="white",
        markeredgewidth=1.8,
        label="Sentinel scene mean NDVI",
        zorder=3,
    )
    ax_ndvi.fill_between(
        scenes["date"],
        scenes["ndvi"],
        color=COLORS["ndvi"],
        alpha=0.10,
        zorder=1,
    )
    ax_ndvi.set_ylabel("Mean NDVI")
    upper = max(0.8, float(np.ceil(max(scenes["ndvi"].max() * 1.15, 0.1) * 10) / 10))
    ax_ndvi.set_ylim(0, upper)
    if ndvi_events.get("peak"):
        peak = ndvi_events["peak"]
        _annotate(
            ax_ndvi,
            peak["date"],
            peak["ndvi"],
            f"peak {peak['ndvi']:.3f}\n{peak['date']:%b %-d}",
            offset=(0, 12),
            color=COLORS["ndvi"],
        )
    if ndvi_events.get("dip"):
        dip = ndvi_events["dip"]
        offset = (0, -30) if dip["to_date"] > data.season_start + pd.Timedelta(days=120) else (0, -28)
        _annotate(
            ax_ndvi,
            dip["to_date"],
            dip["to_ndvi"],
            f"drop {dip['delta']:.3f}\n{ dip['to_date']:%b %-d}",
            offset=offset,
            color="#a33a3a",
        )
    ax_ndvi.legend(loc="upper left", fontsize=8.2, handlelength=1.8)

    # 2) Precipitation
    rainy = weather["PRECTOTCORR"].ge(HEAVY_RAIN_MM).fillna(False)
    ax_rain.bar(
        weather["date"],
        weather["PRECTOTCORR"].fillna(0.0),
        width=1.15,
        color=np.where(rainy, COLORS["heavy_rain"], COLORS["rain"]),
        linewidth=0,
        label="Daily precipitation",
        zorder=2,
    )
    ax_rain.axhline(
        HEAVY_RAIN_MM,
        color=COLORS["heavy_rain"],
        linestyle="--",
        linewidth=0.9,
        alpha=0.8,
        zorder=1,
    )
    ax_rain.text(
        0.995,
        HEAVY_RAIN_MM,
        f"heavy-rain threshold {HEAVY_RAIN_MM:.0f} mm",
        transform=ax_rain.get_yaxis_transform(),
        ha="right",
        va="bottom",
        fontsize=7.5,
        color="#8a2b2b",
    )
    ax_rain.set_ylabel("Precipitation (mm/day)")
    rain_max = float(weather["PRECTOTCORR"].fillna(0.0).max())
    ax_rain.set_ylim(0, max(rain_max * 1.25, HEAVY_RAIN_MM * 1.3))
    if events.get("top_rain"):
        top = events["top_rain"]
        _annotate(
            ax_rain,
            top["date"],
            top["mm"],
            f"{top['mm']:.1f} mm\n{top['date']:%b %-d}",
            offset=(0, 10),
            color=COLORS["heavy_rain"],
        )
    ax_rain.legend(
        handles=[
            Patch(facecolor=COLORS["rain"], label="Daily precipitation"),
            Patch(facecolor=COLORS["heavy_rain"], label=f"Heavy rain >= {HEAVY_RAIN_MM:.0f} mm"),
        ],
        loc="upper left",
        fontsize=8.2,
    )

    # 3) Temperature / extremes
    ax_temp.fill_between(
        weather["date"],
        weather["T2M_MIN"],
        weather["T2M_MAX"],
        color=COLORS["temp_band"],
        alpha=0.30,
        label="Daily min-max range",
        zorder=1,
    )
    ax_temp.plot(
        weather["date"],
        weather["T2M"],
        color=COLORS["temp_mean"],
        linewidth=1.5,
        label="Daily mean temperature",
        zorder=3,
    )
    hot_mask = weather["T2M_MAX"].ge(HOT_DAY_C).fillna(False)
    if hot_mask.any():
        ax_temp.scatter(
            weather.loc[hot_mask, "date"],
            weather.loc[hot_mask, "T2M_MAX"],
            s=15,
            color=COLORS["hot"],
            edgecolor="white",
            linewidth=0.35,
            zorder=4,
            label=f"Hot day >= {HOT_DAY_C:.0f}°C",
        )
    for run in events.get("cool_periods", []):
        ax_temp.axvspan(run["start"], run["end"], color=COLORS["cool"], alpha=0.18, zorder=0)
    ax_temp.axhline(
        HOT_DAY_C,
        color=COLORS["hot"],
        linestyle="--",
        linewidth=0.9,
        alpha=0.75,
        zorder=1,
    )
    ax_temp.axhline(
        COOL_NIGHT_C,
        color="#2b6cb0",
        linestyle="--",
        linewidth=0.9,
        alpha=0.75,
        zorder=1,
    )
    ax_temp.text(
        0.995,
        HOT_DAY_C,
        f"{HOT_DAY_C:.0f}°C",
        transform=ax_temp.get_yaxis_transform(),
        ha="right",
        va="bottom",
        fontsize=7.5,
        color="#8a2b2b",
    )
    ax_temp.text(
        0.995,
        COOL_NIGHT_C,
        f"{COOL_NIGHT_C:.0f}°C",
        transform=ax_temp.get_yaxis_transform(),
        ha="right",
        va="bottom",
        fontsize=7.5,
        color="#2b6cb0",
    )
    ax_temp.set_ylabel("Temperature (°C)")
    t_min = float(np.nanmin(weather["T2M_MIN"]))
    t_max = float(np.nanmax(weather["T2M_MAX"]))
    pad = max(3.0, (t_max - t_min) * 0.10)
    ax_temp.set_ylim(t_min - pad, t_max + pad * 1.35)
    if events.get("hottest"):
        hottest = events["hottest"]
        _annotate(
            ax_temp,
            hottest["date"],
            hottest["tmax_c"],
            f"hottest {hottest['tmax_c']:.1f}°C\n{hottest['date']:%b %-d}",
            offset=(0, 10),
            color=COLORS["hot"],
        )
    if events.get("longest_cool"):
        cool = events["longest_cool"]
        mid = cool["start"] + (cool["end"] - cool["start"]) / 2
        low = cool["min_temp_c"]
        _annotate(
            ax_temp,
            mid,
            low,
            f"longest cool\n{cool['days']} d, min {low:.1f}°C",
            offset=(0, -30),
            color="#2b6cb0",
        )
    ax_temp.legend(
        handles=[
            Patch(facecolor=COLORS["temp_band"], alpha=0.45, label="Daily min-max range"),
            plt.Line2D([], [], color=COLORS["temp_mean"], linewidth=1.5, label="Daily mean"),
            plt.Line2D([], [], marker="o", color="none", markerfacecolor=COLORS["hot"],
                       markeredgecolor="white", markersize=4, label=f"Hot day >= {HOT_DAY_C:.0f}°C"),
            Patch(facecolor=COLORS["cool"], alpha=0.35, label="Cool period (min <= 10°C)"),
        ],
        loc="upper left",
        fontsize=7.8,
        ncol=2,
    )

    # 4) Cumulative GDD
    ax_gdd.plot(
        weather["date"],
        weather["cumulative_gdd"],
        color=COLORS["gdd"],
        linewidth=2.0,
        label="Cumulative GDD",
        zorder=3,
    )
    ax_gdd.fill_between(
        weather["date"],
        weather["cumulative_gdd"],
        color=COLORS["gdd"],
        alpha=0.12,
        zorder=1,
    )
    ax_gdd.set_ylabel("Cumulative GDD (°C·day)")
    gdd_max = float(weather["cumulative_gdd"].max())
    ax_gdd.set_ylim(0, max(gdd_max * 1.15, 100))
    if len(weather):
        last = weather.iloc[-1]
        _annotate(
            ax_gdd,
            last["date"],
            last["cumulative_gdd"],
            f"{last['cumulative_gdd']:.0f} °C·day",
            offset=(-28, 8),
            color=COLORS["gdd"],
        )
    ax_gdd.text(
        0.01,
        0.96,
        f"base {GDD_BASE_C:.0f}°C · cap {GDD_CAP_C:.0f}°C · units °C·day",
        transform=ax_gdd.transAxes,
        ha="left",
        va="top",
        fontsize=7.8,
        color="#555555",
    )
    ax_gdd.legend(loc="upper left", bbox_to_anchor=(0.0, 0.88), fontsize=8.2)

    headers = [
        ("1 · NDVI", data.captions["ndvi"]),
        ("2 · Precipitation", data.captions["precipitation"]),
        ("3 · Temperature / extremes", data.captions["temperature"]),
        ("4 · Cumulative GDD", data.captions["gdd"]),
    ]
    for ax, (title, caption) in zip(axes, headers):
        _panel_header(ax, title, caption)
        ax.set_xlim(xlim)
        ax.xaxis.set_major_locator(mdates.MonthLocator())
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
        ax.grid(axis="y", color=COLORS["grid"], linewidth=0.65, alpha=0.85)
        ax.set_axisbelow(True)
        ax.tick_params(axis="x", labelsize=8.5)
        ax.tick_params(axis="y", labelsize=8.5)

    for ax in axes[:-1]:
        ax.tick_params(axis="x", labelbottom=False)

    fig.suptitle(
        f"{data.field_id} · {data.year} · {data.crop_name} — field-season storyline",
        fontsize=15.5,
        fontweight="bold",
        y=0.988,
        color="#1a202c",
    )
    fig.text(
        0.5,
        0.967,
        f"Growing season {data.season_start:%b %-d}–{data.season_end:%b %-d}, {data.year}  |  "
        "Sentinel-2 scene NDVI · NASA POWER daily weather · CDL dominant crop",
        ha="center",
        va="top",
        fontsize=9.2,
        color="#4a5568",
    )
    fig.text(
        0.5,
        0.018,
        f"CDL dominant crop: {data.crop_name} "
        f"({data.crop_pct:.1f}% of pixels, {data.year})  ·  "
        "Event labels are descriptive flags, not causal diagnoses.",
        ha="center",
        va="bottom",
        fontsize=8.2,
        color="#555555",
    )

    fig.savefig(out, dpi=170, bbox_inches="tight")
    plt.close(fig)
    return out
