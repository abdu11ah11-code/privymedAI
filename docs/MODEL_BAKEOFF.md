# Model bake-off for the 19-type schema (PKLI upgrade P3)

**Status: 2026-12-18. eval-v2 run once (E-020). Owner's choice (2026-12-18): OpenMed PII Small hybrid as model v2.0 (`docs/MODEL_CHOICE.md`).** Candidate facts come from the public model cards (links), read 2026-12-17; where a card does not say, this file says NOT STATED. Nothing here is a result until a committed script produces it.

## Question

Which on-premises model should detect the 19 types of `docs/CATEGORIES_V2.md` for PKLI? The plan (https://claude.ai/artifact/YZeKVCjEQzejSwSm6PmPXR) asks for a fair comparison of strong open models that run fully inside the hospital, choosing by missed identifiers first, then false redactions, then speed and memory.

## Candidates

| Candidate | Size | Licence | Fits 6 GB to fine-tune? | ONNX | Card |
|---|---|---|---|---|---|
| Our RoBERTa-base recipe (baseline, P2 step 5) | 125M | MIT (roberta-base) | yes (v2: 3.7 GiB peak, 556 s, E-017) | yes (our exporter) | — |
| Our DeBERTa-v3-base recipe | 184M | MIT | yes (trained in v1) | yes (our exporter, v1) | — |
| OpenMed PII SuperClinical Small | 44M (card); hub metadata says 0.1B | Apache-2.0 | expected yes, NOT MEASURED | NOT STATED (exporter to be tried) | [card](https://huggingface.co/OpenMed/OpenMed-PII-SuperClinical-Small-44M-v1) |
| OpenMed PII SuperClinical Large | 434M (deberta-v3-large) | Apache-2.0 | uncertain: NOT MEASURED; may need batch 1-2, gradient checkpointing | NOT STATED | [card](https://huggingface.co/openmed/OpenMed-PII-SuperClinical-Large-434M-v1) |
| mmBERT-base (multilingual, Urdu candidate) | 307M (110M non-embedding), 8,192-token context, Gemma 2 tokenizer | MIT | expected yes, NOT MEASURED | NOT STATED | [card](https://huggingface.co/jhu-clsp/mmBERT-base) |
| OpenAI Privacy Filter | 1.5B total, 50M active (card; hub metadata says 1B), MoE, 128k context | Apache-2.0 | full fine-tuning: likely not (weights plus optimizer state exceed 6 GB, estimate, NOT MEASURED); adapter tuning to be checked | NOT STATED | [card](https://huggingface.co/openai/privacy-filter) |
| GLiNER-PII (zero-shot helper only) | knowledgator large: size NOT STATED; nvidia: 570M | Apache-2.0 / NVIDIA Open Model License | not fine-tuned (zero-shot) | knowledgator: ONNX files listed | [knowledgator](https://huggingface.co/knowledgator/gliner-pii-large-v1.0), [nvidia](https://huggingface.co/nvidia/gliner-PII) |

Notes from the cards: OpenMed's label count is inconsistent on its own card (54, 47 or 53 types); Privacy Filter has 8 coarse categories; mmBERT's card shows no token-classification example; the GLiNER cards report F1 0.70 to 0.87 on public PII sets. None was trained on Pakistani formats. Every fine-tuned candidate gets a new 37-label head (O plus B/I for 19 types) and the same v2 train data.

## Protocol (as planned before the run; the frozen version is the pre-registration below)

1. **Train** each fine-tuned candidate on v2 train with the same windowing; choose the epoch on v2 dev only. Hyper-parameters fixed per candidate before training, from the card or the v1 recipe; at most one dev-guided change, recorded.
2. **Score on v2 dev** for every candidate, alone and inside the hybrid with `regex_v2`: per type strict F1, missed identifier characters, false redactions.
3. **Speed and memory** with `scripts/benchmark_scale.py` (CPU and GPU, 3 rounds).
4. **Pre-registration:** before eval-v2 is opened, this section gets the final candidate list, the commit of every checkpoint and the decision rule, in a commit of its own.
5. **eval-v2, once:** all candidates together, one run, after `verify_manifest()` on `data/manifests/v2.json`. No change after that run.
6. **Decision rule (as pre-registered):** lowest missed identifier characters on eval-v2 over the types redacted by default; a candidate within 10% of the best that is at least 2x faster on CPU may be preferred; ties broken by false redactions. The owner decides.

## Dev results (before the eval-v2 run)

- `regex_v2` (rules only): strict F1 0.893 (E-016).
- RoBERTa recipe on v2, model alone: strict F1 0.931, 375 of 163,495 gold characters missed (0.23%); weak on GOV_ID, FINANCIAL, EMAIL and GROUP, where the rules are strong (E-017).
- Hybrid v2 (RoBERTa v2 + `regex_v2` + rule G): strict F1 0.965, 298 gold characters missed (0.18%); weakest GROUP 0.643, OCCUPATION 0.789, LOCATION 0.921 (E-018). Every fine-tuned candidate is also scored inside this hybrid.

- Dev results of every candidate: E-019 (`docs/EXPERIMENTS.md`).
- OpenMed PII SuperClinical Large and full fine-tuning of OpenAI Privacy Filter: **not run**. Both exceed the 6 GB card for full fine-tuning (estimate from parameter counts, NOT MEASURED; mmBERT at 307M already needed 6.2 GB). Privacy Filter zero-shot on dev (`scripts/zeroshot_dev.py`, `reports/eval/v2/zeroshot_privacy_filter_v2_dev.json`): 59,678 of 163,495 gold characters missed (36.5%), overlap F1 0.571, 844 s for 900 notes on the laptop GPU; without fine-tuning on our formats it is not a candidate. GLiNER: NOT DONE (it needs the `gliner` package and a separate environment).

## Pre-registration (frozen before the eval-v2 run)

- **Systems:** `configs/bakeoff_v2.yaml`: rules only, and RoBERTa-base, DeBERTa-v3-base, OpenMed PII Small and mmBERT-base each alone and inside the v2 hybrid (9 systems). Checkpoints are the dev-selected epochs; weight SHA-256 (`weights_sha256`):
  - `models/roberta_v2_s7`: `bd2a144a8243eab0039286f8275276f8b29ab0cdfb4de48561360a0fac3ef8d3`
  - `models/deberta_v2_s42`: `3ba90db112e3808094679e9c7a91ba5006a80203e0f06ac135fefa61e9eabd2f`
  - `models/openmed_small_v2_s42`: `c7a174fe5787806368155358ff54c00648391d3e1c9f986924d6ee544b699ba3`
  - `models/mmbert_v2_s42`: `2de3172db2346e31fbadb342fe50154b3a34e3917f1d65b4c91cabaaf0611d88`
- **Run:** `uv run --no-sync python scripts/eval_v2_final.py`, once, from a clean commit; it refuses a second run. Output `reports/eval/v2/final/eval_v2_final.json`.
- **Primary metric:** gold identifier characters left visible on eval-v2 over the types a new policy redacts (all but AGE, OCCUPATION, EMPLOYER), `missed_chars_default_types`. Secondary: strict micro F1, per-type F1 (GROUP above all, the owner's new hidden type), false positives, speed.
- **Decision (the owner's):** recommend the system with the fewest missed characters; a system within 10% of that count and at least 2x faster on CPU may be preferred; ties by false positives. Nothing is tuned after the run.

## eval-v2 result (E-020, run once)

| System | Missed chars, default types | Strict F1 | GROUP F1 | ms/doc (GPU) |
|---|---|---|---|---|
| OpenMed Small hybrid | **74** | **0.976** | 0.406 | 33.2 |
| DeBERTa-v3 hybrid | 125 | 0.975 | **0.727** | 56.8 |
| DeBERTa-v3 alone | 130 | 0.964 | 0.625 | 55.2 |
| OpenMed Small alone | 226 | 0.955 | 0.379 | 27.8 |
| RoBERTa hybrid (current recipe) | 244 | 0.963 | 0.496 | 33.4 |
| mmBERT hybrid | 261 | 0.934 | 0.673 | 67.7 |

By the pre-registered rule OpenMed Small hybrid ranks first; DeBERTa-v3 hybrid is second and much better on GROUP. **Decision (owner, 2026-12-18): OpenMed PII Small hybrid.** CPU speed and ONNX export of the chosen model are the next steps.

Speed in the tables is GPU (PyTorch) time per note from the evaluation runs; CPU speed: see `docs/SCALE_BENCHMARK.md` (model v2.0 section) once measured. The 2x-CPU clause of the decision rule did not apply: no system was within 10% of the first one's missed characters.
