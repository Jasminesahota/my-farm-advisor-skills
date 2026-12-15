"""Static matplotlib figures for field-level EDA."""

from __future__ import annotations

from typing import Any

import matplotlib

matplotlib.use("Agg")

import contextily as cx
import geopandas as gpd
import matplotlib.dates as mdates
import matplotlib.patheffects as pe
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.patches import Patch, Rectangle
from matplotlib.transforms import Bbox


GROWER_PALETTE = [
    "#0072B2",
    "#D55E00",
    "#009E73",
    "#CC79A7",
    "#E69F00",
    "#56B4E9",
    "#F0E442",
    "#000000",
]
CROP_COLORS = {
    "Corn": "#E6AB02",
    "Soybeans": "#1B9E77",
    "Winter Wheat": "#D95F02",
    "Alfalfa": "#7570B3",
    "Grass/Pasture": "#66A61E",
    "Forest": "#4D4D4D",
    "Fallow/Idle": "#BDBDBD",
}
YEAR_COLORS = ["#1b9e77", "#d95f02", "#7570b3", "#e7298a", "#66a61e"]

plt.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "font.size": 10,
        "axes.titlesize": 12,
        "axes.labelsize": 10,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "savefig.dpi": 170,
        "savefig.facecolor": "white",
        "legend.frameon": False,
    }
)


def grower_palette(order: list[str]) -> dict[str, str]:
    return {slug: GROWER_PALETTE[i % len(GROWER_PALETTE)] for i, slug in enumerate(order)}


def _lighten(hex_color: str, amount: float = 0.72) -> tuple[float, float, float]:
    rgb = matplotlib.colors.to_rgb(hex_color)
    return tuple(c + (1.0 - c) * amount for c in rgb)


def _text_color_for_bg(color: str) -> str:
    rgb = matplotlib.colors.to_rgb(color)
    luminance = 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]
    return "#111111" if luminance > 0.52 else "white"


def plot_boundary_v1(
    geometry: pd.DataFrame,
    labels: dict[str, str],
    out_path,
) -> None:
    order = sorted(
        geometry["grower_slug"].unique(),
        key=lambda s: labels.get(s, s),
    )
    colors = grower_palette(order)
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 5.4))
    specs = [
        ("area_acres", "Field area (acres)", "Field acreage by grower"),
        (
            "compactness",
            "Compactness (4πA / P²)",
            "Field compactness by grower",
        ),
    ]
    rng = np.random.default_rng(42)
    for ax, (metric, ylabel, title) in zip(axes, specs):
        data = [
            pd.to_numeric(
                geometry.loc[geometry["grower_slug"] == slug, metric],
                errors="coerce",
            )
            .dropna()
            .to_numpy()
            for slug in order
        ]
        positions = np.arange(len(order))
        bp = ax.boxplot(
            data,
            positions=positions,
            widths=0.52,
            patch_artist=True,
            showfliers=False,
            medianprops={"color": "#222222", "linewidth": 2.0},
            whiskerprops={"color": "#555555"},
            capprops={"color": "#555555"},
            boxprops={"edgecolor": "#555555", "linewidth": 1.0},
        )
        for patch, slug in zip(bp["boxes"], order):
            patch.set_facecolor(_lighten(colors[slug], 0.72))
        for i, (slug, vals) in enumerate(zip(order, data)):
            jitter = rng.uniform(-0.12, 0.12, size=len(vals))
            ax.scatter(
                np.full(len(vals), i) + jitter,
                vals,
                s=46,
                color=colors[slug],
                edgecolor="#222222",
                linewidth=0.7,
                alpha=0.9,
                zorder=3,
            )
            if len(vals):
                ax.text(
                    i,
                    1.02,
                    f"n={len(vals)}\nmed={np.median(vals):.2f}"
                    if metric == "compactness"
                    else f"n={len(vals)}\nmed={np.median(vals):.0f}",
                    transform=ax.get_xaxis_transform(),
                    ha="center",
                    va="bottom",
                    fontsize=8.5,
                    color="#333333",
                )
        ax.set_xticks(positions)
        ax.set_xticklabels([labels.get(s, s) for s in order])
        ax.set_ylabel(ylabel)
        ax.set_title(title, pad=28)
        ax.grid(axis="y", color="#dddddd", linewidth=0.7, alpha=0.8)
        ax.set_axisbelow(True)
    axes[1].axhline(1.0, color="#777777", linestyle=":", linewidth=1.0)
    axes[1].text(
        0.99,
        1.0,
        " circle = 1.0",
        transform=axes[1].get_yaxis_transform(),
        va="bottom",
        ha="right",
        fontsize=8,
        color="#555555",
    )
    axes[1].axhline(np.pi / 4.0, color="#777777", linestyle="--", linewidth=1.0)
    axes[1].text(
        0.99,
        np.pi / 4.0,
        " square ≈ 0.785",
        transform=axes[1].get_yaxis_transform(),
        va="bottom",
        ha="right",
        fontsize=8,
        color="#555555",
    )
    fig.suptitle(
        "Field shape by grower: acreage distribution and compactness",
        fontsize=14,
        fontweight="bold",
        y=0.99,
    )
    fig.text(
        0.5,
        0.015,
        "Boxes = median and IQR; points = individual fields (n=10 per grower). "
        "Geometry computed in equal-area EPSG:5070.",
        ha="center",
        fontsize=8.5,
        color="#555555",
    )
    fig.tight_layout(rect=(0, 0.04, 1, 0.94))
    fig.savefig(out_path, bbox_inches="tight")
    plt.close(fig)


