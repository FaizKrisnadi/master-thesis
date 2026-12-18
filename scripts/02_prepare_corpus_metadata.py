#!/usr/bin/env python3
"""Prepare corpus metadata from offline Factiva RTF exports."""

from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path
import re

import pandas as pd

try:
    from scripts.pipeline_utils import (
        CORPUS_METADATA_COLUMNS,
        ensure_writable,
        has_real_files,
        load_paths_config,
        load_run_params,
        normalize_outlet,
        normalize_punctuation,
    )
except ImportError:  # pragma: no cover - direct script execution
    from pipeline_utils import (
        CORPUS_METADATA_COLUMNS,
        ensure_writable,
        has_real_files,
        load_paths_config,
        load_run_params,
        normalize_outlet,
        normalize_punctuation,
    )


ROOT = Path(__file__).resolve().parents[1]

SECTION_RUBRICS = {
    "ekonomi",
    "humaniora",
    "internasional",
    "investigasi",
    "kesra",
    "nasional",
    "nusantara",
    "opini",
    "politik & hukum",
    "riset",
    "sosok",
    "taja",
    "tajuk",
    "wawancara",
}

WORD_COUNT_RE = re.compile(r"\b[\d,]+\s+words\b", re.IGNORECASE)
FACTIVA_DOC_RE = re.compile(r"Document\s+([A-Z0-9]{20,30})", re.IGNORECASE)
BYLINE_ALLCAPS_TAIL_RE = re.compile(
    r"^(?P<headline>.+?)\s+(?P<author>[A-Z]{2,}(?:\s+[A-Z]{2,})*(?:,\s*[A-Z]{2,}(?:\s+[A-Z]{2,})*)*)$"
)
BYLINE_POST_RE = re.compile(r"^(?P<author>.+?,\s*The Jakarta Post.*)$", re.IGNORECASE)


def strip_rtf(rtf_text: str) -> str:
    """Convert raw RTF content into plain lines without external dependencies."""
    if not rtf_text.lstrip().startswith("{\\rtf"):
        return rtf_text
    text = re.sub(
        r"\{\\(?:fonttbl|colortbl|stylesheet|info|\*[^{}]*)[^{}]*\}",
        " ",
        rtf_text,
    )
    text = text.replace("\\par", "\n").replace("\\line", "\n")
    text = re.sub(r"\\'[0-9a-fA-F]{2}", " ", text)
    text = re.sub(r"\\[a-zA-Z]+-?\d* ?", "", text)
    text = text.replace("{", "").replace("}", "")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def strip_word_count(text: str) -> str:
    """Remove Factiva trailing word counts such as '1,209 words'."""
    cleaned = WORD_COUNT_RE.sub("", normalize_punctuation(text))
    return re.sub(r"\s+", " ", cleaned).strip(" ,;-")


def clean_title_and_author(
    title: str,
    author: str,
    title_continuations: list[str] | None = None,
) -> tuple[str, str]:
    """Separate section rubrics, full headlines, bylines, and word counts."""
    clean_title = strip_word_count(title)
    clean_author = strip_word_count(author)

    # Merge explicit multi-line headline wraps before inspecting bylines.
    if title_continuations:
        joined = " ".join(strip_word_count(part) for part in title_continuations if strip_word_count(part))
        if joined:
            clean_title = f"{clean_title} {joined}".strip()

    # Handle Kompas-style rubric-in-title where headline + ALLCAPS author sit in author.
    if clean_title.lower() in SECTION_RUBRICS and clean_author:
        match = BYLINE_ALLCAPS_TAIL_RE.match(clean_author)
        if match:
            return normalize_punctuation(match.group("headline")), normalize_punctuation(
                match.group("author")
            )
        return clean_author, ""

    # If author is clearly a single-word/short lowercase continuation rather than a byline, append it.
    if clean_author and not BYLINE_POST_RE.match(clean_author):
        first_token = clean_author.split()[0]
        if first_token.islower() or clean_title.endswith((",", ":", "is", "Is", "to", "for", "of")):
            clean_title = f"{clean_title} {clean_author}".strip()
            clean_author = ""

    return normalize_punctuation(clean_title), normalize_punctuation(clean_author)


