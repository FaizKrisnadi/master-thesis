"""Hold the numbers quoted in the README to the committed outputs.

The README summarises the corpus, the validation set and the inter-model
agreement in a few lines. Those figures are the ones readers are most likely
to quote, so each one is checked against the table it came from.
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

import pandas as pd

from scripts.pipeline_utils import load_run_params

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")


def validation_details() -> dict[str, dict[str, str]]:
    summary = pd.read_csv(
        ROOT / "data" / "diagnostics" / "validation_summary.csv",
        dtype=str,
        keep_default_na=False,
    )
    parsed: dict[str, dict[str, str]] = {}
    for row in summary.itertuples(index=False):
        fields = dict(
            part.strip().split("=", 1) for part in row.details.split(";") if "=" in part
        )
        parsed[row.check_name] = fields
    return parsed


def percent(value: str) -> str:
    return f"{round(float(value) * 100)}%"


class TestReadmeConsistency(unittest.TestCase):
    def test_corpus_size_outlets_and_years(self) -> None:
        coded = pd.read_csv(
            ROOT / "data" / "processed" / "coded_outputs.csv",
            dtype=str,
            keep_default_na=False,
        )
        self.assertEqual(len(coded), 762)
        self.assertEqual(set(coded["outlet"]), {"Kompas", "Tempo", "The Jakarta Post"})
        years = coded["publish_date"].str.slice(0, 4)
        self.assertEqual((years.min(), years.max()), ("2013", "2024"))
        self.assertIn("Corpus: 762 unique articles, 2013 to 2024, from Kompas, Tempo, and The Jakarta Post", README)

    def test_frame_and_stance_labels(self) -> None:
        coded = pd.read_csv(
            ROOT / "data" / "processed" / "coded_outputs.csv",
            dtype=str,
            keep_default_na=False,
        )
        self.assertEqual(sorted(coded["frame_code"].unique()), ["F1", "F2", "F3", "F4", "F5"])
        self.assertEqual(sorted(coded["stance_code"].unique()), ["Neutral", "Opposed", "Supportive"])
        self.assertIn("assign one dominant frame, F1 to F5, and one stance, Supportive, Neutral, or Opposed", README)

    def test_validation_set_size_and_seed(self) -> None:
        params = load_run_params(ROOT)
        self.assertEqual(params["validation_sample_size"], 100)
        self.assertEqual(params["random_seed"], 20260206)
        self.assertIn("fixed 100-article set, fixed random seed 20260206", README)
        for name, fields in validation_details().items():
            self.assertEqual(fields["N"], "100", name)

    def test_agreement_figures_quoted_in_the_readme(self) -> None:
        details = validation_details()
        for check in ("chatgpt_claude_stance", "chatgpt_claude_frame"):
            fields = details[check]
            quoted = f"{percent(fields['percent_agreement'])} with kappa {fields['kappa']}"
            self.assertIn(quoted, README, check)
        gemini = [
            float(details[name]["percent_agreement"])
            for name in details
            if "gemini" in name
        ]
        self.assertEqual(len(gemini), 4)
        self.assertIn(f"{percent(min(gemini))} to {percent(max(gemini))}", README)
        self.assertIn("Gemini pairs lower, 46% to 52%", README)

    def test_repository_map_and_read_first_paths_exist(self) -> None:
        for section in ("Repository map", "Read this first"):
            block = README.split(f"## {section}", 1)[1].split("\n## ", 1)[0]
            targets = re.findall(r"\]\(([^)#]+)\)", block)
            self.assertGreater(len(targets), 0, section)
            for target in targets:
                self.assertTrue((ROOT / target).exists(), target)

    def test_relative_links_resolve(self) -> None:
        for target in re.findall(r"\]\(([^)#]+)\)", README):
            if "://" in target:
                continue
            self.assertTrue((ROOT / target).exists(), target)

    def test_citation_metadata_matches_the_readme(self) -> None:
        citation = (ROOT / "CITATION.cff").read_text(encoding="utf-8")
        url = re.search(r'repository-code:\s*"([^"]+)"', citation).group(1)
        self.assertEqual(url, "https://github.com/FaizKrisnadi/master-thesis")
        self.assertIn(url, README)


if __name__ == "__main__":
    unittest.main()