def plot_boundary_v2(
    geometry: pd.DataFrame,
    labels: dict[str, str],
    out_path,
) -> None:
    order = sorted(
        geometry["grower_slug"].unique(),
        key=lambda s: labels.get(s, s),
    )
    colors = grower_palette(order)
    fig, ax = plt.subplots(figsize=(10.0, 6.2))
    for slug in order:
        grp = geometry[geometry["grower_slug"] == slug]
        ax.scatter(
            grp["area_acres"],
            grp["compactness"],
            s=72,
            color=colors[slug],
            edgecolor="#222222",
            linewidth=0.8,
            label=f"{labels.get(slug, slug)} (n={len(grp)})",
            alpha=0.92,
            zorder=3,
        )
    # Label a few unambiguously extreme fields; avoid over-labeling clusters.
    sorted_compact = geometry.sort_values("compactness", ascending=False)
    label_targets: list[pd.Series] = [
        sorted_compact.iloc[0],
        sorted_compact.iloc[-1],
        sorted_compact.iloc[-2],
        geometry.loc[geometry["area_acres"].idxmax()],
    ]
    offsets = [(-8, 38), (-48, 10), (-48, -16), (-58, 14)]
    alignments = ["right", "left", "left", "left"]
    seen: set[str] = set()
    for row, offset, align in zip(label_targets, offsets, alignments):
        fid = str(row["field_id"])
        if fid in seen:
            continue
        seen.add(fid)
        ax.annotate(
            fid,
            (row["area_acres"], row["compactness"]),
            xytext=offset,
            textcoords="offset points",
            ha=align,
            fontsize=8,
            color="#222222",
            arrowprops={"arrowstyle": "-", "color": "#888888", "linewidth": 0.6},
        )
    from scipy import stats

    sub = geometry[["area_acres", "compactness"]].dropna()
    rho, p = stats.spearmanr(sub["area_acres"], sub["compactness"])
    ax.text(
        0.98,
        0.98,
        f"Spearman rho = {rho:.2f} (p = {p:.3g}, n={len(sub)})",
        transform=ax.transAxes,
        ha="right",
        va="top",
        fontsize=9,
        bbox={"boxstyle": "round,pad=0.35", "facecolor": "white", "edgecolor": "#cccccc"},
    )
    ax.axhline(1.0, color="#777777", linestyle=":", linewidth=1.0)
    ax.axhline(np.pi / 4.0, color="#777777", linestyle="--", linewidth=1.0)
    ax.set_xlabel("Field area (acres, equal-area geometry)")
    ax.set_ylabel("Compactness (4πA / P²)")
    ax.set_title(
        "Field area vs compactness: do larger fields cluster as pivot-like shapes?",
        fontsize=13,
        fontweight="bold",
        pad=12,
    )
    ax.grid(color="#e5e5e5", linewidth=0.7, alpha=0.85)
    ax.set_axisbelow(True)
    ax.legend(loc="upper right", bbox_to_anchor=(1.0, 0.90), fontsize=9)
    fig.text(
        0.5,
        0.015,
        "Each point is one field; labels mark extreme compactness and largest-area fields. "
        "Compactness is a shape signal only, not an irrigation measurement. "
        "Reference lines: circle = 1.0 (dotted), square ≈ 0.785 (dashed).",
        ha="center",
        fontsize=8.5,
        color="#555555",
    )
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(out_path, bbox_inches="tight")
    plt.close(fig)


def _add_basemap_with_fallback(
    ax,
    timeout: float,
    enable_basemap: bool,
) -> dict[str, Any]:
    if not enable_basemap:
        return {
            "source": "plain",
            "attribution": None,
            "fallback_reason": "basemap disabled by CLI flag",
            "attempts": [],
        }
    attempts = [
        ("Esri World Imagery", cx.providers.Esri.WorldImagery),
        ("CartoDB Positron", cx.providers.CartoDB.Positron),
    ]
    errors: list[str] = []
    for name, provider in attempts:
        images_before = len(ax.images)
        collections_before = len(ax.collections)
        try:
            cx.add_basemap(
                ax,
                source=provider,
                zoom="auto",
                attribution=provider.get("attribution"),
                attribution_size=5.0,
                timeout=timeout,
                reset_extent=False,
            )
            return {
                "source": name,
                "attribution": provider.get("attribution"),
                "fallback_reason": None,
                "attempts": errors,
            }
        except Exception as exc:  # noqa: BLE001 - fallback boundary for network/tile errors
            for artist in ax.images[images_before:]:
                artist.remove()
            ax.images = ax.images[:images_before]
            ax.collections = ax.collections[:collections_before]
            errors.append(f"{name}: {type(exc).__name__}: {exc}")
    return {
        "source": "plain",
        "attribution": None,
        "fallback_reason": "basemap tile download failed for all providers",
        "attempts": errors,
    }


