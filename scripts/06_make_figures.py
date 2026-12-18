#!/usr/bin/env python3
"""Generate publication-ready figures from processed thesis datasets."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

try:
    from scripts.pipeline_utils import (
        ALLOWED_FRAMES,
        ALLOWED_STANCES,
        CANONICAL_OUTLETS,
        ensure_writable,
        load_paths_config,
        load_run_params,
    )
except ImportError:  # pragma: no cover - direct script execution
    from pipeline_utils import (
        ALLOWED_FRAMES,
        ALLOWED_STANCES,
        CANONICAL_OUTLETS,
        ensure_writable,
        load_paths_config,
        load_run_params,
    )


ROOT = Path(__file__).resolve().parents[1]


def _read_csv_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(f"Missing required input file: {path}")
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def generate_figures(
    coded_rows: list[dict[str, str]],
    case_rows: list[dict[str, str]],
    figures_dir: Path,
    overwrite: bool,
) -> list[Path]:
    """Render stance-by-outlet, frame distribution, and top-project stance charts."""
    outputs = [
        figures_dir / "stance_by_outlet.png",
        figures_dir / "frame_distribution.png",
        figures_dir / "top_projects_stance.png",
    ]
    for path in outputs:
        ensure_writable(path, overwrite)

    # 1. Stance by outlet
    outlet_counts: dict[str, Counter[str]] = defaultdict(Counter)
    for row in coded_rows:
        outlet_counts[row["outlet"]][row["stance_code"]] += 1

    outlets = [o for o in CANONICAL_OUTLETS if o in outlet_counts] or sorted(outlet_counts)
    fig, ax = plt.subplots(figsize=(7.5, 4.5))
    bottoms = [0] * len(outlets)
    colors = {"Supportive": "#2e7d32", "Neutral": "#78909c", "Opposed": "#c62828"}
    for stance in ALLOWED_STANCES:
        vals = [outlet_counts[o][stance] for o in outlets]
        ax.bar(outlets, vals, bottom=bottoms, label=stance, color=colors[stance])
        bottoms = [b + v for b, v in zip(bottoms, vals)]
    ax.set_title("Article Stance Distribution by Outlet")
    ax.set_ylabel("Articles")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(outputs[0], dpi=150)
    plt.close(fig)

    # 2. Dominant frame distribution
    frame_counts = Counter(row["frame_code"] for row in coded_rows)
    fig, ax = plt.subplots(figsize=(7.0, 4.2))
    frame_vals = [frame_counts[f] for f in ALLOWED_FRAMES]
    ax.bar(list(ALLOWED_FRAMES), frame_vals, color="#1565c0")
    ax.set_title("Dominant Narrative Frame Distribution (N=762)")
    ax.set_xlabel("Frame Code")
    ax.set_ylabel("Articles")
    fig.tight_layout()
    fig.savefig(outputs[1], dpi=150)
    plt.close(fig)

    # 3. Top canonical projects (excluding General)
    specific_cases = [
        r for r in case_rows if r["project_name"] != "General" and int(r["total_documents"]) >= 3
    ]
    top_cases = sorted(specific_cases, key=lambda r: int(r["total_documents"]), reverse=True)[:10]
    top_cases = list(reversed(top_cases))

    fig, ax = plt.subplots(figsize=(8.5, 5.0))
    labels = [f"{r['project_name']} (n={r['total_documents']})" for r in top_cases]
    left = [0.0] * len(top_cases)
    for stance, key in (
        ("Supportive", "supportive_share"),
        ("Neutral", "neutral_share"),
        ("Opposed", "opposed_share"),
    ):
        shares = [float(r[key]) for r in top_cases]
        ax.barh(labels, shares, left=left, label=stance, color=colors[stance])
        left = [l + s for l, s in zip(left, shares)]
    ax.set_xlim(0, 1.0)
    ax.set_title("Stance Shares Across Top Specific Projects")
    ax.set_xlabel("Share of Articles")
    ax.legend(loc="lower right", frameon=False)
    fig.tight_layout()
    fig.savefig(outputs[2], dpi=150)
    plt.close(fig)

    return outputs


def run(root: Path = ROOT, overwrite: bool | None = None) -> list[Path]:
    """Read processed tables and emit PNG figures under outputs/figures/."""
    paths = load_paths_config(root)
    params = load_run_params(root)
    allow_overwrite = bool(params.get("overwrite_outputs", False)) if overwrite is None else overwrite

    processed_dir = paths["processed_data_dir"]
    figures_dir = paths["outputs_dir"] / "figures"
    coded_rows = _read_csv_rows(processed_dir / "coded_outputs.csv")
    case_rows = _read_csv_rows(processed_dir / "case_metrics.csv")

    written = generate_figures(coded_rows, case_rows, figures_dir, allow_overwrite)
    for path in written:
        print(f"Wrote {path}")
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT, help="Repository root directory.")
    parser.add_argument(
        "--overwrite",
        action="store_true",
        default=None,
        help="Allow overwriting existing figure files even when overwrite_outputs is false.",
    )
    args = parser.parse_args()
    run(root=args.root, overwrite=args.overwrite)


if __name__ == "__main__":
    main()
