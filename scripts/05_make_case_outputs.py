#!/usr/bin/env python3
"""Generate case-level metrics from coded_outputs.csv and project_universe.csv."""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

import pandas as pd

try:
    from scripts.pipeline_utils import (
        ALLOWED_FRAMES,
        ALLOWED_STANCES,
        CASE_METRICS_COLUMNS,
        attach_canonical_projects,
        ensure_writable,
        load_paths_config,
        load_run_params,
    )
except ImportError:  # pragma: no cover - direct script execution
    from pipeline_utils import (
        ALLOWED_FRAMES,
        ALLOWED_STANCES,
        CASE_METRICS_COLUMNS,
        attach_canonical_projects,
        ensure_writable,
        load_paths_config,
        load_run_params,
    )


ROOT = Path(__file__).resolve().parents[1]


def _pick_dominant(values: pd.Series, canonical_order: tuple[str, ...]) -> str:
    """Select the modal label, breaking ties deterministically via canonical_order."""
    counts = Counter(values.astype(str))
    rank = {label: idx for idx, label in enumerate(canonical_order)}
    return min(counts, key=lambda label: (-counts[label], rank.get(label, len(rank)), label))


def compute_case_metrics(
    coded_df: pd.DataFrame, universe_df: pd.DataFrame | None = None
) -> pd.DataFrame:
    """Aggregate article-level labels into canonical case-level metrics."""
    mapped = attach_canonical_projects(coded_df, universe_df)
    rows: list[dict[str, object]] = []

    for (pid, pname), group in mapped.groupby(
        ["canonical_project_id", "canonical_project_name"], sort=True
    ):
        total = len(group)
        stance_counts = Counter(group["stance_code"].astype(str))
        dates = group["publish_date"].astype(str)
        rows.append(
            {
                "project_id": pid,
                "project_name": pname,
                "total_documents": int(total),
                "first_date": dates.min(),
                "last_date": dates.max(),
                "dominant_stance": _pick_dominant(group["stance_code"], ALLOWED_STANCES),
                "dominant_frame": _pick_dominant(group["frame_code"], ALLOWED_FRAMES),
                "supportive_share": round(stance_counts.get("Supportive", 0) / total, 4),
                "neutral_share": round(stance_counts.get("Neutral", 0) / total, 4),
                "opposed_share": round(stance_counts.get("Opposed", 0) / total, 4),
            }
        )

    return pd.DataFrame(rows, columns=CASE_METRICS_COLUMNS)


def run(root: Path = ROOT, overwrite: bool | None = None) -> Path:
    """Read coded_outputs.csv + project_universe.csv and write case_metrics.csv."""
    paths = load_paths_config(root)
    params = load_run_params(root)
    allow_overwrite = bool(params.get("overwrite_outputs", False)) if overwrite is None else overwrite

    processed_dir = paths["processed_data_dir"]
    coded_path = processed_dir / "coded_outputs.csv"
    universe_path = processed_dir / "project_universe.csv"
    output_path = processed_dir / "case_metrics.csv"

    ensure_writable(output_path, allow_overwrite)

    if not coded_path.exists():
        raise FileNotFoundError(f"Missing required input file: {coded_path}")

    coded_df = pd.read_csv(coded_path)
    universe_df = pd.read_csv(universe_path) if universe_path.exists() else None
    case_df = compute_case_metrics(coded_df, universe_df)
    case_df.to_csv(output_path, index=False)
    print(f"Wrote {len(case_df)} rows to {output_path}")
    return output_path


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
