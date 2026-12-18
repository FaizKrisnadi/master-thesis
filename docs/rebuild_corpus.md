# Rebuild Corpus

This public-safe repository does not distribute the raw corpus export files. The
notes below describe the rebuild chain conceptually so the workflow remains
documented without redistributing licensed source text.

## Current Rebuild Chain

1. Export article batches from the corpus source system as `.rtf` files.
2. Store the raw exports without editing them.
3. Parse and clean the exports into a tabular corpus file.
4. Deduplicate and normalize metadata into a cleaned corpus table.
5. Join the cleaned corpus to the coding workflow that produces the article
   coding outputs.

## What Is Already Preserved

- Public metadata table: `data/processed/corpus_metadata.csv`
- Final coded corpus: `data/processed/coded_outputs.csv`
- Public-safe summaries and diagnostics under `data/processed/` and
  `data/diagnostics/`

## Remaining Gap & Known Metadata Audit Notes

The offline `.rtf` corpus exports required to re-run `scripts/02_prepare_corpus_metadata.py` are not distributed in this public repository. A Factiva RTF/block parser with headline-continuation, rubric-separation, word-count stripping, and strict block-level `document_id` binding is now implemented in `scripts/02_prepare_corpus_metadata.py`, and fails cleanly with `FileNotFoundError` when raw `.rtf` exports are absent.

Auditing the committed `data/processed/corpus_metadata.csv` against `data/processed/coded_outputs.csv` identifies known upstream parsing artifacts that require re-running against the offline `.rtf` exports:

- `corpus_metadata.csv` contains 785 rows vs 762 coded rows (32 metadata-only rows with blank `project_id`, and 9 coded rows recorded in `data/diagnostics/unmatched_ids.csv`).
- Some Factiva headers leaked word counts (`N,NNN words`) or wrapped title tails into `author`, or placed section rubrics (`Opini`, `Ekonomi`, `Riset`, etc.) in `title`.
- Four overlapping rows have 1-11 day `publish_date` differences vs `coded_outputs.csv`, while sub-outlet labels (`Koran Tempo`, `Tempo.co`, `Tempo Magazine`, `Kompas.id`, `Kompas.com`) normalize cleanly to `Tempo` and `Kompas`.
