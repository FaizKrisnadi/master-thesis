#!/usr/bin/env python3
"""Compute aggregate stance and framing summaries from coded_outputs.csv."""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

try:
    from scripts.pipeline_utils import (
        FRAMING_SUMMARY_COLUMNS,
        STANCE_SUMMARY_COLUMNS,
        attach_canonical_projects,
        ensure_writable,
        load_paths_config,
        load_run_params,
    )
except ImportError:  # pragma: no cover - direct script execution
    from pipeline_utils import (
        FRAMING_SUMMARY_COLUMNS,
        STANCE_SUMMARY_COLUMNS,
        attach_canonical_projects,
        ensure_writable,
        load_paths_config,
        load_run_params,
    )


ROOT = Path(__file__).resolve().parents[1]


def _compute_label_summary(
    mapped_df: pd.DataFrame, label_col: str, output_columns: list[str]
) -> pd.DataFrame:
    """Aggregate document counts and within-project shares for a label column."""
    totals = (
        mapped_df.groupby(["canonical_project_id", "canonical_project_name"], as_index=False)
        .size()
        .rename(columns={"size": "_total_docs"})
    )
    counts = (
        mapped_df.groupby(
            ["canonical_project_id", "canonical_project_name", label_col], as_index=False
        )
        .size()
        .rename(columns={"size": "document_count"})
    )
    merged = counts.merge(totals, on=["canonical_project_id", "canonical_project_name"], how="left")
    merged["share"] = (merged["document_count"] / merged["_total_docs"]).round(4)
    merged = merged.rename(
        columns={
            "canonical_project_id": "project_id",
            "canonical_project_name": "project_name",
        }
    )
    merged = merged.sort_values(["project_id", label_col]).reset_index(drop=True)
    return merged[output_columns]


def compute_summaries(
    coded_df: pd.DataFrame, universe_df: pd.DataFrame | None = None
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compute canonical stance_summary and framing_summary tables."""
    mapped = attach_canonical_projects(coded_df, universe_df)
    stance_df = _compute_label_summary(mapped, "stance_code", STANCE_SUMMARY_COLUMNS)
    framing_df = _compute_label_summary(mapped, "frame_code", FRAMING_SUMMARY_COLUMNS)
    return stance_df, framing_df


def run(root: Path = ROOT, overwrite: bool | None = None) -> tuple[Path, Path]:
    """Read coded_outputs.csv + project_universe.csv and write summary tables."""
    paths = load_paths_config(root)
    params = load_run_params(root)
    allow_overwrite = bool(params.get("overwrite_outputs", False)) if overwrite is None else overwrite

    processed_dir = paths["processed_data_dir"]
    coded_path = processed_dir / "coded_outputs.csv"
    universe_path = processed_dir / "project_universe.csv"
    stance_output = processed_dir / "stance_summary.csv"
    frame_output = processed_dir / "framing_summary.csv"

    ensure_writable(stance_output, allow_overwrite)
    ensure_writable(frame_output, allow_overwrite)

    if not coded_path.exists():
        raise FileNotFoundError(f"Missing required input file: {coded_path}")

    coded_df = pd.read_csv(coded_path)
    universe_df = pd.read_csv(universe_path) if universe_path.exists() else None
    stance_df, framing_df = compute_summaries(coded_df, universe_df)

    stance_df.to_csv(stance_output, index=False)
    framing_df.to_csv(frame_output, index=False)
    print(f"Wrote {len(stance_df)} rows to {stance_output}")
    print(f"Wrote {len(framing_df)} rows to {frame_output}")
    return stance_output, frame_output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT, help="Repository root directory.")
    parser.add_argument(
        "--overwrite",
        action="store_true",
        default=None,
        help="Allow overwriting existing output files even when overwrite_outputs is false.",
    )
    args = parser.parse_args()
    run(root=args.root, overwrite=args.overwrite)


if __name__ == "__main__":
    main()