def normalize_publish_date(raw_date: str) -> str:
    """Normalize common Factiva date strings to ISO YYYY-MM-DD."""
    text = normalize_punctuation(raw_date)
    for fmt in ("%Y-%m-%d", "%d %B %Y", "%d %b %Y", "%B %d, %Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return text


def parse_factiva_record(block_text: str) -> dict[str, str] | None:
    """Parse one Factiva article block, binding document_id strictly to its own metadata."""
    lines = [normalize_punctuation(line) for line in block_text.splitlines() if line.strip()]
    if not lines:
        return None

    doc_match = FACTIVA_DOC_RE.search(block_text)
    if not doc_match:
        return None
    document_id = doc_match.group(1)

    word_idx = next((idx for idx, line in enumerate(lines) if WORD_COUNT_RE.search(line)), None)
    if word_idx is None:
        return None

    header_lines = lines[:word_idx]
    if not header_lines:
        return None

    # Locate publish_date and outlet lines inside the same block header.
    date_idx = None
    for idx, line in enumerate(header_lines):
        parsed = normalize_publish_date(line)
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", parsed):
            date_idx = idx
            break

    publish_date = normalize_publish_date(header_lines[date_idx]) if date_idx is not None else ""
    outlet_raw = header_lines[date_idx + 1] if date_idx is not None and date_idx + 1 < len(header_lines) else ""
    outlet = normalize_outlet(outlet_raw) if outlet_raw else ""

    title_slice = header_lines[:date_idx] if date_idx is not None else header_lines[:1]
    if title_slice and title_slice[0].lower() in SECTION_RUBRICS and len(title_slice) > 1:
        title_slice = title_slice[1:]

    title = " ".join(title_slice)
    byline_candidates = [
        line
        for line in header_lines[(date_idx + 2) if date_idx is not None else 1 :]
        if not line.lower().startswith(("english", "indonesian", "copyright"))
    ]
    author = byline_candidates[0] if byline_candidates else ""
    clean_title, clean_author = clean_title_and_author(title, author)

    return {
        "document_id": document_id,
        "project_id": "",
        "project_name": "",
        "publish_date": publish_date,
        "outlet": outlet,
        "title": clean_title,
        "author": clean_author,
    }


def _split_factiva_blocks(plain: str) -> list[str]:
    """Split plain Factiva text into blocks terminated by 'Document <ID>'."""
    blocks: list[str] = []
    current: list[str] = []
    for line in plain.splitlines():
        current.append(line)
        if FACTIVA_DOC_RE.search(line):
            blocks.append("\n".join(current))
            current = []
    if current:
        blocks.append("\n".join(current))
    return blocks


def parse_factiva_rtf_files(rtf_paths: list[Path]) -> pd.DataFrame:
    """Parse one or more Factiva RTF exports into the canonical corpus_metadata schema."""
    records: list[dict[str, str]] = []
    for path in sorted(rtf_paths):
        plain = strip_rtf(path.read_text(encoding="utf-8", errors="replace"))
        for block in _split_factiva_blocks(plain):
            parsed = parse_factiva_record(block)
            if parsed is not None:
                records.append(parsed)
    return pd.DataFrame(records, columns=CORPUS_METADATA_COLUMNS)


def run(root: Path = ROOT, overwrite: bool | None = None) -> Path:
    """Parse offline Factiva RTF exports into corpus_metadata.csv or fail cleanly."""
    paths = load_paths_config(root)
    params = load_run_params(root)
    allow_overwrite = bool(params.get("overwrite_outputs", False)) if overwrite is None else overwrite

    output_path = paths["processed_data_dir"] / "corpus_metadata.csv"
    ensure_writable(output_path, allow_overwrite)

    candidates = [p for p in (paths.get("corpus_export_dir"), paths.get("raw_data_dir")) if p is not None]
    rtf_files: list[Path] = []
    for directory in candidates:
        if directory.exists() and directory.is_dir():
            rtf_files.extend(sorted(directory.rglob("*.rtf")))

    if not rtf_files:
        hint = ", ".join(str(p) for p in candidates) if candidates else "config/paths.yml:corpus_export_dir"
        if not any(has_real_files(p) for p in candidates):
            raise FileNotFoundError(
                "Offline raw Factiva RTF exports are absent (checked: "
                f"{hint}). See docs/rebuild_corpus.md and docs/data_access.md."
            )
        raise FileNotFoundError(f"No .rtf export files found under: {hint}")

    df = parse_factiva_rtf_files(rtf_files)
    df.to_csv(output_path, index=False)
    print(f"Wrote {len(df)} metadata rows to {output_path}")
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
