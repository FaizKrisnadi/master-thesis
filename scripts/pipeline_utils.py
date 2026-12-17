#!/usr/bin/env python3
"""Shared configuration, schema, normalization, and safety helpers for the thesis pipeline."""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Any

try:
    import yaml  # type: ignore
except ImportError:  # pragma: no cover - fallback for minimal Python environments
    yaml = None


PROJECT_UNIVERSE_COLUMNS = [
    "project_id",
    "project_name",
    "canonical_project_id",
    "canonical_project_name",
    "source",
    "country",
    "year",
    "status",
    "notes",
]

CORPUS_METADATA_COLUMNS = [
    "document_id",
    "project_id",
    "project_name",
    "publish_date",
    "outlet",
    "title",
    "author",
]

CODED_OUTPUTS_COLUMNS = [
    "document_id",
    "project_id",
    "project_name",
    "publish_date",
    "outlet",
    "stance_code",
    "frame_code",
    "reasoning",
    "coder",
    "model_name",
]

STANCE_SUMMARY_COLUMNS = [
    "project_id",
    "project_name",
    "stance_code",
    "document_count",
    "share",
]

FRAMING_SUMMARY_COLUMNS = [
    "project_id",
    "project_name",
    "frame_code",
    "document_count",
    "share",
]

CASE_METRICS_COLUMNS = [
    "project_id",
    "project_name",
    "total_documents",
    "first_date",
    "last_date",
    "dominant_stance",
    "dominant_frame",
    "supportive_share",
    "neutral_share",
    "opposed_share",
]

TERM_HIT_COLUMNS = ["cue_family", "term", "article_hits", "total_occurrences"]
UNMATCHED_IDS_COLUMNS = ["source_record_id", "source_name", "reason"]
VALIDATION_SUMMARY_COLUMNS = ["run_id", "check_name", "status", "details"]

ALLOWED_STANCES = ("Supportive", "Neutral", "Opposed")
ALLOWED_FRAMES = ("F1", "F2", "F3", "F4", "F5")
CANONICAL_OUTLETS = ("Kompas", "Tempo", "The Jakarta Post")

OUTLET_NORMALIZATION_MAP = {
    "kompas": "Kompas",
    "kompas.id": "Kompas",
    "kompas.com": "Kompas",
    "tempo": "Tempo",
    "koran tempo": "Tempo",
    "tempo.co": "Tempo",
    "tempo magazine": "Tempo",
    "the jakarta post": "The Jakarta Post",
    "jakarta post": "The Jakarta Post",
}


def _parse_flat_yaml(text: str) -> dict[str, Any]:
    """Parse simple flat key: value YAML when PyYAML is not installed."""
    result: dict[str, Any] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip()
        value = value.strip()
        if value.startswith(("'", '"')) and value.endswith(("'", '"')) and len(value) >= 2:
            value = value[1:-1]
        elif value.lower() == "true":
            result[key] = True
            continue
        elif value.lower() == "false":
            result[key] = False
            continue
        elif value.lower() in {"null", "~", ""}:
            result[key] = None
            continue
        else:
            try:
                result[key] = int(value)
                continue
            except ValueError:
                try:
                    result[key] = float(value)
                    continue
                except ValueError:
                    pass
        result[key] = value
    return result


def load_yaml_file(path: Path) -> dict[str, Any]:
    """Load a YAML mapping file using PyYAML when available."""
    text = path.read_text(encoding="utf-8")
    if yaml is not None:
        data = yaml.safe_load(text) or {}
    else:
        data = _parse_flat_yaml(text)
    if not isinstance(data, dict):
        raise ValueError(f"Expected YAML mapping in {path}, got {type(data).__name__}")
    return data


