"""Command-line orchestration for the grower-dashboard subskill."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from .loader import default_data_root
from .prepare import prepare_dashboard_data


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Prepare re-runnable runtime tables for a grower Streamlit dashboard."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    prepare = sub.add_parser("prepare", help="Prepare grower dashboard tables from runtime files")
    prepare.add_argument(
        "--grower",
        default=os.environ.get("AG_GROWER_SLUG") or None,
        help="Grower slug (e.g. illinois-grower); defaults to $AG_GROWER_SLUG",
    )
    prepare.add_argument(
        "--data-root",
        default=str(default_data_root()),
        help="DATA_PIPELINE_DATA_ROOT (defaults to env or ~/my-farm-advisor-runtime)",
    )
    prepare.add_argument(
        "--years",
        nargs="+",
        type=int,
        default=None,
        help="Years to prepare (default: discover from CDL tables, else 2021-2025)",
    )
    prepare.add_argument(
        "--out",
        default=None,
        help="Output directory; default ${DATA_PIPELINE_DATA_ROOT}/data-pipeline/dashboard/<grower>",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "prepare":
        if not args.grower:
            parser.error("--grower is required (or set AG_GROWER_SLUG)")
        manifest = prepare_dashboard_data(
            grower_slug=args.grower,
            data_root=args.data_root,
            years=args.years,
            out_dir=args.out,
        )
        out_dir = Path(manifest["out_dir"])
        print(f"Prepared grower dashboard data: {manifest['grower_slug']}")
        print(f"Output directory: {out_dir}")
        for key, count in manifest["row_counts"].items():
            print(f"  {key}: {count}")
        if manifest["missing_inputs"]:
            print(f"Missing inputs: {', '.join(manifest['missing_inputs'])}")
        else:
            print("Missing inputs: none")
        if manifest.get("sentinel_skipped"):
            print(f"Skipped Sentinel scenes/rasters: {len(manifest['sentinel_skipped'])}")
        return 0
    return 1