def _north_arrow(ax) -> None:
    ax.annotate(
        "N",
        xy=(0.94, 0.95),
        xytext=(0.94, 0.84),
        xycoords="axes fraction",
        textcoords="axes fraction",
        ha="center",
        va="center",
        fontsize=9,
        fontweight="bold",
        color="#111111",
        bbox={"boxstyle": "round,pad=0.18", "facecolor": "white", "alpha": 0.75, "edgecolor": "none"},
        arrowprops={
            "facecolor": "#111111",
            "edgecolor": "white",
            "linewidth": 1.0,
            "width": 3.5,
            "headwidth": 10,
            "headlength": 11,
        },
        zorder=20,
    )


def _scale_bar(ax) -> None:
    """Draw a readable km scale bar in the lower-right corner of a map panel."""
    xlim = ax.get_xlim()
    ylim = ax.get_ylim()
    width_m = xlim[1] - xlim[0]
    height_m = ylim[1] - ylim[0]
    target_km = width_m / 1000.0 * 0.28
    choices = [
        0.05,
        0.1,
        0.25,
        0.5,
        1.0,
        2.0,
        2.5,
        5.0,
        10.0,
        20.0,
        25.0,
        50.0,
        100.0,
    ]
    feasible = [c for c in choices if c <= target_km]
    length_km = max(feasible) if feasible else min(choices)
    length_m = length_km * 1000.0
    x_right = xlim[1] - 0.055 * width_m
    x_left = x_right - length_m
    y = ylim[0] + 0.072 * height_m
    tick_h = 0.022 * height_m
    ax.plot(
        [x_left, x_right],
        [y, y],
        color="white",
        linewidth=4.8,
        solid_capstyle="butt",
        zorder=24,
    )
    ax.plot(
        [x_left, x_right],
        [y, y],
        color="#111111",
        linewidth=2.2,
        solid_capstyle="butt",
        zorder=25,
    )
    for xx in [x_left, x_right]:
        ax.plot(
            [xx, xx],
            [y - tick_h / 2.0, y + tick_h / 2.0],
            color="white",
            linewidth=3.8,
            solid_capstyle="butt",
            zorder=24,
        )
        ax.plot(
            [xx, xx],
            [y - tick_h / 2.0, y + tick_h / 2.0],
            color="#111111",
            linewidth=1.5,
            solid_capstyle="butt",
            zorder=25,
        )
    ax.text(
        (x_left + x_right) / 2.0,
        y + tick_h * 0.75,
        f"{length_km:g} km",
        ha="center",
        va="bottom",
        fontsize=7.8,
        fontweight="bold",
        color="#111111",
        path_effects=[pe.withStroke(linewidth=2.6, foreground="white")],
        zorder=26,
    )


def _place_field_labels(ax, grp: gpd.GeoDataFrame, fig) -> None:
    """Place field IDs at/near footprints while avoiding label collisions."""
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    ax_bbox = ax.get_window_extent(renderer)
    inv = ax.transData.inverted()
    pt_to_px = fig.dpi / 72.0

    obstacles: list[Bbox] = []
    for existing in ax.texts:
        if not existing.get_text().strip():
            continue
        try:
            obstacles.append(existing.get_window_extent(renderer).expanded(1.05, 1.10))
        except Exception:  # noqa: BLE001
            continue

    # Candidate offsets in points, ordered from no movement to wider spreads.
    offsets: list[tuple[float, float]] = [(0.0, 0.0)]
    for radius in (7.0, 11.0, 16.0, 22.0, 29.0, 37.0):
        for angle in range(0, 360, 45):
            rad = np.deg2rad(angle)
            offsets.append((radius * np.cos(rad), radius * np.sin(rad)))
    offsets = sorted(set((round(dx, 2), round(dy, 2)) for dx, dy in offsets), key=lambda d: (d[0] ** 2 + d[1] ** 2, d))

    placed: list[Bbox] = []
    records = []
    for _, row in grp.iterrows():
        pt = row.geometry.representative_point()
        records.append((str(row["field_id"]), pt))
    # Place larger footprints first so tight clusters around small fields adapt.
    areas = {
        str(row["field_id"]): row.geometry.area for _, row in grp.iterrows()
    }
    records.sort(key=lambda item: (-areas.get(item[0], 0.0), item[0]))

    margin_px = 3.0
    for fid, pt in records:
        text = ax.text(
            pt.x,
            pt.y,
            fid,
            ha="center",
            va="center",
            fontsize=8.5,
            fontweight="bold",
            color="#111111",
            path_effects=[pe.withStroke(linewidth=3.0, foreground="white")],
            zorder=15,
        )
        base = text.get_window_extent(renderer)
        w, h = base.width, base.height
        px, py = ax.transData.transform((pt.x, pt.y))
        best_xy = (px, py)
        best_score = float("inf")
        for dx, dy in offsets:
            cx = px + dx * pt_to_px
            cy = py + dy * pt_to_px
            box = Bbox.from_extents(
                cx - w / 2.0 - margin_px,
                cy - h / 2.0 - margin_px,
                cx + w / 2.0 + margin_px,
                cy + h / 2.0 + margin_px,
            )
            outside = 0.0
            if box.x0 < ax_bbox.x0 + 3 or box.x1 > ax_bbox.x1 - 3:
                outside += 1.0
            if box.y0 < ax_bbox.y0 + 3 or box.y1 > ax_bbox.y1 - 3:
                outside += 1.0
            overlap = 0.0
            for other in placed + obstacles:
                ix0 = max(box.x0, other.x0)
                ix1 = min(box.x1, other.x1)
                iy0 = max(box.y0, other.y0)
                iy1 = min(box.y1, other.y1)
                if ix1 > ix0 and iy1 > iy0:
                    overlap += (ix1 - ix0) * (iy1 - iy0)
            # Prefer free positions; among free ones prefer the smallest move.
            score = outside * 1e9 + overlap * 1e3 + (dx * dx + dy * dy)
            if score < best_score:
                best_score = score
                best_xy = (cx, cy)
            if outside == 0 and overlap == 0:
                best_xy = (cx, cy)
                break
        # Re-center the label at the chosen display position.
        data_xy = inv.transform(best_xy)
        text.set_position(data_xy)
        placed.append(
            Bbox.from_extents(
                best_xy[0] - w / 2.0 - margin_px,
                best_xy[1] - h / 2.0 - margin_px,
                best_xy[0] + w / 2.0 + margin_px,
                best_xy[1] + h / 2.0 + margin_px,
            )
        )