def load_paths_config(root: Path, paths_file: Path | None = None) -> dict[str, Path | None]:
    """Load config/paths.yml if present, falling back to repository-relative paths."""
    cfg_path = paths_file if paths_file is not None else root / "config" / "paths.yml"
    defaults: dict[str, Path | None] = {
        "project_root": root,
        "raw_data_dir": root / "data" / "raw",
        "external_data_dir": root / "data" / "external",
        "processed_data_dir": root / "data" / "processed",
        "diagnostics_dir": root / "data" / "diagnostics",
        "outputs_dir": root / "outputs",
        "corpus_export_dir": None,
        "interview_notes_dir": None,
    }
    if not cfg_path.exists():
        return defaults

    raw_cfg = load_yaml_file(cfg_path)
    resolved = dict(defaults)
    for key in defaults:
        val = raw_cfg.get(key)
        if val is None or str(val).strip() == "":
            continue
        candidate = Path(str(val))
        if not candidate.is_absolute():
            candidate = (root / candidate).resolve()
        resolved[key] = candidate
    return resolved


def load_run_params(root: Path, params_file: Path | None = None) -> dict[str, Any]:
    """Load config/run_params.yml with safe defaults."""
    cfg_path = params_file if params_file is not None else root / "config" / "run_params.yml"
    defaults: dict[str, Any] = {
        "project_name": "master-thesis",
        "sample_size": 0,
        "validation_sample_size": 100,
        "random_seed": 20260206,
        "llm_model": "gpt-4.1",
        "batch_size": 20,
        "temperature": 0.0,
        "min_validation_share": 0.1,
        "overwrite_outputs": False,
    }
    if not cfg_path.exists():
        return defaults
    loaded = load_yaml_file(cfg_path)
    merged = dict(defaults)
    merged.update(loaded)
    return merged


def ensure_writable(path: Path, overwrite: bool) -> None:
    """Enforce overwrite_outputs before modifying or truncating any existing file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and not overwrite:
        raise FileExistsError(
            f"Refusing to overwrite existing output {path} because overwrite_outputs is false "
            "in config/run_params.yml (pass --overwrite or set overwrite_outputs: true)."
        )


def normalize_punctuation(text: str) -> str:
    """Normalize Unicode dashes, quotes, and redundant whitespace."""
    normalized = unicodedata.normalize("NFKC", str(text))
    replacements = {
        "\u2013": "-",
        "\u2014": "-",
        "\u2212": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
    }
    for src, dst in replacements.items():
        normalized = normalized.replace(src, dst)
    return re.sub(r"\s+", " ", normalized).strip()


def normalize_outlet(outlet: str) -> str:
    """Map Factiva sub-outlet names to the three canonical thesis outlets."""
    cleaned = normalize_punctuation(outlet)
    return OUTLET_NORMALIZATION_MAP.get(cleaned.lower(), cleaned)


def has_real_files(directory: Path | None) -> bool:
    """Return True if a directory exists and contains files other than .gitkeep."""
    if directory is None or not directory.exists() or not directory.is_dir():
        return False
    return any(p.is_file() and p.name != ".gitkeep" for p in directory.iterdir())


def attach_canonical_projects(coded_df: Any, universe_df: Any | None) -> Any:
    """Map raw project_id values onto canonical_project_id and canonical_project_name."""
    out = coded_df.copy()
    if (
        universe_df is not None
        and "canonical_project_id" in universe_df.columns
        and "canonical_project_name" in universe_df.columns
    ):
        id_map = dict(zip(universe_df["project_id"], universe_df["canonical_project_id"]))
        name_map = dict(zip(universe_df["project_id"], universe_df["canonical_project_name"]))
        out["canonical_project_id"] = out["project_id"].map(id_map).fillna(out["project_id"])
        out["canonical_project_name"] = out["project_id"].map(name_map).fillna(
            out["project_name"].map(normalize_punctuation)
        )
    else:
        out["canonical_project_id"] = out["project_id"]
        out["canonical_project_name"] = out["project_name"].map(normalize_punctuation)
    return out
