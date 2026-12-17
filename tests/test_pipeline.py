"""Pipeline behavior, overwrite protection, parser, and batch-runner tests."""

from __future__ import annotations

import importlib
from pathlib import Path
import shutil
import tempfile
from types import SimpleNamespace
import unittest

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]

m01 = importlib.import_module("scripts.01_build_project_universe")
m02 = importlib.import_module("scripts.02_prepare_corpus_metadata")
m03 = importlib.import_module("scripts.03_run_llm_coding")
m04 = importlib.import_module("scripts.04_compute_cue_rates")
m05 = importlib.import_module("scripts.05_make_case_outputs")
m07 = importlib.import_module("scripts.07_validation_checks")


def _stage_workspace(tmp_dir: str) -> Path:
    tmp_root = Path(tmp_dir)
    for rel in ("config", "data", "prompts", "outputs"):
        shutil.copytree(ROOT / rel, tmp_root / rel)
    return tmp_root


class TestPipelineScripts(unittest.TestCase):
    def test_offline_scripts_fail_cleanly_without_truncating(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = _stage_workspace(tmp_dir)
            pu_path = tmp_root / "data" / "processed" / "project_universe.csv"
            cm_path = tmp_root / "data" / "processed" / "corpus_metadata.csv"
            co_path = tmp_root / "data" / "processed" / "coded_outputs.csv"

            pu_before = pu_path.read_bytes()
            cm_before = cm_path.read_bytes()
            co_before = co_path.read_bytes()

            with self.assertRaises(FileNotFoundError):
                m01.run(root=tmp_root, overwrite=True)
            with self.assertRaises(FileNotFoundError):
                m02.run(root=tmp_root, overwrite=True)
            with self.assertRaises(FileNotFoundError):
                m03.run(root=tmp_root, overwrite=True)

            self.assertEqual(pu_path.read_bytes(), pu_before)
            self.assertEqual(cm_path.read_bytes(), cm_before)
            self.assertEqual(co_path.read_bytes(), co_before)

    def test_overwrite_outputs_false_is_enforced_and_regeneration_matches(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = _stage_workspace(tmp_dir)

            with self.assertRaises(FileExistsError):
                m04.run(root=tmp_root)
            with self.assertRaises(FileExistsError):
                m05.run(root=tmp_root)
            with self.assertRaises(FileExistsError):
                m07.run(root=tmp_root, write_diagnostics=True)

            stance_path, frame_path = m04.run(root=tmp_root, overwrite=True)
            case_path = m05.run(root=tmp_root, overwrite=True)
            m07.run(root=tmp_root, overwrite=True, write_diagnostics=True)

            self.assertEqual(
                stance_path.read_text(encoding="utf-8"),
                (ROOT / "data" / "processed" / "stance_summary.csv").read_text(encoding="utf-8"),
            )
            self.assertEqual(
                frame_path.read_text(encoding="utf-8"),
                (ROOT / "data" / "processed" / "framing_summary.csv").read_text(encoding="utf-8"),
            )
            self.assertEqual(
                case_path.read_text(encoding="utf-8"),
                (ROOT / "data" / "processed" / "case_metrics.csv").read_text(encoding="utf-8"),
            )

            val_df = pd.read_csv(tmp_root / "data" / "diagnostics" / "validation_summary.csv")
            self.assertIn("inter_model_reliability_100", set(val_df["run_id"]))
            self.assertIn("pipeline_integrity", set(val_df["run_id"]))

    def test_factiva_parser_fixes_wordcount_rubric_wrapped_title_and_shift(self) -> None:
        sample_blocks = (
            "{\\rtf1\\ansi\n"
            "Opini\\par\n"
            "Mengapa Perusahaan Teknologi China Makin Agresif?\\par\n"
            "20 June 2024\\par\n"
            "Kompas.id\\par\n"
            "ANDREAS MARYOTO\\par\n"
            "1,209 words\\par\n"
            "Body text one.\\par\n"
            "Document KOMPID0020240620ek6k00001\\par\n"
            "Building a community with shared\\par\n"
            "future\\par\n"
            "15 May 2024\\par\n"
            "The Jakarta Post\\par\n"
            "1,112 words\\par\n"
            "Body text two.\\par\n"
            "Document JKPOST0020240515ek5f00002\\par\n"
            "}"
        )
        with tempfile.TemporaryDirectory() as tmp_dir:
            rtf_path = Path(tmp_dir) / "sample.rtf"
            rtf_path.write_text(sample_blocks, encoding="utf-8")
            df = m02.parse_factiva_rtf_files([rtf_path])

        self.assertEqual(len(df), 2)
        self.assertEqual(df.iloc[0]["document_id"], "KOMPID0020240620ek6k00001")
        self.assertEqual(df.iloc[0]["outlet"], "Kompas")
        self.assertEqual(df.iloc[0]["publish_date"], "2024-06-20")
        self.assertEqual(df.iloc[0]["title"], "Mengapa Perusahaan Teknologi China Makin Agresif?")
        self.assertEqual(df.iloc[0]["author"], "ANDREAS MARYOTO")

        self.assertEqual(df.iloc[1]["document_id"], "JKPOST0020240515ek5f00002")
        self.assertEqual(df.iloc[1]["outlet"], "The Jakarta Post")
        self.assertEqual(df.iloc[1]["publish_date"], "2024-05-15")
        self.assertEqual(df.iloc[1]["title"], "Building a community with shared future")
        self.assertEqual(df.iloc[1]["author"], "")

        title, author = m02.clean_title_and_author(
            "Opini",
            "Mengapa Perusahaan Teknologi China Makin Agresif? ANDREAS MARYOTO 1,209 words",
        )
        self.assertEqual(title, "Mengapa Perusahaan Teknologi China Makin Agresif?")
        self.assertEqual(author, "ANDREAS MARYOTO")

    def test_llm_batch_runner_with_mock_client(self) -> None:
        class FakeResponses:
            def create(self, **kwargs: object) -> SimpleNamespace:
                return SimpleNamespace(
                    output_text=(
                        "| Doc_ID | Date | Outlet | Project_Name | Stance | Frame_ID | Reasoning |\n"
                        "| --- | --- | --- | --- | --- | --- | --- |\n"
                        "| DOC1 | 2024-01-10 | Kompas.id | Whoosh | Supportive | F1 | Highlights job creation and connectivity. |\n"
                    )
                )

        fake_client = SimpleNamespace(responses=FakeResponses())
        corpus_df = pd.DataFrame(
            [
                {
                    "document_id": "DOC1",
                    "project_id": "P112",
                    "publish_date": "2024-01-10",
                    "outlet": "Kompas.id",
                    "full_text": "Article text about Whoosh.",
                }
            ]
        )
        prompt_text = m03.load_coding_prompt(ROOT / "prompts" / "llm_coding_prompt.md")
        out_df = m03.run_coding_batches(
            corpus_df=corpus_df,
            prompt_text=prompt_text,
            model="gpt-4.1",
            batch_size=20,
            temperature=0.0,
            client=fake_client,
        )
        self.assertEqual(len(out_df), 1)
        self.assertEqual(out_df.iloc[0]["model_name"], "gpt-4.1")
        self.assertEqual(out_df.iloc[0]["outlet"], "Kompas")
        self.assertEqual(out_df.iloc[0]["stance_code"], "Supportive")
        self.assertEqual(out_df.iloc[0]["frame_code"], "F1")

    def test_figure_generation_if_matplotlib_installed(self) -> None:
        try:
            m06 = importlib.import_module("scripts.06_make_figures")
        except ImportError:
            self.skipTest("matplotlib not installed in current test Python")

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = _stage_workspace(tmp_dir)
            paths = m06.run(root=tmp_root, overwrite=False)
            self.assertEqual(len(paths), 3)
            for p in paths:
                self.assertTrue(p.exists())
                self.assertGreater(p.stat().st_size, 1000)
            with self.assertRaises(FileExistsError):
                m06.run(root=tmp_root, overwrite=False)


if __name__ == "__main__":
    unittest.main()
