#!/usr/bin/env python3
"""Run schema, enum, key, and cross-table integrity checks on processed datasets."""

from __future__ import annotations

import argparse
from pathlib import Path
import re
from typing import Any

import pandas as pd

try:
    from scripts.pipeline_utils import (
        ALLOWED_FRAMES,
        ALLOWED_STANCES,
        CASE_METRICS_COLUMNS,
        CODED_OUTPUTS_COLUMNS,
        CORPUS_METADATA_COLUMNS,
        FRAMING_SUMMARY_COLUMNS,
        PROJECT_UNIVERSE_COLUMNS,
        STANCE_SUMMARY_COLUMNS,
        TERM_HIT_COLUMNS,
        UNMATCHED_IDS_COLUMNS,
        VALIDATION_SUMMARY_COLUMNS,
        ensure_writable,
        load_paths_config,
        load_run_params,
        normalize_outlet,
    )
except ImportError:  # pragma: no cover - direct script execution
    from pipeline_utils import (
        ALLOWED_FRAMES,
        ALLOWED_STANCES,
        CASE_METRICS_COLUMNS,
        CODED_OUTPUTS_COLUMNS,
        CORPUS_METADATA_COLUMNS,
        FRAMING_SUMMARY_COLUMNS,
        PROJECT_UNIVERSE_COLUMNS,
        STANCE_SUMMARY_COLUMNS,
        TERM_HIT_COLUMNS,
        UNMATCHED_IDS_COLUMNS,
        VALIDATION_SUMMARY_COLUMNS,
        ensure_writable,
        load_paths_config,
        load_run_params,
        normalize_outlet,
    )


ROOT = Path(__file__).resolve().parents[1]
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
WORD_COUNT_RE = re.compile(r"\b[\d,]+\s+words\b", re.IGNORECASE)