def plot_boundary_m1(
    boundaries_4326: gpd.GeoDataFrame,
    boundaries_3857: gpd.GeoDataFrame,
    dataset: dict[str, Any],
    labels: dict[str, str],
    out_path,
    basemap_timeout: float = 12.0,
    enable_basemap: bool = True,
) -> dict[str, Any]:
    order = sorted(
        boundaries_3857["grower_slug"].unique(),
        key=lambda s: labels.get(s, s),
    )
    order4326 = sorted(
        boundaries_4326["grower_slug"].unique(),
        key=lambda s: labels.get(s, s),
    )
    colors = grower_palette(order)
    fig = plt.figure(figsize=(18.0, 8.6))
    gs = fig.add_gridspec(
        2,
        3,
        height_ratios=[0.80, 3.0],
        left=0.025,
        right=0.985,
        top=0.86,
        bottom=0.04,
        hspace=0.06,
        wspace=0.025,
    )
    basemap_records: dict[str, Any] = {}
    panel_axes = []
    for col, slug in enumerate(order):
        ax = fig.add_subplot(gs[1, col])
        panel_axes.append(ax)
        grp = boundaries_3857[boundaries_3857["grower_slug"] == slug]
        minx, miny, maxx, maxy = grp.total_bounds
        width, height = maxx - minx, maxy - miny
        # Use a common square local extent per panel so all maps fill the same
        # frame height cleanly while keeping true geometry shapes.
        span = max(width, height) * 1.28
        cx = (minx + maxx) / 2.0
        cy = (miny + maxy) / 2.0
        ax.set_xlim(cx - span / 2.0, cx + span / 2.0)
        ax.set_ylim(cy - span / 2.0, cy + span / 2.0)
        bm = _add_basemap_with_fallback(ax, basemap_timeout, enable_basemap)
        basemap_records[slug] = bm
        # White halo under outline for contrast on imagery or plain background.
        grp.plot(ax=ax, facecolor="none", edgecolor="white", linewidth=3.8, zorder=8)
        grp.plot(
            ax=ax,
            facecolor=matplotlib.colors.to_rgba(colors[slug], 0.12),
            edgecolor=colors[slug],
            linewidth=2.2,
            zorder=9,
        )
        # Re-assert the square local extent after vector plotting/autoscaling.
        ax.set_xlim(cx - span / 2.0, cx + span / 2.0)
        ax.set_ylim(cy - span / 2.0, cy + span / 2.0)
        ax.set_aspect("equal", adjustable="box")
        # Hide coordinate ticks/labels; the km scale bar carries distance.
        ax.set_xticks([])
        ax.set_yticks([])
        ax.tick_params(bottom=False, left=False, labelbottom=False, labelleft=False)
        ax.set_xlabel("")
        ax.set_ylabel("")
        row0 = grp.iloc[0]
        county = str(row0.get("county_name", "")).strip()
        state = str(row0.get("state", "")).strip()
        county_txt = f"{county} County, {state}" if county else state
        ax.set_title(
            f"{labels.get(slug, slug)} — {county_txt}  |  {len(grp)} fields",
            fontsize=12.5,
            fontweight="bold",
            pad=7,
        )
        ax.set_anchor("N")
        _north_arrow(ax)
        _scale_bar(ax)
        if bm["source"] == "plain":
            ax.text(
                0.012,
                0.018,
                "Plain map (basemap tile download unavailable)",
                transform=ax.transAxes,
                fontsize=7,
                color="#333333",
                bbox={"boxstyle": "round,pad=0.2", "facecolor": "white", "alpha": 0.8, "edgecolor": "none"},
                zorder=22,
            )
        _place_field_labels(ax, grp, fig)
        for spine in ax.spines.values():
            spine.set_visible(True)
            spine.set_color("#888888")
            spine.set_linewidth(0.8)

    # Main title block in the open top-left area.
    fig.text(
        0.025,
        0.972,
        "Field boundaries in real-field context across Illinois, Iowa, and Nebraska",
        fontsize=18,
        fontweight="bold",
        ha="left",
        va="top",
    )
    fig.text(
        0.025,
        0.922,
        "Local field shapes and layout on a satellite basemap; outlines plotted in Web Mercator (EPSG:3857) for display only.\n"
        "Area, perimeter, convexity, and compactness are computed from an equal-area projected copy. Field IDs label each footprint.",
        fontsize=9.5,
        color="#444444",
        ha="left",
        va="top",
        linespacing=1.32,
    )
    # Overview inset in the upper-right area, showing the three grower regions together.
    ax_over = fig.add_subplot(gs[0, 2])
    states = dataset.get("states")
    centroids = []
    for slug in order4326:
        grp = boundaries_4326[boundaries_4326["grower_slug"] == slug]
        g3857 = grp.to_crs("EPSG:3857")
        union_centroid = g3857.geometry.union_all().centroid
        centroids.append(
            {
                "grower_slug": slug,
                "label": labels.get(slug, slug),
                "state": str(grp["state"].iloc[0]).strip().upper(),
                "x": union_centroid.x,
                "y": union_centroid.y,
            }
        )
    cdf = pd.DataFrame(centroids)
    if states is not None and not states.empty and not cdf.empty:
        states_3857 = states.to_crs("EPSG:3857")
        cxmin, cxmax = cdf["x"].min(), cdf["x"].max()
        cymin, cymax = cdf["y"].min(), cdf["y"].max()
        pad_x = max(350_000.0, 0.35 * (cxmax - cxmin))
        pad_y = max(300_000.0, 0.45 * (cymax - cymin))
        states_3857.plot(
            ax=ax_over,
            facecolor="#f0f0f0",
            edgecolor="#9a9a9a",
            linewidth=0.6,
            zorder=1,
        )
        grower_states = set(cdf["state"])
        for code in grower_states:
            match = states_3857[
                states_3857["state_code"].astype(str).str.upper() == code
            ]
            if not match.empty:
                match.plot(
                    ax=ax_over,
                    facecolor="#e4efe9",
                    edgecolor="#666666",
                    linewidth=0.8,
                    zorder=2,
                )
        for _, row in cdf.iterrows():
            ax_over.scatter(
                row["x"],
                row["y"],
                s=70,
                color=colors[row["grower_slug"]],
                edgecolor="#111111",
                linewidth=0.8,
                zorder=5,
            )
            ax_over.annotate(
                row["label"],
                (row["x"], row["y"]),
                xytext=(7, 6),
                textcoords="offset points",
                fontsize=8.5,
                fontweight="bold",
                color="#111111",
                path_effects=[pe.withStroke(linewidth=3.0, foreground="white")],
                zorder=6,
            )
        ax_over.set_xlim(cxmin - pad_x, cxmax + pad_x)
        ax_over.set_ylim(cymin - pad_y, cymax + pad_y)
        ax_over.set_aspect("equal", adjustable="box")
        ax_over.set_xticks([])
        ax_over.set_yticks([])
        ax_over.set_xlabel("")
        ax_over.set_ylabel("")
        ax_over.set_title(
            "Overview: grower locations in the Midwest",
            fontsize=10,
            fontweight="bold",
            pad=5,
        )
        for spine in ax_over.spines.values():
            spine.set_visible(True)
            spine.set_color("#777777")
            spine.set_linewidth(0.8)
    else:
        ax_over.axis("off")
        ax_over.text(
            0.5,
            0.5,
            "Overview unavailable\n(state layer not loaded)",
            ha="center",
            va="center",
            fontsize=9,
            color="#666666",
        )

    fig.text(
        0.025,
        0.014,
        "Nebraska is compared as a center-pivot-irrigation-region context; the dataset has no irrigation attribute. "
        "Map panels show local km scale bars; axis ticks are hidden.",
        fontsize=8.4,
        color="#666666",
        ha="left",
    )
    fig.savefig(out_path, bbox_inches="tight")
    plt.close(fig)
    return {
        "crs_plot": "EPSG:3857",
        "crs_metrics": "EPSG:5070 equal-area (or local fallback recorded in manifest)",
        "basemaps": basemap_records,
        "overview_inset": True,
    }


