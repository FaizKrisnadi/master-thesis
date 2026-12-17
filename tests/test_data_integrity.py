"""Schema, enum, key, canonical-entity, and config integrity tests."""

from __future__ import annotations

import importlib
from pathlib import Path
import re
import unittest

import pandas as pd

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
    load_run_params,
)


ROOT = Path(__file__).resolve().parents[1]
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
m07 = importlib.import_module("scripts.07_validation_checks")


class TestDataIntegrity(unittest.TestCase):
    def test_csv_schemas_and_nonempty(self) -> None:
        expected = {
            ROOT / "data" / "processed" / "project_universe.csv": PROJECT_UNIVERSE_COLUMNS,
            ROOT / "data" / "processed" / "corpus_metadata.csv": CORPUS_METADATA_COLUMNS,
            ROOT / "data" / "processed" / "coded_outputs.csv": CODED_OUTPUTS_COLUMNS,
            ROOT / "data" / "processed" / "stance_summary.csv": STANCE_SUMMARY_COLUMNS,
            ROOT / "data" / "processed" / "framing_summary.csv": FRAMING_SUMMARY_COLUMNS,
            ROOT / "data" / "processed" / "case_metrics.csv": CASE_METRICS_COLUMNS,
            ROOT / "data" / "diagnostics" / "term_hit_diagnostics.csv": TERM_HIT_COLUMNS,
            ROOT / "data" / "diagnostics" / "unmatched_ids.csv": UNMATCHED_IDS_COLUMNS,
            ROOT / "data" / "diagnostics" / "validation_summary.csv": VALIDATION_SUMMARY_COLUMNS,
        }
        for path, cols in expected.items():
            self.assertTrue(path.exists(), f"Missing {path}")
            df = pd.read_csv(path, dtype=str, keep_default_na=False)
            self.assertEqual(list(df.columns), cols, f"Schema mismatch in {path.name}")
            self.assertGreater(len(df), 0, f"Empty table: {path.name}")

    def test_coded_outputs_enums_keys_and_dates(self) -> None:
        co = pd.read_csv(ROOT / "data" / "processed" / "coded_outputs.csv", dtype=str, keep_default_na=False)
        self.assertEqual(len(co), 762)
        self.assertEqual(int(co["document_id"].duplicated().sum()), 0)
        self.assertTrue(set(co["stance_code"]).issubset(ALLOWED_STANCES))
        self.assertTrue(set(co["frame_code"]).issubset(ALLOWED_FRAMES))
        self.assertTrue(co["publish_date"].str.match(ISO_DATE_RE).all())
        self.assertTrue((co["reasoning"].str.strip() != "").all())

    def test_foreign_keys_and_unmatched_ids_accounted(self) -> None:
        pu = pd.read_csv(ROOT / "data" / "processed" / "project_universe.csv", dtype=str, keep_default_na=False)
        cm = pd.read_csv(ROOT / "data" / "processed" / "corpus_metadata.csv", dtype=str, keep_default_na=False)
        co = pd.read_csv(ROOT / "data" / "processed" / "coded_outputs.csv", dtype=str, keep_default_na=False)
        unm = pd.read_csv(ROOT / "data" / "diagnostics" / "unmatched_ids.csv", dtype=str, keep_default_na=False)

        self.assertEqual(int(pu["project_id"].duplicated().sum()), 0)
        self.assertEqual(int(cm["document_id"].duplicated().sum()), 0)

        pu_ids = set(pu["project_id"])
        self.assertEqual(set(co["project_id"]) - pu_ids, set())
        cm_nonempty_pids = {pid for pid in cm["project_id"] if pid.strip()}
        self.assertEqual(cm_nonempty_pids - pu_ids, set())

        coded_only = set(co["document_id"]) - set(cm["document_id"])
        self.assertEqual(coded_only - set(unm["source_record_id"]), set())

    def test_canonical_projects_consolidated_without_splits(self) -> None:
        pu = pd.read_csv(ROOT / "data" / "processed" / "project_universe.csv", dtype=str, keep_default_na=False)
        cm_summary = pd.read_csv(ROOT / "data" / "processed" / "case_metrics.csv")
        ss = pd.read_csv(ROOT / "data" / "processed" / "stance_summary.csv")
        fs = pd.read_csv(ROOT / "data" / "processed" / "framing_summary.csv")

        self.assertTrue(set(pu["canonical_project_id"]).issubset(set(pu["project_id"])))
        self.assertEqual(int(cm_summary["project_id"].duplicated().sum()), 0)
        self.assertEqual(int(cm_summary["project_name"].duplicated().sum()), 0)

        # Punctuation and duplicate variants must be merged.
        aiib_rows = cm_summary[cm_summary["project_id"] == "P001"]
        self.assertEqual(len(aiib_rows), 1)
        self.assertEqual(int(aiib_rows.iloc[0]["total_documents"]), 32)

        balikpapan_rows = cm_summary[cm_summary["project_name"].str.contains("Balikpapan", na=False)]
        self.assertEqual(len(balikpapan_rows), 1)
        self.assertEqual(int(balikpapan_rows.iloc[0]["total_documents"]), 3)

        self.assertEqual(int(cm_summary["total_documents"].sum()), 762)
        self.assertEqual(int(ss["document_count"].sum()), 762)
        self.assertEqual(int(fs["document_count"].sum()), 762)

    def test_config_parameters_and_validation_checks(self) -> None:
        params = load_run_params(ROOT)
        self.assertEqual(params["random_seed"], 20260206)
        self.assertEqual(params["batch_size"], 20)
        self.assertFalse(params["overwrite_outputs"])

        checks = m07.run_validation(ROOT)
        failures = [c for c in checks if c["status"] == "fail"]
        self.assertEqual(failures, [])


if __name__ == "__main__":
    unittest.main()