def run_validation(root: Path = ROOT) -> list[dict[str, str]]:
    """Run all schema, enum, key, and cross-table consistency checks."""
    paths = load_paths_config(root)
    processed_dir = paths["processed_data_dir"]
    diagnostics_dir = paths["diagnostics_dir"]

    tables: dict[str, tuple[Path, list[str]]] = {
        "project_universe.csv": (processed_dir / "project_universe.csv", PROJECT_UNIVERSE_COLUMNS),
        "corpus_metadata.csv": (processed_dir / "corpus_metadata.csv", CORPUS_METADATA_COLUMNS),
        "coded_outputs.csv": (processed_dir / "coded_outputs.csv", CODED_OUTPUTS_COLUMNS),
        "stance_summary.csv": (processed_dir / "stance_summary.csv", STANCE_SUMMARY_COLUMNS),
        "framing_summary.csv": (processed_dir / "framing_summary.csv", FRAMING_SUMMARY_COLUMNS),
        "case_metrics.csv": (processed_dir / "case_metrics.csv", CASE_METRICS_COLUMNS),
        "term_hit_diagnostics.csv": (diagnostics_dir / "term_hit_diagnostics.csv", TERM_HIT_COLUMNS),
        "unmatched_ids.csv": (diagnostics_dir / "unmatched_ids.csv", UNMATCHED_IDS_COLUMNS),
        "validation_summary.csv": (diagnostics_dir / "validation_summary.csv", VALIDATION_SUMMARY_COLUMNS),
    }

    checks: list[dict[str, str]] = []
    loaded: dict[str, pd.DataFrame] = {}

    def record(name: str, status: str, details: str) -> None:
        checks.append(
            {
                "run_id": "pipeline_integrity",
                "check_name": name,
                "status": status,
                "details": details,
            }
        )

    schema_failures: list[str] = []
    for label, (path, expected_cols) in tables.items():
        if not path.exists():
            schema_failures.append(f"{label}:missing")
            continue
        df = pd.read_csv(path, dtype=str, keep_default_na=False)
        loaded[label] = df
        if list(df.columns) != expected_cols:
            schema_failures.append(f"{label}:columns={list(df.columns)}")
        elif len(df) == 0:
            schema_failures.append(f"{label}:empty")

    record(
        "csv_schemas_and_nonempty",
        "fail" if schema_failures else "pass",
        "; ".join(schema_failures) if schema_failures else f"all {len(tables)} CSV schemas match",
    )

    if any(k not in loaded for k in ("project_universe.csv", "corpus_metadata.csv", "coded_outputs.csv")):
        return checks

    pu = loaded["project_universe.csv"]
    cm = loaded["corpus_metadata.csv"]
    co = loaded["coded_outputs.csv"]

    # Primary key uniqueness
    pu_dups = int(pu["project_id"].duplicated().sum())
    cm_dups = int(cm["document_id"].duplicated().sum())
    co_dups = int(co["document_id"].duplicated().sum())
    record(
        "primary_key_uniqueness",
        "fail" if (pu_dups or cm_dups or co_dups) else "pass",
        f"pu_dups={pu_dups}; cm_dups={cm_dups}; co_dups={co_dups}",
    )

    # Canonical entity integrity in project_universe
    pu_ids = set(pu["project_id"])
    canon_ids = set(pu["canonical_project_id"])
    bad_canon = canon_ids - pu_ids
    name_to_ids = pu.groupby("canonical_project_name")["canonical_project_id"].nunique()
    ambiguous_canon = list(name_to_ids[name_to_ids > 1].index)
    record(
        "canonical_project_mapping",
        "fail" if (bad_canon or ambiguous_canon) else "pass",
        f"unique_canonical={len(canon_ids)}; missing_targets={len(bad_canon)}; ambiguous_names={len(ambiguous_canon)}",
    )

    # Allowed enums & format in coded_outputs
    bad_stances = sorted(set(co["stance_code"]) - set(ALLOWED_STANCES))
    bad_frames = sorted(set(co["frame_code"]) - set(ALLOWED_FRAMES))
    bad_dates = int((~co["publish_date"].str.match(ISO_DATE_RE)).sum())
    empty_reasoning = int((co["reasoning"].str.strip() == "").sum())
    record(
        "coded_outputs_enums_and_dates",
        "fail" if (bad_stances or bad_frames or bad_dates or empty_reasoning) else "pass",
        f"bad_stances={bad_stances}; bad_frames={bad_frames}; bad_dates={bad_dates}; empty_reasoning={empty_reasoning}",
    )

    # Foreign-key alignment to project_universe (non-empty project_id values)
    co_missing_fk = sorted(set(co["project_id"]) - pu_ids)
    cm_nonempty_pids = {pid for pid in cm["project_id"] if pid.strip()}
    cm_missing_fk = sorted(cm_nonempty_pids - pu_ids)
    cm_blank_pids = int((cm["project_id"].str.strip() == "").sum())
    record(
        "project_foreign_keys",
        "fail" if (co_missing_fk or cm_missing_fk) else "pass",
        f"co_missing_fk={len(co_missing_fk)}; cm_nonempty_missing_fk={len(cm_missing_fk)}; cm_blank_unmatched_project_id={cm_blank_pids}",
    )

    # Derived summary consistency
    n_coded = len(co)
    ss = loaded.get("stance_summary.csv")
    fs = loaded.get("framing_summary.csv")
    cas = loaded.get("case_metrics.csv")
    sum_issues: list[str] = []
    if ss is not None:
        ss_sum = int(pd.to_numeric(ss["document_count"]).sum())
        if ss_sum != n_coded:
            sum_issues.append(f"stance_summary_sum={ss_sum}!= {n_coded}")
    if fs is not None:
        fs_sum = int(pd.to_numeric(fs["document_count"]).sum())
        if fs_sum != n_coded:
            sum_issues.append(f"framing_summary_sum={fs_sum}!= {n_coded}")
    if cas is not None:
        cas_sum = int(pd.to_numeric(cas["total_documents"]).sum())
        if cas_sum != n_coded:
            sum_issues.append(f"case_metrics_sum={cas_sum}!= {n_coded}")
    record(
        "derived_summary_totals",
        "fail" if sum_issues else "pass",
        "; ".join(sum_issues) if sum_issues else f"all derived summaries sum to {n_coded}",
    )

    # Cross-table audit (coded_outputs vs corpus_metadata + unmatched_ids.csv)
    unm = loaded.get("unmatched_ids.csv")
    unmatched_set = set(unm["source_record_id"]) if unm is not None else set()
    co_only = set(co["document_id"]) - set(cm["document_id"])
    unaccounted_co_only = sorted(co_only - unmatched_set)
    record(
        "unmatched_ids_accounted",
        "fail" if unaccounted_co_only else "pass",
        f"coded_only={len(co_only)}; recorded_in_unmatched_ids={len(unmatched_set)}; unaccounted={len(unaccounted_co_only)}",
    )

    # Offline RTF reconstruction diagnostics (reported as review/audit findings, not fatal)
    cm_only = set(cm["document_id"]) - set(co["document_id"])
    overlap = cm.merge(co, on="document_id", suffixes=("_cm", "_co"))
    date_diffs = int((overlap["publish_date_cm"] != overlap["publish_date_co"]).sum())
    outlet_norm_diffs = int(
        (overlap["outlet_cm"].map(normalize_outlet) != overlap["outlet_co"].map(normalize_outlet)).sum()
    )
    author_wordcount_leaks = int(cm["author"].str.contains(WORD_COUNT_RE, regex=True).sum())
    record(
        "corpus_metadata_offline_rtf_audit",
        "review" if (cm_only or date_diffs or outlet_norm_diffs or author_wordcount_leaks) else "pass",
        (
            f"metadata_only_rows={len(cm_only)}; date_diffs={date_diffs}; "
            f"normalized_outlet_diffs={outlet_norm_diffs}; author_wordcount_leaks={author_wordcount_leaks}"
        ),
    )

    return checks