def plot_cdl_v1(
    field_year_crop: pd.DataFrame,
    labels: dict[str, str],
    out_path,
) -> None:
    df = field_year_crop.copy()
    df["grower_label"] = df["grower_slug"].map(labels).fillna(df["grower_slug"])
    order_growers = sorted(
        df["grower_slug"].unique(),
        key=lambda s: labels.get(s, s),
    )
    field_rows = []
    for slug in order_growers:
        sub = df[df["grower_slug"] == slug]
        for fid in sorted(sub["field_id"].unique()):
            field_rows.append((slug, fid))
    years = sorted(df["year"].astype(int).unique())
    all_observed = sorted(field_year_crop["dominant_crop"].astype(str).unique())
    palette_extra = plt.cm.tab20(np.linspace(0, 1, max(len(all_observed), 1)))
    color_map = dict(CROP_COLORS)
    for idx, name in enumerate(all_observed):
        if name not in color_map:
            color_map[name] = matplotlib.colors.to_hex(palette_extra[idx])
    n_rows, n_cols = len(field_rows), len(years)
    fig, ax = plt.subplots(figsize=(11.8, 11.2))
    grouped: dict[tuple[str, str, int], pd.Series] = {}
    for _, row in df.iterrows():
        grouped[(str(row["grower_slug"]), str(row["field_id"]), int(row["year"]))] = row
    for ridx, (slug, fid) in enumerate(field_rows):
        for cidx, year in enumerate(years):
            row = grouped.get((slug, fid, year))
            if row is None:
                face = "#f4f4f4"
                txt = ""
            else:
                crop = str(row["dominant_crop"])
                face = color_map[crop]
                txt = f"{float(row['dominant_crop_share_pct']):.0f}"
            ax.add_patch(
                Rectangle(
                    (cidx, ridx),
                    1,
                    1,
                    facecolor=face,
                    edgecolor="white",
                    linewidth=1.6,
                )
            )
            if txt:
                ax.text(
                    cidx + 0.5,
                    ridx + 0.5,
                    txt,
                    ha="center",
                    va="center",
                    fontsize=8.0,
                    color=_text_color_for_bg(face),
                    fontweight="bold",
                )
    ax.set_xlim(0, n_cols)
    ax.set_ylim(n_rows, 0)
    ax.set_xticks(np.arange(n_cols) + 0.5)
    ax.set_xticklabels([str(y) for y in years], fontsize=10)
    ax.xaxis.tick_top()
    ax.tick_params(axis="x", length=0, pad=3)
    ax.set_yticks(np.arange(n_rows) + 0.5)
    ax.set_yticklabels([fid for _, fid in field_rows], fontsize=8.6)
    ax.tick_params(axis="y", length=0)
    for spine in ax.spines.values():
        spine.set_visible(False)
    # Group separators and right-side grower labels.
    start = 0
    for slug in order_growers:
        count = sum(1 for s, _ in field_rows if s == slug)
        if start > 0:
            ax.axhline(start, color="#333333", linewidth=1.8, zorder=12)
        label = labels.get(slug, slug)
        ax.text(
            n_cols + 0.18,
            start + count / 2.0,
            f"{label}\n({count} fields)",
            va="center",
            ha="left",
            fontsize=10,
            fontweight="bold",
            color="#222222",
        )
        start += count
    legend_handles = [
        Patch(facecolor=color_map[name], edgecolor="#888888", label=name)
        for name in all_observed
    ]
    ax.legend(
        handles=legend_handles,
        loc="upper center",
        bbox_to_anchor=(0.42, -0.018),
        ncol=min(4, len(legend_handles)),
        fontsize=8.7,
        title="Dominant crop (tile color)",
        title_fontsize=9,
    )
    fig.suptitle(
        "Field-year crop sequence and CDL purity, 2021–2025",
        fontsize=15,
        fontweight="bold",
        y=0.985,
    )
    fig.text(
        0.42,
        0.947,
        "Tile color = dominant crop by CDL pixel share; number = dominant-crop share of field pixels (%). "
        "Rows grouped by grower; each row is one field.",
        ha="center",
        fontsize=8.7,
        color="#555555",
    )
    fig.subplots_adjust(left=0.08, right=0.80, top=0.90, bottom=0.085)
    fig.savefig(out_path, bbox_inches="tight")
    plt.close(fig)


