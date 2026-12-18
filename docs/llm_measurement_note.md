# LLM Measurement Note

The thesis uses an LLM-assisted content analysis workflow to code 762 articles
from Kompas, Tempo, and The Jakarta Post. The coded output is staged in
an offline source file and mirrored here as
`data/processed/coded_outputs.csv`.

## Measurement Targets

- Dominant frame
- Stance
- Narrative tier indicators derived from those labels

## Validation Artifacts Used for This Repo

- `LLM/validation_sample_100.csv`
- `LLM/validation_chatgpt.csv`
- `LLM/validation_claude.csv`
- `LLM/validation_gemini.csv`
- `LLM/inter_model_reliability_100_outputs/agreement_summary_100.csv`
- `LLM/inter_model_reliability_100_outputs/alignment_spotcheck_report.csv`

## Prompt Documentation in This Repo

- Primary coding prompt: `prompts/llm_coding_prompt.md`
- Cross-model validation prompt: `prompts/validation_prompt.md`

## Codebook Documentation in This Repo

- Frame definitions: `codebook/framing_codebook.md`
- Stance definitions: `codebook/stance_codebook.md`
- Narrative tier and perceived state-ness cue protocol:
  `codebook/tier_definitions.md`

## Inter-model Agreement Snapshot

Using the 100-article agreement summary:

- ChatGPT vs Claude: stance agreement 0.72, kappa 0.570
- ChatGPT vs Claude: frame agreement 0.81, kappa 0.736
- ChatGPT vs Gemini: stance agreement 0.52, kappa 0.292
- ChatGPT vs Gemini: frame agreement 0.46, kappa 0.203
- Claude vs Gemini: stance agreement 0.49, kappa 0.246

These results are mirrored in compact form in
`data/diagnostics/validation_summary.csv`.

## Model Provenance Note

- `data/processed/coded_outputs.csv` currently records `coder = final_thesis_labels` and `model_name = unspecified_llm_assisted_workflow` across all 762 rows because the offline thesis export omitted per-row model snapshot identifiers.
- The 100-article fixed-subset validation (`random_seed: 20260206`, `validation_sample_size: 100`) compared ChatGPT, Claude, and Gemini outputs, summarized in `data/diagnostics/validation_summary.csv`.
- `config/run_params.yml` aligns the scripted API replay path (`scripts/03_run_llm_coding.py`) with `llm_model: gpt-4.1`, `batch_size: 20`, `temperature: 0.0`, and `random_seed: 20260206` (matching `prompts/llm_coding_prompt.md` and `prompts/validation_prompt.md`).

## Current Limitation

This repo does not yet contain the offline full-text corpus or the per-row model snapshot log from the original interactive thesis run. `scripts/03_run_llm_coding.py` documents and implements the reproducible OpenAI API batch runner when an offline full-text corpus is supplied locally.
