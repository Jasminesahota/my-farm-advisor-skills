#!/usr/bin/env python3
"""Entrypoint for the field-season storyline subskill CLI."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from src.plot import render_dashboard
from src.storyline import YearError, load_year, resolve_pipeline_root


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Build aligned field-season NDVI, precipitation, temperature, and "
            "cumulative GDD dashboards from data-pipeline runtime outputs."
        )
    )
    parser.add_argument(
        "--data-root",
        default="~/my-farm-advisor-runtime",
        help="Runtime root containing data-pipeline/ (default: ~/my-farm-advisor-runtime).",
    )
    parser.add_argument("--field", required=True, help="Field id, for example il-f2.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--year", type=int, help="Single year to render.")
    group.add_argument(
        "--years", type=int, nargs="+", help="One or more years to render, e.g. 2021 2022 2023 2024 2025."
    )
    parser.add_argument(
        "--out-dir",
        default=None,
        help=(
            "Output directory. Defaults to "
            "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/field-season-storyline/<field>/."
        ),
    )
    parser.add_argument("--season-start", default="04-01", help="MM-DD growing-season start (default 04-01).")
    parser.add_argument("--season-end", default="10-31", help="MM-DD growing-season end (default 10-31).")
    return parser.parse_args(argv)


def _parse_mm_dd(value: str) -> tuple[int, int]:
    try:
        month, day = (int(part) for part in value.split("-"))
    except Exception as exc:  # noqa: BLE001
        raise argparse.ArgumentTypeError(f"Expected MM-DD, got {value!r}") from exc
    return month, day


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    start_month, start_day = _parse_mm_dd(args.season_start)
    end_month, end_day = _parse_mm_dd(args.season_end)
    pipeline_root = resolve_pipeline_root(args.data_root)
    years = sorted(set(args.years if args.years else [args.year]))

    if args.out_dir:
        out_dir = Path(args.out_dir).expanduser().resolve()
    else:
        out_dir = pipeline_root / "eda" / "field-season-storyline" / args.field

    failures = 0
    for year in years:
        try:
            data = load_year(
                args.data_root,
                args.field,
                year,
                season_start_month=start_month,
                season_start_day=start_day,
                season_end_month=end_month,
                season_end_day=end_day,
            )
            out_path = out_dir / f"{args.field}_{year}_storyline.png"
            render_dashboard(data, out_path)
            print(
                f"OK   {args.field} {year}: crop={data.crop_name} "
                f"({data.crop_pct:.1f}%), scenes={len(data.scenes)}, "
                f"weather_days={len(data.weather)}, out={out_path}"
            )
            for warning in data.warnings:
                print(f"WARN {args.field} {year}: {warning}")
        except (YearError, FileNotFoundError, ValueError) as exc:
            failures += 1
            print(f"FAIL {args.field} {year}: {exc}", file=sys.stderr)
        except Exception as exc:  # noqa: BLE001
            failures += 1
            print(f"FAIL {args.field} {year}: unexpected {type(exc).__name__}: {exc}", file=sys.stderr)

    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