def plot_cdl_v2(
    cdl_raw: pd.DataFrame,
    labels: dict[str, str],
    out_path,
) -> None:
    df = cdl_raw.copy()
    names = df["crop_name"].astype(str).str.strip().str.lower()
    df["crop_group"] = np.where(
        names.isin({"corn"}),
        "Corn",
        np.where(names.isin({"soybeans", "soybean", "soy"}), "Soybeans", "Other"),
    )
    df["pixel_count"] = pd.to_numeric(df["pixel_count"], errors="coerce").fillna(0.0)
    order = sorted(df["grower_slug"].unique(), key=lambda s: labels.get(s, s))
    years = sorted(df["year"].astype(int).unique())
    groups = ["Corn", "Soybeans", "Other"]
    group_colors = {"Corn": CROP_COLORS["Corn"], "Soybeans": CROP_COLORS["Soybeans"], "Other": "#A0A0A0"}
    fig, axes = plt.subplots(1, len(order), figsize=(15.0, 5.4), sharey=True)
    if len(order) == 1:
        axes = [axes]
    for ax, slug in zip(axes, order):
        sub = df[df["grower_slug"] == slug]
        piv = (
            sub.groupby(["year", "crop_group"])["pixel_count"]
            .sum()
            .unstack(fill_value=0.0)
            .reindex(index=years, columns=groups, fill_value=0.0)
        )
        totals = piv.sum(axis=1).replace(0, np.nan)
        shares = piv.div(totals, axis=0) * 100.0
        bottom = np.zeros(len(years))
        x = np.arange(len(years))
        for group in groups:
            vals = shares[group].fillna(0.0).to_numpy()
            bars = ax.bar(
                x,
                vals,
                bottom=bottom,
                width=0.68,
                color=group_colors[group],
                edgecolor="white",
                linewidth=0.8,
                label=group,
            )
            for rect, val, b in zip(bars, vals, bottom):
                if val >= 8:
                    ax.text(
                        rect.get_x() + rect.get_width() / 2,
                        b + val / 2,
                        f"{val:.0f}%",
                        ha="center",
                        va="center",
                        fontsize=7.5,
                        color=_text_color_for_bg(group_colors[group]),
                        fontweight="bold",
                    )
            bottom += vals
        ax.set_xticks(x)
        ax.set_xticklabels([str(y) for y in years], rotation=0)
        ax.set_ylim(0, 100)
        ax.set_title(labels.get(slug, slug), fontsize=11.5, fontweight="bold")
        ax.grid(axis="y", color="#e3e3e3", linewidth=0.7)
        ax.set_axisbelow(True)
        ax.set_ylabel("Share of CDL pixels (%)" if ax is axes[0] else "")
    handles = [Patch(facecolor=group_colors[g], edgecolor="#888888", label=g) for g in groups]
    fig.legend(
        handles=handles,
        loc="lower center",
        ncol=3,
        bbox_to_anchor=(0.5, 0.005),
        fontsize=9,
    )
    fig.suptitle(
        "Portfolio crop mix by grower-year (CDL pixel share)",
        fontsize=14,
        fontweight="bold",
        y=0.985,
    )
    fig.text(
        0.5,
        0.93,
        "Field CDL pixels pooled within each grower-year. Other = all classes other than Corn and Soybeans.",
        ha="center",
        fontsize=8.8,
        color="#555555",
    )
    fig.tight_layout(rect=(0, 0.07, 1, 0.91))
    fig.savefig(out_path, bbox_inches="tight")
    plt.close(fig)


