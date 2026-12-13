#!/usr/bin/env python3
# pyright: reportMissingImports=false, reportAttributeAccessIssue=false, reportGeneralTypeIssues=false
"""Generate a lightweight grower-level interactive Leaflet web map.

Reads the existing data-pipeline output under
``${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers`` and writes one HTML map
plus a JSON manifest per grower. The map embeds only field polygons and a small
set of metadata properties; it does not embed rasters or downloaded imagery.

Run from the installed runtime source copy:

    export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
    cd "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src"
    "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
        scripts/reporting/generate_grower_webmap.py

By default every grower under ``growers/`` is rendered. Use
``--grower-slug`` (repeatable) to target specific growers.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import math
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterable, Mapping

import geopandas as gpd
import pandas as pd

_LOCAL_LIB = Path(__file__).resolve().parents[1] / "lib"
if str(_LOCAL_LIB) not in sys.path:
    sys.path.insert(0, str(_LOCAL_LIB))

from runtime_paths import resolve_runtime_paths  # noqa: E402


LEAFLET_VERSION = "1.9.4"
LEAFLET_CSS = f"https://unpkg.com/leaflet@{LEAFLET_VERSION}/dist/leaflet.css"
LEAFLET_JS = f"https://unpkg.com/leaflet@{LEAFLET_VERSION}/dist/leaflet.js"
ESRI_IMAGERY_URL = (
    "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/"
    "MapServer/tile/{z}/{y}/{x}"
)
ESRI_LABELS_URL = (
    "https://server.arcgisonline.com/ArcGIS/rest/services/Reference/"
    "World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}"
)
ESRI_ATTRIBUTION = (
    "Tiles &copy; Esri &mdash; Source: Esri, Maxar, Earthstar Geographics, "
    "and the GIS User Community"
)
DEFAULT_MAX_BYTES = 1_000_000

_CROP_COLORS = {
    "corn": "#e3a72f",
    "soybeans": "#3f8f4f",
    "soybean": "#3f8f4f",
    "wheat": "#c58b3c",
    "winter wheat": "#c58b3c",
    "alfalfa": "#7b6fc9",
    "cotton": "#cfcfcf",
    "rice": "#4aa3df",
    "sorghum": "#b5651d",
    "barley": "#b9a45b",
}


def _validate_slug(value: str, label: str = "slug") -> str:
    slug = str(value)
    if not slug or slug in {".", ".."}:
        raise ValueError(f"{label} must not be empty")
    if "/" in slug or "\\" in slug or Path(slug).is_absolute():
        raise ValueError(f"{label} must be a single path component: {slug!r}")
    return slug


def _slug_title(slug: str) -> str:
    return " ".join(
        part.capitalize()
        for part in slug.replace("_", "-").split("-")
        if part
    )


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _json_value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, (list, tuple, dict, set)):
        return value
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, (str, int, float, bool)):
        return value
    item = getattr(value, "item", None)
    if callable(item):
        try:
            value = item()
        except (TypeError, ValueError):
            return str(value)
        if isinstance(value, float) and math.isnan(value):
            return None
        if isinstance(value, (str, int, float, bool)):
            return value
    return str(value)


def _clean_text(value: Any) -> str | None:
    value = _json_value(value)
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.lower() in {"nan", "none", "null"}:
        return None
    return text


def _as_float(value: Any) -> float | None:
    value = _json_value(value)
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(number) or math.isinf(number):
        return None
    return number


def _safe_rel(path: Path, base: Path | None) -> str:
    resolved = path.resolve(strict=False)
    if base is None:
        return str(resolved)
    try:
        return resolved.relative_to(base.resolve(strict=False)).as_posix()
    except ValueError:
        return str(resolved)


def _crop_color(crop: str) -> str:
    return _CROP_COLORS.get(crop.strip().lower(), "#5b8def")


def _round_geometry(geometry: Mapping[str, Any], ndigits: int = 6) -> dict[str, Any]:
    def walk(value: Any) -> Any:
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return round(float(value), ndigits)
        if isinstance(value, dict):
            return {key: walk(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [walk(item) for item in value]
        return value

    return {key: walk(value) for key, value in geometry.items()}


def discover_grower_slugs(growers_root: Path) -> list[str]:
    if not growers_root.is_dir():
        return []
    slugs: list[str] = []
    for candidate in sorted(growers_root.iterdir(), key=lambda item: item.name):
        if candidate.is_dir() and (candidate / "farms").is_dir():
            slugs.append(candidate.name)
    return slugs


def _iter_farm_dirs(grower_dir: Path) -> list[Path]:
    farms_root = grower_dir / "farms"
    if not farms_root.is_dir():
        return []
    return [
        candidate
        for candidate in sorted(farms_root.iterdir(), key=lambda item: item.name)
        if candidate.is_dir()
    ]


def _farm_name_map(grower_dir: Path) -> dict[str, str]:
    payload = _read_json(grower_dir / "manifests" / "pipeline_schedule.json")
    raw_farms = payload.get("farms")
    names: dict[str, str] = {}
    if isinstance(raw_farms, list):
        for item in raw_farms:
            if not isinstance(item, dict):
                continue
            farm_slug = _clean_text(item.get("farm_slug"))
            if not farm_slug:
                continue
            names[farm_slug] = _clean_text(item.get("farm_name")) or _slug_title(farm_slug)
    return names


def _inventory_name_map(farm_dir: Path) -> dict[str, str]:
    path = farm_dir / "manifests" / "field-inventory.csv"
    if not path.is_file():
        return {}
    try:
        frame = pd.read_csv(path)
    except Exception:
        return {}
    if "field_id" not in frame.columns:
        return {}
    name_column = None
    for candidate in ("field_name", "field_slug"):
        if candidate in frame.columns:
            name_column = candidate
            break
    if name_column is None:
        return {}
    names: dict[str, str] = {}
    for _, row in frame[["field_id", name_column]].dropna().iterrows():
        field_id = _clean_text(row["field_id"])
        field_name = _clean_text(row[name_column])
        if field_id and field_name:
            names[field_id] = field_name
    return names


def _features_for_farm(
    *,
    grower_slug: str,
    grower_name: str,
    farm_dir: Path,
    farm_name: str,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None, list[str]]:
    boundary_path = farm_dir / "boundary" / "field_boundaries.geojson"
    if not boundary_path.is_file():
        return [], None, [f"farm {farm_dir.name!r} has no field_boundaries.geojson"]
    try:
        frame = gpd.read_file(boundary_path)
    except Exception as exc:  # pragma: no cover - provider/file specific
        return [], None, [f"farm {farm_dir.name!r} boundary read failed: {exc}"]
    if frame.empty:
        return [], None, [f"farm {farm_dir.name!r} boundary file is empty"]
    if frame.crs is None:
        frame = frame.set_crs(4326)
    elif frame.crs.to_epsg() != 4326:
        frame = frame.to_crs(4326)

    name_map = _inventory_name_map(farm_dir)
    try:
        areas_m2 = frame.to_crs(6933).area
    except Exception:  # pragma: no cover - projection fallback
        areas_m2 = None

    features: list[dict[str, Any]] = []
    warnings: list[str] = []
    for position, (index, row) in enumerate(frame.iterrows()):
        geometry = row.geometry
        if geometry is None or geometry.is_empty:
            warnings.append(f"farm {farm_dir.name!r} has an empty geometry at row {index}")
            continue
        if not geometry.is_valid:
            geometry = geometry.buffer(0)
            if geometry.is_empty:
                warnings.append(f"farm {farm_dir.name!r} has an invalid geometry at row {index}")
                continue

        props: dict[str, Any] = {}
        for column in frame.columns:
            if column == frame.geometry.name:
                continue
            props[column] = _json_value(row[column])

        field_id = _clean_text(props.get("field_id")) or _clean_text(props.get("field_slug"))
        if field_id is None:
            field_id = f"field-{len(features) + 1}"
        field_name = (
            name_map.get(field_id)
            or _clean_text(props.get("field_name"))
            or _clean_text(props.get("field_slug"))
            or field_id
        )
        crop = (
            _clean_text(props.get("crop_name"))
            or _clean_text(props.get("crop"))
            or "Unknown"
        )

        area_ha = _as_float(props.get("area_ha_est")) or _as_float(props.get("area_ha"))
        area_acres = _as_float(props.get("area_acres"))
        if (area_ha is None or area_acres is None) and areas_m2 is not None:
            try:
                value = float(areas_m2.iloc[position])
            except (IndexError, TypeError, ValueError):
                value = None
            if value is not None and math.isfinite(value):
                if area_ha is None:
                    area_ha = value / 10_000.0
                if area_acres is None:
                    area_acres = value / 4046.8564224

        county = _clean_text(props.get("county_name")) or _clean_text(props.get("county"))
        state = _clean_text(props.get("state"))
        location = ", ".join(part for part in (county, state) if part) or None
        source = _clean_text(props.get("source"))
        if crop == "Unknown":
            warnings.append(f"field {field_id!r} has no crop metadata")

        features.append(
            {
                "type": "Feature",
                "properties": {
                    "grower_slug": grower_slug,
                    "grower_name": grower_name,
                    "farm_slug": farm_dir.name,
                    "farm_name": farm_name,
                    "field_id": field_id,
                    "uid": f"{farm_dir.name}::{field_id}",
                    "field_name": field_name,
                    "crop": crop,
                    "color": _crop_color(crop),
                    "area_acres": round(area_acres, 1) if area_acres is not None else None,
                    "area_ha": round(area_ha, 1) if area_ha is not None else None,
                    "county": county,
                    "state": state,
                    "location": location,
                    "source": source,
                },
                "geometry": _round_geometry(geometry.__geo_interface__),
            }
        )

    input_record = {
        "path": boundary_path,
        "sha256": _sha256(boundary_path),
        "field_count": len(features),
    }
    return features, input_record, warnings


def _render_sidebar(farms: list[dict[str, Any]], features: list[dict[str, Any]]) -> str:
    by_farm: dict[str, list[dict[str, Any]]] = {}
    for feature in features:
        by_farm.setdefault(feature["properties"]["farm_slug"], []).append(feature)

    sections: list[str] = []
    for farm in farms:
        farm_slug = farm["farm_slug"]
        farm_fields = by_farm.get(farm_slug, [])
        rows: list[str] = []
        for feature in farm_fields:
            props = feature["properties"]
            area_bits: list[str] = []
            if props.get("area_acres") is not None:
                area_bits.append(f"{props['area_acres']:.1f} ac")
            if props.get("area_ha") is not None:
                area_bits.append(f"{props['area_ha']:.1f} ha")
            meta = " · ".join(
                part for part in (props.get("crop"), " · ".join(area_bits)) if part
            )
            uid = html.escape(str(props.get("uid") or props["field_id"]), quote=True)
            field_name = html.escape(str(props.get("field_name") or props["field_id"]))
            color = html.escape(str(props.get("color") or "#5b8def"), quote=True)
            rows.append(
                '<li><button class="field-row" type="button" '
                f'data-field="{uid}">'
                f'<span class="swatch" style="background:{color}"></span>'
                '<span class="field-label">'
                f'<span class="field-name">{field_name}</span>'
                f'<span class="field-meta">{html.escape(meta)}</span>'
                "</span></button></li>"
            )
        count = len(farm_fields)
        sections.append(
            '<section class="farm">'
            f"<h3>{html.escape(str(farm['farm_name']))}"
            f'<span class="farm-count">{count} field{"s" if count != 1 else ""}</span></h3>'
            f'<ul class="field-list">{"".join(rows)}</ul>'
            "</section>"
        )
    return "".join(sections)


def _render_legend(features: list[dict[str, Any]]) -> str:
    crops: dict[str, str] = {}
    for feature in features:
        props = feature["properties"]
        crop = str(props.get("crop") or "Unknown")
        crops[crop] = str(props.get("color") or "#5b8def")
    if not crops:
        return '<p class="hint">No crop metadata.</p>'
    items = "".join(
        '<li><span class="swatch" style="background:'
        f'{html.escape(color, quote=True)}"></span>{html.escape(crop)}</li>'
        for crop, color in sorted(crops.items(), key=lambda item: item[0].lower())
    )
    return f'<ul class="legend-list">{items}</ul>'


def _json_for_script(payload: Any) -> str:
    return json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":"),
    ).replace("</", "<\\/")


def _render_html(
    *,
    grower_name: str,
    grower_slug: str,
    farms: list[dict[str, Any]],
    features: list[dict[str, Any]],
) -> str:
    field_count = len(features)
    farm_count = len(farms)
    summary = (
        f"{field_count} field{'s' if field_count != 1 else ''} · "
        f"{farm_count} farm{'s' if farm_count != 1 else ''}"
    )
    title = f"{grower_name} — Field Web Map"
    footer = f"Grower: {grower_slug}"
    generated = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    sidebar = _render_sidebar(farms, features)
    legend = _render_legend(features)
    features_json = _json_for_script(
        {"type": "FeatureCollection", "features": features}
    )

    replacements = {
        "TITLE": html.escape(title),
        "GROWER_NAME": html.escape(grower_name),
        "SUMMARY": html.escape(summary),
        "FOOTER": html.escape(footer),
        "GENERATED": html.escape(generated),
        "SIDEBAR": sidebar,
        "LEGEND": legend,
        "FEATURES_JSON": features_json,
        "LEAFLET_CSS": LEAFLET_CSS,
        "LEAFLET_JS": LEAFLET_JS,
        "ESRI_IMAGERY_URL": ESRI_IMAGERY_URL,
        "ESRI_LABELS_URL": ESRI_LABELS_URL,
        "ESRI_ATTRIBUTION": ESRI_ATTRIBUTION,
    }
    rendered = _HTML_TEMPLATE
    for key, value in replacements.items():
        rendered = rendered.replace(f"@@{key}@@", value)
    if "@@" in rendered:
        raise RuntimeError("unreplaced template token in grower web map HTML")
    return rendered


def _write_manifest(
    *,
    path: Path,
    grower_slug: str,
    grower_name: str,
    farms: list[dict[str, Any]],
    field_count: int,
    html_path: Path,
    runtime_base: Path | None,
    warnings: Iterable[str],
) -> None:
    payload = {
        "schema_version": 1,
        "generator": "generate_grower_webmap.py",
        "status": "complete",
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "grower_slug": grower_slug,
        "grower_name": grower_name,
        "farm_count": len(farms),
        "field_count": field_count,
        "farms": farms,
        "output": {
            "html_rel": _safe_rel(html_path, runtime_base),
            "html_bytes": html_path.stat().st_size,
            "html_sha256": _sha256(html_path),
        },
        "basemap": {
            "provider": "Esri World Imagery",
            "url": ESRI_IMAGERY_URL,
            "labels_url": ESRI_LABELS_URL,
            "attribution": (
                "Tiles © Esri — Source: Esri, Maxar, Earthstar Geographics, "
                "and the GIS User Community"
            ),
        },
        "leaflet": {
            "version": LEAFLET_VERSION,
            "css": LEAFLET_CSS,
            "js": LEAFLET_JS,
        },
        "warnings": sorted(set(warnings)),
    }
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def generate_grower_map(
    *,
    growers_root: Path,
    grower_slug: str,
    output_dir: Path | None = None,
    runtime_base: Path | None = None,
    max_bytes: int = DEFAULT_MAX_BYTES,
) -> Path:
    grower_slug = _validate_slug(grower_slug, "grower_slug")
    grower_dir = growers_root / grower_slug
    if not grower_dir.is_dir():
        raise FileNotFoundError(f"grower directory not found: {grower_dir}")
    farm_dirs = _iter_farm_dirs(grower_dir)
    if not farm_dirs:
        raise RuntimeError(f"grower {grower_slug!r} has no farms")

    grower_name = _slug_title(grower_slug)
    name_map = _farm_name_map(grower_dir)
    all_features: list[dict[str, Any]] = []
    farm_records: list[dict[str, Any]] = []
    warnings: list[str] = []

    for farm_dir in farm_dirs:
        farm_slug = farm_dir.name
        farm_name = name_map.get(farm_slug) or _slug_title(farm_slug)
        features, input_record, farm_warnings = _features_for_farm(
            grower_slug=grower_slug,
            grower_name=grower_name,
            farm_dir=farm_dir,
            farm_name=farm_name,
        )
        warnings.extend(farm_warnings)
        if input_record is None or not features:
            continue
        all_features.extend(features)
        farm_records.append(
            {
                "farm_slug": farm_slug,
                "farm_name": farm_name,
                "field_count": len(features),
                "boundary_rel": _safe_rel(input_record["path"], runtime_base),
                "boundary_sha256": input_record["sha256"],
            }
        )

    if not all_features:
        raise RuntimeError(
            f"grower {grower_slug!r} has no field polygons in any farm boundary file"
        )

    output_root = output_dir if output_dir is not None else grower_dir / "derived" / "webmaps"
    output_root.mkdir(parents=True, exist_ok=True)
    stem = grower_slug.replace("-", "_")
    html_path = output_root / f"{stem}_webmap.html"
    manifest_path = output_root / f"{stem}_webmap_manifest.json"

    html_path.write_text(
        _render_html(
            grower_name=grower_name,
            grower_slug=grower_slug,
            farms=farm_records,
            features=all_features,
        ),
        encoding="utf-8",
    )
    size = html_path.stat().st_size
    if size > max_bytes:
        warnings.append(f"HTML size {size} bytes exceeds max_bytes={max_bytes}")

    _write_manifest(
        path=manifest_path,
        grower_slug=grower_slug,
        grower_name=grower_name,
        farms=farm_records,
        field_count=len(all_features),
        html_path=html_path,
        runtime_base=runtime_base,
        warnings=warnings,
    )
    return html_path


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Generate lightweight grower-level interactive Leaflet web maps from "
            "existing data-pipeline field boundaries."
        )
    )
    parser.add_argument(
        "--grower-slug",
        action="append",
        default=None,
        metavar="SLUG",
        help="Grower slug to render; repeatable. Default: every grower under growers/.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Override the output directory for every rendered grower.",
    )
    parser.add_argument(
        "--max-bytes",
        type=int,
        default=DEFAULT_MAX_BYTES,
        help=f"Warn when an HTML file exceeds this size (default: {DEFAULT_MAX_BYTES}).",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Only print errors.",
    )
    return parser


def main(argv: Iterable[str] | None = None) -> int:
    args = _build_parser().parse_args(list(argv) if argv is not None else None)
    paths = resolve_runtime_paths()
    growers_root = paths.runtime_base / "growers"
    requested = [str(item) for item in (args.grower_slug or [])]
    slugs = requested or discover_grower_slugs(growers_root)
    if not slugs:
        print(f"No growers found under {growers_root}", file=sys.stderr)
        return 1

    failures: list[tuple[str, Exception]] = []
    for grower_slug in sorted(dict.fromkeys(slugs)):
        try:
            html_path = generate_grower_map(
                growers_root=growers_root,
                grower_slug=grower_slug,
                output_dir=args.output_dir,
                runtime_base=paths.runtime_base,
                max_bytes=args.max_bytes,
            )
            if not args.quiet:
                rel = _safe_rel(html_path, paths.runtime_base)
                size_kb = html_path.stat().st_size / 1024
                print(f"saved {rel} ({size_kb:.1f} KB)")
        except Exception as exc:
            failures.append((grower_slug, exc))
            print(f"FAIL {grower_slug}: {exc}", file=sys.stderr)

    if failures:
        print(f"{len(failures)} grower(s) failed", file=sys.stderr)
        return 1
    if not args.quiet:
        print(f"Generated {len(slugs)} grower web map(s).")
    return 0


_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>@@TITLE@@</title>
  <link rel="stylesheet" href="@@LEAFLET_CSS@@">
  <script src="@@LEAFLET_JS@@"></script>
  <style>
    :root {
      --ink: #1f2a24;
      --muted: #5f6f64;
      --line: #d8ddd2;
      --panel: #f7f8f5;
      --accent: #2f6b46;
    }
    * { box-sizing: border-box; }
    html, body { height: 100%; margin: 0; }
    body {
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
      color: var(--ink);
    }
    #app { display: flex; height: 100%; }
    #sidebar {
      width: 350px;
      flex: 0 0 350px;
      display: flex;
      flex-direction: column;
      background: var(--panel);
      border-right: 1px solid var(--line);
      z-index: 1000;
    }
    #map { flex: 1; min-width: 0; }
    .brand { padding: 18px 18px 14px; background: #1f3d2b; color: #fff; }
    .eyebrow {
      font-size: 10px;
      letter-spacing: .12em;
      text-transform: uppercase;
      opacity: .75;
    }
    .brand h1 { margin: 6px 0 4px; font-size: 22px; line-height: 1.15; }
    .summary { margin: 0; font-size: 12px; opacity: .8; }
    .toolbar {
      display: flex;
      gap: 8px;
      padding: 12px 14px;
      border-bottom: 1px solid var(--line);
    }
    .toolbar button {
      flex: 1;
      border: 1px solid #b9c4b7;
      background: #fff;
      color: var(--ink);
      border-radius: 6px;
      padding: 8px 10px;
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
    }
    .toolbar button:hover { border-color: var(--accent); color: var(--accent); }
    .sidebar-scroll { flex: 1; overflow-y: auto; padding: 14px; }
    .sidebar-scroll h2 {
      font-size: 12px;
      text-transform: uppercase;
      letter-spacing: .08em;
      color: var(--muted);
      margin: 0 0 8px;
    }
    .details { margin-bottom: 18px; }
    .details h2 + .hint { margin-top: -2px; }
    .hint { font-size: 12px; color: var(--muted); margin: 0; line-height: 1.5; }
    #details-body dl {
      margin: 0;
      display: grid;
      grid-template-columns: 82px 1fr;
      gap: 5px 10px;
      font-size: 12px;
    }
    #details-body dt { color: var(--muted); }
    #details-body dd { margin: 0; }
    .farm { margin-bottom: 16px; }
    .farm h3 {
      font-size: 13px;
      margin: 0 0 7px;
      display: flex;
      justify-content: space-between;
      gap: 8px;
    }
    .farm-count { font-size: 11px; color: var(--muted); font-weight: 500; white-space: nowrap; }
    .field-list { list-style: none; margin: 0; padding: 0; display: grid; gap: 5px; }
    .field-row {
      width: 100%;
      display: flex;
      align-items: center;
      gap: 8px;
      text-align: left;
      border: 1px solid var(--line);
      background: #fff;
      border-radius: 6px;
      padding: 7px 8px;
      cursor: pointer;
      font: inherit;
      color: inherit;
    }
    .field-row:hover, .field-row:focus-visible {
      border-color: var(--accent);
      outline: none;
      box-shadow: 0 0 0 2px rgba(47, 107, 70, .12);
    }
    .swatch {
      width: 10px;
      height: 10px;
      border-radius: 2px;
      flex: 0 0 10px;
      display: inline-block;
      border: 1px solid rgba(0, 0, 0, .15);
    }
    .field-label { min-width: 0; display: flex; flex-direction: column; gap: 1px; }
    .field-name {
      font-size: 12px;
      font-weight: 700;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    .field-meta {
      font-size: 11px;
      color: var(--muted);
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    .legend-list {
      list-style: none;
      margin: 0;
      padding: 0;
      display: flex;
      flex-wrap: wrap;
      gap: 6px 12px;
      font-size: 12px;
    }
    .legend-list li { display: flex; align-items: center; gap: 5px; }
    footer {
      border-top: 1px solid var(--line);
      padding: 10px 14px 12px;
      font-size: 10px;
      line-height: 1.45;
      color: var(--muted);
    }
    footer p { margin: 0 0 3px; }
    footer .fine { opacity: .85; }
    .leaflet-popup-content { margin: 10px 12px; }
    .popup h3 { margin: 0 0 6px; font-size: 14px; }
    .popup dl {
      margin: 0;
      display: grid;
      grid-template-columns: 64px 1fr;
      gap: 3px 8px;
      font-size: 12px;
    }
    .popup dt { color: var(--muted); }
    .popup dd { margin: 0; }
    @media (max-width: 760px) {
      #app { flex-direction: column; }
      #sidebar {
        width: 100%;
        flex: 0 0 auto;
        max-height: 46vh;
        border-right: 0;
        border-bottom: 1px solid var(--line);
      }
      #map { flex: 1; }
    }
  </style>
</head>
<body>
  <div id="app">
    <aside id="sidebar">
      <header class="brand">
        <div class="eyebrow">My Farm Advisor · Grower Web Map</div>
        <h1>@@GROWER_NAME@@</h1>
        <p class="summary">@@SUMMARY@@</p>
      </header>
      <div class="toolbar">
        <button id="fit-all" type="button">Fit all fields</button>
        <button id="toggle-labels" type="button" aria-pressed="true">Labels on</button>
      </div>
      <div class="sidebar-scroll">
        <section class="details">
          <h2>Field details</h2>
          <p class="hint" id="details-empty">Click a field on the map or in the list.</p>
          <div id="details-body" hidden></div>
        </section>
        <section class="farm-list">
          <h2>Fields</h2>
          @@SIDEBAR@@
        </section>
        <section class="legend">
          <h2>Crop</h2>
          @@LEGEND@@
        </section>
      </div>
      <footer>
        <p>@@FOOTER@@</p>
        <p class="fine">Boundaries: pipeline field polygons. Basemap: Esri World Imagery. Generated @@GENERATED@@.</p>
      </footer>
    </aside>
    <main id="map" aria-label="Grower field map"></main>
  </div>
  <script>
    const FEATURES = @@FEATURES_JSON@@;

    const fieldLayers = {};
    const fieldProperties = {};

    function escapeHtml(value) {
      return String(value === null || value === undefined ? "" : value).replace(/[&<>"']/g, function (ch) {
        return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[ch];
      });
    }

    function display(value) {
      return value === null || value === undefined || value === "" ? "—" : value;
    }

    function areaText(props) {
      const parts = [];
      if (props.area_acres !== null && props.area_acres !== undefined) {
        parts.push(Number(props.area_acres).toFixed(1) + " ac");
      }
      if (props.area_ha !== null && props.area_ha !== undefined) {
        parts.push(Number(props.area_ha).toFixed(1) + " ha");
      }
      return parts.join(" · ");
    }

    function popupHtml(props) {
      const location = props.location || [props.county, props.state].filter(Boolean).join(", ");
      return '<div class="popup"><h3>' + escapeHtml(display(props.field_name)) + '</h3><dl>' +
        '<dt>Grower</dt><dd>' + escapeHtml(display(props.grower_name)) + ' (' + escapeHtml(display(props.grower_slug)) + ')</dd>' +
        '<dt>Farm</dt><dd>' + escapeHtml(display(props.farm_name)) + ' (' + escapeHtml(display(props.farm_slug)) + ')</dd>' +
        '<dt>Field</dt><dd>' + escapeHtml(display(props.field_id)) + '</dd>' +
        '<dt>Crop</dt><dd>' + escapeHtml(display(props.crop)) + '</dd>' +
        '<dt>Area</dt><dd>' + escapeHtml(areaText(props) || "—") + '</dd>' +
        '<dt>Location</dt><dd>' + escapeHtml(location || "—") + '</dd>' +
        (props.source ? '<dt>Source</dt><dd>' + escapeHtml(props.source) + '</dd>' : '') +
        '</dl></div>';
    }

    function showDetails(props) {
      const empty = document.getElementById('details-empty');
      const body = document.getElementById('details-body');
      empty.hidden = true;
      body.hidden = false;
      body.innerHTML = popupHtml(props);
    }

    function styleFor(feature) {
      return {
        color: '#ffffff',
        weight: 2,
        opacity: 0.95,
        fillColor: feature.properties.color || '#5b8def',
        fillOpacity: 0.35
      };
    }

    const map = L.map('map', { zoomControl: true, preferCanvas: true });
    map.setView([39.5, -89.5], 5);
    map.createPane('labelsPane');
    map.getPane('labelsPane').style.zIndex = 350;
    map.getPane('labelsPane').style.pointerEvents = 'none';
    map.createPane('fieldsPane');
    map.getPane('fieldsPane').style.zIndex = 450;

    const imagery = L.tileLayer('@@ESRI_IMAGERY_URL@@', {
      maxZoom: 19,
      attribution: '@@ESRI_ATTRIBUTION@@'
    }).addTo(map);

    const labels = L.tileLayer('@@ESRI_LABELS_URL@@', {
      maxZoom: 19,
      pane: 'labelsPane'
    }).addTo(map);

    const fieldsLayer = L.geoJSON(FEATURES, {
      pane: 'fieldsPane',
      style: styleFor,
      onEachFeature: function (feature, layer) {
        const props = feature.properties;
        const uid = props.uid || (props.farm_slug + '::' + props.field_id);
        fieldLayers[uid] = layer;
        fieldProperties[uid] = props;
        layer.bindPopup(popupHtml(props), { maxWidth: 340 });
        layer.bindTooltip(props.field_name || props.field_id, {
          sticky: true,
          direction: 'top',
          opacity: 0.85
        });
        layer.on({
          mouseover: function () {
            layer.setStyle({ weight: 4, fillOpacity: 0.55 });
          },
          mouseout: function () {
            fieldsLayer.resetStyle(layer);
          },
          click: function () {
            showDetails(props);
          }
        });
      }
    }).addTo(map);

    L.control.scale({ imperial: true, metric: true, position: 'bottomright' }).addTo(map);

    const allBounds = fieldsLayer.getBounds();
    function fitAll() {
      if (allBounds.isValid()) {
        map.fitBounds(allBounds.pad(0.08), { maxZoom: 15 });
      }
    }
    document.getElementById('fit-all').addEventListener('click', fitAll);
    fitAll();

    function focusField(fieldId) {
      const layer = fieldLayers[fieldId];
      if (!layer) return;
      map.fitBounds(layer.getBounds(), { padding: [40, 40], maxZoom: 16 });
      layer.openPopup();
      showDetails(fieldProperties[fieldId]);
    }

    document.querySelectorAll('.field-row').forEach(function (button) {
      button.addEventListener('click', function () {
        focusField(button.getAttribute('data-field'));
      });
    });

    let labelsVisible = true;
    const labelsButton = document.getElementById('toggle-labels');
    labelsButton.addEventListener('click', function () {
      labelsVisible = !labelsVisible;
      if (labelsVisible) {
        labels.addTo(map);
      } else {
        map.removeLayer(labels);
      }
      labelsButton.textContent = labelsVisible ? 'Labels on' : 'Labels off';
      labelsButton.setAttribute('aria-pressed', String(labelsVisible));
    });
  </script>
</body>
</html>
"""


if __name__ == "__main__":
    raise SystemExit(main())
