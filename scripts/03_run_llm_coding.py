#!/usr/bin/env python3
"""Run LLM-assisted frame and stance coding via the OpenAI API."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
from typing import Any

import pandas as pd

try:
    from scripts.pipeline_utils import (
        ALLOWED_FRAMES,
        ALLOWED_STANCES,
        CODED_OUTPUTS_COLUMNS,
        ensure_writable,
        load_paths_config,
        load_run_params,
        normalize_outlet,
        normalize_punctuation,
    )
except ImportError:  # pragma: no cover - direct script execution
    from pipeline_utils import (
        ALLOWED_FRAMES,
        ALLOWED_STANCES,
        CODED_OUTPUTS_COLUMNS,
        ensure_writable,
        load_paths_config,
        load_run_params,
        normalize_outlet,
        normalize_punctuation,
    )


ROOT = Path(__file__).resolve().parents[1]
PROMPT_PATH = ROOT / "prompts" / "llm_coding_prompt.md"


def load_coding_prompt(prompt_path: Path = PROMPT_PATH) -> str:
    """Extract the canonical prompt block from prompts/llm_coding_prompt.md."""
    text = prompt_path.read_text(encoding="utf-8")
    match = re.search(r"## Canonical Prompt Text\s+```text\s+(.*?)```", text, re.DOTALL)
    if match:
        return match.group(1).strip()
    return text.strip()


def parse_markdown_table_response(markdown_text: str) -> list[dict[str, str]]:
    """Parse a 7-column Markdown table returned by the coding prompt."""
    rows: list[dict[str, str]] = []
    for raw_line in markdown_text.splitlines():
        line = raw_line.strip()
        if not line or "|" not in line:
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if len(cells) != 7:
            continue
        if cells[0].lower() in {"doc_id", "document_id"} or set("".join(cells)) <= {"-", ":"}:
            continue
        doc_id, publish_date, outlet, project_name, stance_code, frame_code, reasoning = cells
        if stance_code not in ALLOWED_STANCES:
            raise ValueError(f"Invalid stance_code {stance_code!r} for {doc_id}")
        if frame_code not in ALLOWED_FRAMES:
            raise ValueError(f"Invalid frame_code {frame_code!r} for {doc_id}")
        rows.append(
            {
                "document_id": doc_id,
                "project_name": normalize_punctuation(project_name),
                "publish_date": publish_date,
                "outlet": normalize_outlet(outlet),
                "stance_code": stance_code,
                "frame_code": frame_code,
                "reasoning": normalize_punctuation(reasoning),
            }
        )
    return rows


def run_coding_batches(
    corpus_df: pd.DataFrame,
    prompt_text: str,
    model: str,
    batch_size: int = 20,
    temperature: float = 0.0,
    client: Any | None = None,
) -> pd.DataFrame:
    """Classify full-text corpus rows in deterministic batches using OpenAI."""
    if client is None:
        from openai import OpenAI  # type: ignore

        api_key = os.environ.get("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY environment variable is required to run API coding.")
        client = OpenAI(api_key=api_key)

    required_input_cols = {"document_id", "publish_date", "outlet", "full_text"}
    missing = required_input_cols - set(corpus_df.columns)
    if missing:
        raise ValueError(f"Input full-text corpus is missing required columns: {sorted(missing)}")

    coded_rows: list[dict[str, str]] = []
    project_lookup = (
        dict(zip(corpus_df["document_id"], corpus_df["project_id"]))
        if "project_id" in corpus_df.columns
        else {}
    )

    for start in range(0, len(corpus_df), batch_size):
        batch = corpus_df.iloc[start : start + batch_size]
        batch_csv = batch[["document_id", "publish_date", "outlet", "full_text"]].to_csv(index=False)
        response = client.responses.create(
            model=model,
            temperature=temperature,
            instructions=prompt_text,
            input=f"Process this batch of {len(batch)} rows:\n\n{batch_csv}",
        )
        parsed = parse_markdown_table_response(response.output_text)
        for item in parsed:
            coded_rows.append(
                {
                    "document_id": item["document_id"],
                    "project_id": str(project_lookup.get(item["document_id"], "")),
                    "project_name": item["project_name"],
                    "publish_date": item["publish_date"],
                    "outlet": item["outlet"],
                    "stance_code": item["stance_code"],
                    "frame_code": item["frame_code"],
                    "reasoning": item["reasoning"],
                    "coder": "openai_api_runner",
                    "model_name": model,
                }
            )

    return pd.DataFrame(coded_rows, columns=CODED_OUTPUTS_COLUMNS)


def _find_full_text_input(paths: dict[str, Path | None]) -> Path | None:
    candidates: list[Path] = []
    for key in ("raw_data_dir", "corpus_export_dir", "external_data_dir"):
        base = paths.get(key)
        if base is not None:
            candidates.append(base / "full_text_corpus.csv")
    return next((p for p in candidates if p.exists() and p.is_file()), None)


def run(root: Path = ROOT, overwrite: bool | None = None) -> Path:
    """Run batch LLM coding when offline full-text input exists, else fail cleanly."""
    paths = load_paths_config(root)
    params = load_run_params(root)
    allow_overwrite = bool(params.get("overwrite_outputs", False)) if overwrite is None else overwrite

    output_path = paths["processed_data_dir"] / "coded_outputs.csv"
    ensure_writable(output_path, allow_overwrite)

    input_path = _find_full_text_input(paths)
    if input_path is None:
        raise FileNotFoundError(
            "Offline full-text corpus (full_text_corpus.csv) is absent in data/raw/, "
            "data/external/, or corpus_export_dir. Public repo omits full article texts; "
            "see docs/data_access.md and docs/llm_measurement_note.md."
        )

    corpus_df = pd.read_csv(input_path)
    sample_size = int(params.get("sample_size", 0) or 0)
    if sample_size > 0:
        corpus_df = corpus_df.sample(n=min(sample_size, len(corpus_df)), random_state=int(params["random_seed"]))

    prompt_text = load_coding_prompt(root / "prompts" / "llm_coding_prompt.md")
    result_df = run_coding_batches(
        corpus_df=corpus_df,
        prompt_text=prompt_text,
        model=str(params["llm_model"]),
        batch_size=int(params["batch_size"]),
        temperature=float(params["temperature"]),
    )
    result_df.to_csv(output_path, index=False)
    print(f"Wrote {len(result_df)} coded rows to {output_path}")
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