def plot_weather_v1(
    weather_daily: pd.DataFrame,
    field_year_weather: pd.DataFrame,
    labels: dict[str, str],
    out_path,
) -> None:
    df = weather_daily.copy()
    series_info = (
        field_year_weather.groupby(["grower_slug", "weather_series_id"])["field_id"]
        .nunique()
        .reset_index(name="n_fields")
    )
    order = sorted(
        field_year_weather["grower_slug"].unique(),
        key=lambda s: labels.get(s, s),
    )
    years = sorted(field_year_weather["year"].astype(int).unique())
    year_colors = {
        y: YEAR_COLORS[i % len(YEAR_COLORS)] for i, y in enumerate(years)
    }
    styles = ["-", "--", ":", "-."]
    # Map actual dates to a common non-leap reference year for overlay.
    ref_year = 2001
    df["plot_date"] = pd.to_datetime(
        {
            "year": ref_year,
            "month": df["date"].dt.month,
            "day": df["date"].dt.day,
        }
    )
    fig, axes = plt.subplots(
        2,
        len(order),
        figsize=(15.2, 8.4),
        sharex=True,
        squeeze=False,
    )
    metrics = [
        ("cum_gdd_c", "Cumulative GDD (°C)"),
        ("cum_precip_mm", "Cumulative precipitation (mm)"),
    ]
    for col, slug in enumerate(order):
        sub = df[df["grower_slug"] == slug]
        slugs_series = (
            series_info[series_info["grower_slug"] == slug]
            .sort_values("weather_series_id")
            .reset_index(drop=True)
        )
        style_by_series = {
            str(r.weather_series_id): styles[i % len(styles)]
            for i, r in slugs_series.iterrows()
        }
        series_count = len(slugs_series)
        fields_count = int(slugs_series["n_fields"].sum())
        counts_txt = " + ".join(str(int(n)) for n in slugs_series["n_fields"])
        panel_title = labels.get(slug, slug)
        if series_count > 1:
            panel_title += f"\n{series_count} shared NASA POWER series ({counts_txt} fields)"
        else:
            panel_title += f"\n1 shared NASA POWER series ({fields_count} fields)"
        for row_idx, (metric, ylabel) in enumerate(metrics):
            ax = axes[row_idx, col]
            for series_id, sdf in sub.groupby("weather_series_id", sort=True):
                for year, ydf in sdf.groupby("year", sort=True):
                    ax.plot(
                        ydf["plot_date"],
                        ydf[metric],
                        color=year_colors.get(int(year), "#333333"),
                        linestyle=style_by_series.get(str(series_id), "-"),
                        linewidth=1.5,
                        alpha=0.9,
                    )
            ax.set_xlim(
                pd.Timestamp(year=ref_year, month=4, day=1),
                pd.Timestamp(year=ref_year, month=10, day=31),
            )
            ax.xaxis.set_major_locator(mdates.MonthLocator())
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
            ax.grid(color="#e6e6e6", linewidth=0.7)
            ax.set_axisbelow(True)
            if row_idx == 0:
                ax.set_title(panel_title, fontsize=10.5, fontweight="bold")
            if col == 0:
                ax.set_ylabel(ylabel)
            if row_idx == 1:
                ax.set_xlabel("Growing season (Apr 1 – Oct 31)")
            if series_count > 1 and row_idx == 0:
                lines_note = "\n".join(
                    f"{style_by_series[str(r.weather_series_id)]}  {r.weather_series_id.split(':')[-1]} ({int(r.n_fields)} fields)"
                    for _, r in slugs_series.iterrows()
                )
                ax.text(
                    0.02,
                    0.98,
                    lines_note,
                    transform=ax.transAxes,
                    ha="left",
                    va="top",
                    fontsize=7.2,
                    color="#333333",
                    bbox={"boxstyle": "round,pad=0.25", "facecolor": "white", "alpha": 0.78, "edgecolor": "#cccccc"},
                )
    handles = [
        plt.Line2D([0], [0], color=year_colors[y], linewidth=2.0, label=str(y))
        for y in years
    ]
    fig.subplots_adjust(left=0.055, right=0.992, top=0.835, bottom=0.08, hspace=0.16, wspace=0.14)
    fig.legend(
        handles=handles,
        loc="upper center",
        ncol=len(handles),
        bbox_to_anchor=(0.5, 0.925),
        fontsize=9,
    )
    fig.suptitle(
        "Growing-season trajectories by grower and year (shared weather series collapsed)",
        fontsize=14.5,
        fontweight="bold",
        y=0.985,
    )
    fig.text(
        0.5,
        0.948,
        "Daily cumulative GDD (base 10°C, Tmax cap 30°C, Tmin floor 10°C) and precipitation from Apr 1 to Oct 31. "
        "Identical field series are drawn once; line style distinguishes multiple series within a grower.",
        ha="center",
        fontsize=8.6,
        color="#555555",
    )
    fig.savefig(out_path, bbox_inches="tight")
    plt.close(fig)