def run(
    root: Path = ROOT,
    overwrite: bool | None = None,
    write_diagnostics: bool = False,
) -> list[dict[str, str]]:
    """Execute validation checks and optionally persist pipeline_integrity rows."""
    paths = load_paths_config(root)
    params = load_run_params(root)
    allow_overwrite = bool(params.get("overwrite_outputs", False)) if overwrite is None else overwrite

    checks = run_validation(root)
    for chk in checks:
        print(f"[{chk['status'].upper()}] {chk['check_name']}: {chk['details']}")

    if write_diagnostics:
        diagnostics_dir = paths["diagnostics_dir"]
        summary_path = diagnostics_dir / "validation_summary.csv"
        ensure_writable(summary_path, allow_overwrite)

        existing = (
            pd.read_csv(summary_path, dtype=str, keep_default_na=False)
            if summary_path.exists()
            else pd.DataFrame(columns=VALIDATION_SUMMARY_COLUMNS)
        )
        preserved = existing[existing["run_id"] != "pipeline_integrity"]
        updated = pd.concat(
            [preserved, pd.DataFrame(checks, columns=VALIDATION_SUMMARY_COLUMNS)],
            ignore_index=True,
        )
        updated.to_csv(summary_path, index=False)
        print(f"Wrote {len(updated)} rows to {summary_path}")

    failures = [c for c in checks if c["status"] == "fail"]
    if failures:
        raise ValueError(f"Validation failed on {len(failures)} check(s): {[f['check_name'] for f in failures]}")

    return checks


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT, help="Repository root directory.")
    parser.add_argument(
        "--overwrite",
        action="store_true",
        default=None,
        help="Allow overwriting existing diagnostic files even when overwrite_outputs is false.",
    )
    parser.add_argument(
        "--write-diagnostics",
        action="store_true",
        help="Persist pipeline_integrity check rows into data/diagnostics/validation_summary.csv.",
    )
    args = parser.parse_args()
    run(root=args.root, overwrite=args.overwrite, write_diagnostics=args.write_diagnostics)


if __name__ == "__main__":
    main()
