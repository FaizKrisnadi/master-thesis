#!/usr/bin/env python3
"""Build and canonicalize the thesis project universe dataset."""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

try:
    from scripts.pipeline_utils import (
        PROJECT_UNIVERSE_COLUMNS,
        ensure_writable,
        has_real_files,
        load_paths_config,
        load_run_params,
        normalize_punctuation,
    )
except ImportError:  # pragma: no cover - direct script execution
    from pipeline_utils import (
        PROJECT_UNIVERSE_COLUMNS,
        ensure_writable,
        has_real_files,
        load_paths_config,
        load_run_params,
        normalize_punctuation,
    )


ROOT = Path(__file__).resolve().parents[1]

# Explicit parent-entity mapping consolidating spelling, punctuation, and
# sub-facet variants into canonical analytical cases while keeping every raw
# project_id row intact as a foreign-key target.
CANONICAL_ENTITY_GROUPS: dict[tuple[str, str], set[str]] = {
    ("P001", "Asian Infrastructure Investment Bank (AIIB)"): {"P001", "P003"},
    ("P008", "Balikpapan-Samarinda toll road"): {"P008", "P009"},
    ("P017", "Belt and Road Initiative (BRI)"): {
        "P014",
        "P015",
        "P016",
        "P017",
        "P018",
        "P020",
        "P021",
        "P147",
        "P148",
        "P149",
        "P190",
    },
    ("P029", "General"): {f"P{i:03d}" for i in range(29, 93)},
    ("P093", "General nickel industry & mining"): {"P093", "P094"},
    ("P106", "Morowali nickel industrial park (IMIP / GNI)"): {
        "P028",
        "P100",
        "P101",
        "P102",
        "P103",
        "P104",
        "P106",
        "P107",
        "P152",
        "P155",
        "P156",
        "P157",
        "P158",
        "P159",
        "P160",
        "P161",
        "P162",
        "P163",
        "P164",
        "P165",
        "P166",
        "P167",
        "P168",
        "P169",
        "P170",
        "P171",
        "P172",
        "P173",
        "P174",
        "P175",
        "P176",
        "P177",
        "P178",
        "P179",
        "P180",
        "P181",
        "P182",
        "P183",
        "P184",
        "P185",
        "P186",
        "P187",
        "P199",
        "P200",
        "P201",
        "P203",
        "P214",
    },
    ("P112", "Jakarta-Bandung HSR (Whoosh)"): {
        "P111",
        "P112",
        "P115",
        "P116",
        "P117",
        "P118",
        "P119",
        "P120",
        "P121",
        "P122",
        "P123",
        "P125",
        "P126",
        "P127",
        "P128",
        "P129",
        "P136",
        "P217",
        "P218",
        "P219",
        "P220",
        "P221",
        "P222",
        "P223",
        "P224",
    },
    ("P113", "Jakarta-Surabaya rail"): {"P113", "P114", "P130", "P131"},
    ("P133", "KCI Commuter Line trains (CRRC Sifang)"): {"P133", "P134", "P135"},
    ("P138", "Kalimantan Industrial Park Indonesia (KIHI)"): {"P137", "P138"},
    ("P145", "Mandalika tourism project"): {"P144", "P145"},
    ("P189", "National Slum Upgrading Program (Kotaku)"): {"P141", "P188", "P189"},
    ("P215", "Virtue Dragon nickel smelter (Konawe)"): {"P140", "P215"},
}

RAW_TO_CANONICAL: dict[str, tuple[str, str]] = {
    raw_id: canonical
    for canonical, raw_ids in CANONICAL_ENTITY_GROUPS.items()
    for raw_id in raw_ids
}


def canonicalize_project_universe(df: pd.DataFrame) -> pd.DataFrame:
    """Attach canonical_project_id and normalized canonical_project_name columns."""
    out = df.copy()
    canonical_ids: list[str] = []
    canonical_names: list[str] = []
    seen_norm_names: dict[str, str] = {}

    for row in out.itertuples(index=False):
        pid = str(row.project_id).strip()
        pname = normalize_punctuation(str(row.project_name))
        if pid in RAW_TO_CANONICAL:
            cid, cname = RAW_TO_CANONICAL[pid]
        else:
            norm_key = pname.lower()
            if norm_key in seen_norm_names:
                cid = seen_norm_names[norm_key]
            else:
                cid = pid
                seen_norm_names[norm_key] = pid
            cname = pname
        canonical_ids.append(cid)
        canonical_names.append(normalize_punctuation(cname))

    out["canonical_project_id"] = canonical_ids
    out["canonical_project_name"] = canonical_names
    return out[PROJECT_UNIVERSE_COLUMNS]


def run(root: Path = ROOT, overwrite: bool | None = None) -> Path:
    """Build project_universe.csv from offline sources or fail cleanly if absent."""
    paths = load_paths_config(root)
    params = load_run_params(root)
    allow_overwrite = bool(params.get("overwrite_outputs", False)) if overwrite is None else overwrite

    output_path = paths["processed_data_dir"] / "project_universe.csv"
    ensure_writable(output_path, allow_overwrite)

    raw_dir = paths["raw_data_dir"]
    external_dir = paths["external_data_dir"]
    if not has_real_files(raw_dir) and not has_real_files(external_dir):
        raise FileNotFoundError(
            "Offline project-universe source files (AidData/BKPM/CGIT/full corpus) are absent in "
            f"{raw_dir} and {external_dir}. See docs/data_access.md."
        )

    raise NotImplementedError(
        "Full offline rebuild from raw AidData/BKPM/CGIT sources is not packaged in the public repo; "
        "use canonicalize_project_universe() on an existing project_universe table."
    )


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