def plot_weather_v2(
    series_year: pd.DataFrame,
    labels: dict[str, str],
    out_path,
) -> None:
    order = sorted(
        series_year["grower_slug"].unique(),
        key=lambda s: labels.get(s, s),
    )
    colors = grower_palette(order)
    fig, axes = plt.subplots(1, 2, figsize=(12.8, 6.0))
    specs = [
        ("season_gdd_c", "Growing-season GDD (°C)"),
        ("season_precip_mm", "Growing-season precipitation (mm)"),
    ]
    rng = np.random.default_rng(7)
    markers = ["o", "s", "^", "D"]
    for ax, (metric, ylabel) in zip(axes, specs):
        positions = np.arange(len(order))
        data = []
        for slug in order:
            vals = pd.to_numeric(
                series_year.loc[series_year["grower_slug"] == slug, metric],
                errors="coerce",
            ).dropna()
            data.append(vals.to_numpy())
        bp = ax.boxplot(
            data,
            positions=positions,
            widths=0.52,
            patch_artist=True,
            showfliers=False,
            medianprops={"color": "#222222", "linewidth": 2.0},
            whiskerprops={"color": "#555555"},
            capprops={"color": "#555555"},
            boxprops={"edgecolor": "#555555", "linewidth": 1.0},
        )
        for patch, slug in zip(bp["boxes"], order):
            patch.set_facecolor(_lighten(colors[slug], 0.72))
        tick_labels = []
        for i, slug in enumerate(order):
            sub = series_year[series_year["grower_slug"] == slug]
            series_list = sorted(sub["weather_series_id"].unique())
            fields_total = int(
                sub.drop_duplicates("weather_series_id")["series_n_fields"].sum()
            )
            tick_labels.append(
                f"{labels.get(slug, slug)}\n{len(series_list)} series / {fields_total} fields\n"
                f"n={len(sub)} series-years"
            )
            for s_idx, series_id in enumerate(series_list):
                sdf = sub[sub["weather_series_id"] == series_id].sort_values("year")
                x = i + rng.uniform(-0.14, 0.14, size=len(sdf))
                ax.scatter(
                    x,
                    sdf[metric].to_numpy(),
                    s=52,
                    color=colors[slug],
                    edgecolor="#222222",
                    linewidth=0.7,
                    marker=markers[s_idx % len(markers)],
                    alpha=0.9,
                    zorder=3,
                )
        ax.set_xticks(positions)
        ax.set_xticklabels(tick_labels, fontsize=8.7)
        ax.set_ylabel(ylabel)
        ax.grid(axis="y", color="#e5e5e5", linewidth=0.7)
        ax.set_axisbelow(True)
    fig.suptitle(
        "Growing-season heat and precipitation distributions by grower",
        fontsize=14.5,
        fontweight="bold",
        y=0.985,
    )
    fig.text(
        0.5,
        0.925,
        "Boxes summarize unique weather-series × year values (not 150 field-years) to avoid pseudo-replication. "
        "Points are jittered; markers distinguish distinct series within a grower.",
        ha="center",
        fontsize=8.8,
        color="#555555",
    )
    fig.tight_layout(rect=(0, 0.02, 1, 0.90))
    fig.savefig(out_path, bbox_inches="tight")
    plt.close(fig)
