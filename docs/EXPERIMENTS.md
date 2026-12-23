# Experiments log

Every **result** entry is produced by a committed script and points to its report in `reports/`. Development iterations measured with an uncommitted scratch loop are marked as such: they explain how the system was built but are not reproducible from a commit.

All results below are on **dev** (dataset v1). Test splits are untouched until Milestone 8.

## Corrections after the Milestone 3 review (2026-11-27)

The independent review found that **9 rule cues occurred 0 times in train/dev**, and 5 of them came from templates of test_id families ("Prescriber", "Rx No", "Lab No", "Booking reference", "Booked for"). The generator's author also wrote the rules, which is how test-template wording leaked in. It broke CLAUDE.md rule 3 for both baselines (Presidio shared the cues). The cues were removed, all cues moved to `detectors/cues.py`, and `tests/test_cues.py` now fails the build if any cue is absent from train/dev. The review also found that Presidio's boundary normalisation stripped "(" from parenthesised phones, handicapping Presidio.

E-001 and E-002 below were **re-run from clean commit `a5c620b`** (reports record `git.dirty = false`). The original numbers (commits `fb8f068`, `5a218cd`) are kept in each entry for the record. Dev numbers barely change because dev never contained the leaked cues; their effect would have appeared on test_id.

## E-001 — Regex baseline (`regex`), dataset v1 / dev

- **Date:** 2026-11-27 · **Commit:** `a5c620b` (re-run after review; original `fb8f068`) · **Report:** `reports/eval/regex_v1_dev.json`
- **Command:** `uv run privymed-eval --system regex --split dev`
- **Hardware:** CPU only (Ryzen 7 170), single thread

| Mode | Precision | Recall | F1 [95% CI] | Macro F1 |
|---|---:|---:|---|---:|
| strict | 0.998 | 0.963 | 0.980 [0.975, 0.984] | 0.982 |
| boundary | 0.999 | 0.964 | 0.981 [0.977, 0.985] | 0.983 |
| partial | 0.999 | 0.963 | 0.981 [0.976, 0.984] | 0.983 |
| overlap | 1.000 | 0.965 | 0.982 [0.978, 0.986] | 0.984 |

- **Leak rate:** 2.30% of gold PII characters uncovered.
- **Latency:** 0.38 ms/doc p50, 1.03 ms p95 (single run; see EVALUATION.md on latency variance).
- **Original (pre-review, `fb8f068`):** strict F1 0.979 [0.975, 0.983], leak 2.34%. Included 9 cues absent from train/dev (5 from test templates).

### Development iterations (scratch loop on dev, uncommitted code — not reproducible)

| Iter | Change, each motivated by dev errors | Dev strict F1 | Leak |
|---|---|---:|---:|
| 0 | Initial rules from the annotation guide | 0.786 | 11.9% |
| 1 | Names may not cross line breaks; form cues require `:`/`=` | 0.931 | 10.1% |
| 2 | Exactly one space between name parts; Mr./Ms. after role cues | 0.964 | 10.1% |
| 3 | Address form-field rule (`Address:`, `ADDR=`) | 0.979 | 2.3% |

### Interpretation and caveats

- **Optimistic estimate.** Rules were tuned for three rounds on dev, whose five families are form-heavy (`Full Name:`, `Patient name:` cues), ideal for context-cue rules. Test-ID uses five *different* families (incl. prose letters), so a drop on test is expected; its size is a result in itself.
- **In-format advantage.** Structured types (DATE/PHONE/EMAIL/CNIC/ID ≈ 0.99–1.00) benefit from test-ID sharing formats with train (ADR-003). Test-OOD will measure unseen formats.
- **Remaining dev errors:** untitled staff in prose (`…with Lyndsay O'Ryan`), staff introduced as `Mr./Ms.` (read as patients), hospital acronyms (`CMC`), lower-cased notes. These need context or meaning, not form.
- A unit test exposed a sentence-final date bug (`Seen on 12/03/2024.`) that dev never exercised. Fixed before E-001.

## E-002 — Presidio baseline (`presidio`), dataset v1 / dev

- **Date:** 2026-11-27 · **Commit:** `a5c620b` (re-run after review; original `5a218cd`) · **Reports:** `reports/eval/presidio_v1_dev.json`, `reports/eval/presidio_sweep_score_threshold_dev.json`
- **Commands:** `uv run privymed-eval --system presidio --split dev --sweep score_threshold=0.3,0.4,0.5,0.6,0.7`, then a default run (0.3 is now the detector default)
- **Configuration:** presidio-analyzer 2.2.362, spaCy `en_core_web_lg` 3.8.0, phone regions PK/GB/US, custom `PK_CNIC` and `RECORD_ID` recognizers, schema mapping and guide normalisation (see `src/privymed/detectors/presidio.py`).

### Threshold sweep (dev, strict micro)

| score_threshold | P | R | F1 | Leak |
|---:|---:|---:|---:|---:|
| 0.3 | 0.704 | 0.759 | **0.731** | 13.48% |
| 0.4 | 0.704 | 0.759 | 0.731 | 13.48% |
| 0.5 | 0.663 | 0.658 | 0.660 | 21.28% |
| 0.6 | 0.663 | 0.657 | 0.660 | 21.29% |
| 0.7 | 0.642 | 0.601 | 0.621 | 24.91% |

Selected 0.3 (tie with 0.4; rule: tie → lower threshold). No scores fall between 0.3 and 0.4 (spaCy NER results are fixed at 0.85; pattern results start at 0.4; thresholds 0.0–0.2 also give identical results). At ≥ 0.5 only context-boosted phones (0.75) survive, so PHONE recall falls sharply; at 0.7 every record ID is dropped, because the custom RECORD_ID recognizer is never context-boosted (configuration artefact, disclosed).

### Result at score_threshold = 0.3

| Mode | Precision | Recall | F1 [95% CI] | Macro F1 |
|---|---:|---:|---|---:|
| strict | 0.704 | 0.759 | 0.731 [0.722, 0.740] | 0.748 |
| boundary | 0.722 | 0.778 | 0.749 [0.740, 0.758] | 0.761 |
| partial | 0.837 | 0.903 | 0.869 [0.862, 0.875] | 0.891 |
| overlap | 0.870 | 0.938 | 0.903 [0.898, 0.907] | 0.916 |

- **Leak rate:** 13.48%. **Latency:** 24.9 ms/doc p50, 63.6 ms p95 (CPU, single run).
- **Original (pre-review, `5a218cd`):** strict F1 0.722 [0.713, 0.732], leak 13.54%; PHONE strict F1 0.917 because "(" was stripped from parenthesised phones (now 0.980).

Per-type F1 by mode (strict / partial / overlap): PATIENT 0.529 / 0.745 / 0.841 · STAFF 0.693 / 0.922 / 0.988 · DATE 0.890 / 0.951 / 0.953 · PHONE 0.980 / 0.980 / 0.980 · ADDRESS 0.000 / 0.703 / 0.714 · HOSPITAL 0.660 / 0.733 / 0.781 · EMAIL, CNIC 1.000 · ID 0.983 (strict).

### Interpretation

- **Detection vs boundaries.** Presidio *finds* most names (STAFF overlap F1 0.988) but its boundaries differ from the annotation guide (strict 0.693). Reporting only strict F1 would understate its detection ability; reporting only overlap would hide that its spans do not match the schema.
- **ADDRESS = 0.000 strict** is a capability gap, not a bug: Presidio has no postal-address entity, and spaCy `LOCATION` covers city/area fragments of an address. The regex address rules were deliberately not added to Presidio.
- **Shared logic (disclosed).** Presidio's ID recognizer and its STAFF/PATIENT split use the same cue lists and ID shapes as the regex baseline (`detectors/cues.py`), because Presidio has no record-number or clinical-role concept. Name, date, phone, hospital and address detection are Presidio/spaCy only.
- **Default-configuration failures fixed by configuration** (smoke test before E-002): phone and MRN tagged DATE by spaCy, "CNIC"/"MRN" tagged ORGANIZATION, US driver-licence and URL noise. See ADR in the detector docstring.
- Compared with E-001 (regex), Presidio leaks ~6× more PII characters on dev (13.5% vs 2.3%) and is roughly 60× slower (single-run latency). Both are dev numbers; regex was tuned on dev for three iterations, Presidio only by threshold.

## E-003 / E-004 / E-005 — Transformer token classifiers, dataset v1 / dev

- **Date:** 2026-11-27 · **Grid:** `bash scripts/run_m4_grid.sh` (3 models × seeds 13, 42, 7) · **Run records:** `reports/train/<model>_s<seed>.json` · **Official dev scores:** `reports/eval/transformer_v1_dev_<model>_s<seed>.json` (fp32 inference, `privymed-eval`)
- **Commits:** DistilBERT at `c8ed4b8`, DeBERTa at `2982ec7`, RoBERTa retrained at `50bf43e` (after review fix M4-1, below). All records `git.dirty = false`, fp32 master weights. DistilBERT and DeBERTa labels are unaffected by M4-1 (0 merged-prefix tokens), so their runs stand; their checkpoints were re-scored with the fp32 evaluator (difference to the training-time bf16 selection score ≤ 0.0007).
- **Hardware:** RTX 4050 Laptop 6 GB, bf16 autocast for training, fp32 inference. **Training data:** train at max length 512 / stride 64 → 4,034 windows (DistilBERT), 4,018 (RoBERTa), 4,000 (DeBERTa: no train document exceeds 512 DeBERTa tokens, so its windowing path is not exercised). **Selection:** best epoch by dev strict micro F1, at most 4 epochs, patience 2.
- **Hyperparameters:** each model's commonly recommended learning rate (DistilBERT 5e-5, RoBERTa and DeBERTa 3e-5), effective batch 16 (DistilBERT 16×1, RoBERTa 8×2, DeBERTa 4×4 for memory), warmup 10%, weight decay 0.01. Not tuned per model — a fair-but-limited comparison.

| Model | Params | Dev strict F1 (mean ± sample std, n=3) | Dev leak (mean) | False positives (mean) | Best epochs | Train time / run | Peak VRAM | Latency p50 (GPU, 1 doc) |
|---|---:|---|---:|---:|---|---:|---:|---:|
| distilbert-base-cased | 66M | 0.9118 ± 0.0108 | 0.49% | 871 | 4, 4, 4 | 3.7 min | 2.48 GiB | 16 ms |
| roberta-base | 125M | 0.9852 ± 0.0036 | 0.017% | 182 | 3, 2, 3 | 8.6 min | 3.74 GiB | 23 ms |
| microsoft/deberta-v3-base | 184M | 0.9931 ± 0.0069 | 0.020% | 72 | 4, 4, 2 | 22.7 min | 5.37 GiB | 43 ms |

Per seed (13 / 42 / 7): DistilBERT 0.9061 / 0.9050 / 0.9243 · RoBERTa 0.9825 / 0.9892 / 0.9838 · DeBERTa 0.9856 / 0.9945 / 0.9991.

### Model selection (decided with the owner, 2026-11-27)

**Primary: RoBERTa-base, representative checkpoint `roberta_s7`** (median seed). **Pre-registered accuracy variant: DeBERTa-v3-base, `deberta_s42`** (median seed). Both are listed in `configs/selected_models.yaml` *before* any test data is seen, and each will be scored once in Milestone 8.

- Rule stated before the corrected results: if the difference is within seed noise, prefer the more efficient model. DeBERTa − RoBERTa = +0.0079 strict F1, Welch t = 1.77 with n = 3 per model (p ≈ 0.17): not convincing. DeBERTa's worst seed (0.9856) is below RoBERTa's best (0.9892).
- Privacy is tied (leak 0.017% vs 0.020%). DeBERTa's F1 advantage is mostly precision: fewer PATIENT↔STAFF confusions (72 vs 182 false positives).
- RoBERTa is ~2× faster per document, ~2.6× faster to train and 32% smaller (125M vs 184M parameters) — relevant for CPU deployment and ONNX (M9–M11).
- Median seed, not best seed: picking the best seed would be one more act of tuning on dev.
- With n = 3 per model, every stability statement is weak evidence.

### Selected model on dev — `roberta_s7`

Report: `reports/eval/transformer_v1_dev_roberta_s7.json` (commit `50bf43e`).

| Mode | Precision | Recall | F1 [95% CI] |
|---|---:|---:|---|
| strict | 0.972 | 0.996 | 0.984 [0.981, 0.987] |
| boundary | — | — | 0.986 |
| overlap | — | — | 0.988 [0.986, 0.990] |

- **Leak:** 13 of 105,050 gold PII characters uncovered, in 9 of 600 dev documents (0.012%). Regex leaks 2.30% and Presidio 13.48% on the same split.
- **Precision trade-off:** RoBERTa over-redacts more than regex (195 strict false positives vs 15; precision 0.972 vs 0.998). For de-identification this is the cheaper error, but it is an error.
- **Per-type strict F1:** PATIENT 0.993 · STAFF 0.909 · DATE 1.000 · PHONE 1.000 · EMAIL 0.964 · CNIC 1.000 · ID 0.993 · ADDRESS 0.995 · HOSPITAL 0.991. The weak spot is STAFF (role confusion with PATIENT), which also drives most of the seed-to-seed variance for both RoBERTa and DeBERTa.
- **Speed:** 22.8 ms/doc p50 for single-document calls (100-document sample); ~36 docs/s batched throughput (GPU, single run).

### Reproducibility checks

- Inference is fp32 and order/batch invariant: shuffled, reversed, batch-16 and batch-4 inputs change 0 documents (under bf16, 2 dev documents changed — review M4-2).
- A reloaded checkpoint reproduces its training-time dev strict F1 exactly when selection also used fp32 (all three retrained RoBERTa runs).
- Same-seed training is **not** bitwise reproducible on this GPU (deterministic algorithms off): a preliminary DistilBERT seed-13 run gave 0.8994, the grid run 0.9061. Seed-to-seed std is the honest uncertainty measure.

### Problems found and fixed during M4

- **RoBERTa merged-prefix tokens (review M4-1).** Byte-level BPE glues outside characters to an entity's first character (`(+`, `(#`, `=(`, `=#`: 323 tokens in train). They were labelled O, so 322 train spans were unrepresentable and the model was taught to drop a leading `+`/`#`. They are now labelled as the span's first token when the glued characters are ones the guide excludes, and decoding trims them. Gold → labels → windows → decode is exact for all 4,600 train/dev documents with all three tokenizers. Pre-fix RoBERTa records: `reports/train/superseded/` (dev 0.9914 / 0.9901 / 0.9920). Dev contains no merged-prefix cases; after the retrain RoBERTa's dev scores are lower (mean 0.9852), with the differences in PATIENT/STAFF, not in the PHONE/ID types the fix touches. The pre-fix checkpoints were deleted before a per-type comparison was made, so the cause cannot be proven; run-to-run variance in role confusion is the most likely explanation.
- **DeBERTa NaN loss.** Transformers 5 keeps a checkpoint's stored dtype; `deberta-v3-base` is stored in fp16 → fp16 master weights → NaN. Weights now load as fp32 (`load_token_classifier`, behavioural test); a non-finite loss aborts the run.
- **DeBERTa stall.** Batch 8 filled the 6 GB GPU and Windows spilled into system RAM (no epoch in 46 min). Batch 4 × accumulation 4.
- **DeBERTa offsets** include SentencePiece's leading space (fixed by `clean_offsets`).
- **bf16 inference order dependence** (M4-2) → fp32 inference.

### Interpretation and caveats

- On dev, the fine-tuned model leaks far less PII than tuned regex (13 characters in 9 documents vs 2.30% of characters) with no hand-written rules, at the cost of more over-redaction.
- **Epoch cap confound (review M4-3).** 5 of 9 runs reached their best dev score at the 4-epoch cap (DistilBERT 4/4/4, DeBERTa 4/4/2). DistilBERT's dev loss mostly *falls* across epochs, so it looks **under-trained**, not over-fitted (an earlier version of this entry wrongly said it over-fits). Capacity conclusions ("DistilBERT is worse because it is smaller") are therefore confounded with training length.
- Dev families were unseen in training, but dev chose the epoch, the model and the seed; dev scores are mildly optimistic. Test-ID (in-format) and test-OOD (unseen formats) in M8 are the real estimates.

## E-006 — Local LLM baseline (`llm`: Qwen 3.5 4B via Ollama), dataset v1 / dev

- **Date:** 2026-11-28 · **Official run:** commit `0d0c640` (clean), prompt **v2** · **Report:** `reports/eval/llm_v1_dev.json` · **Raw outputs + prompt text:** `reports/eval/raw/` (git-ignored, regenerable) · **Command:** `uv run privymed-eval --system llm --split dev`
- **Model:** `qwen3.5:4b`, 4.2B parameters, Q4_K_M, digest `d8b0f5e9760c…`, Ollama 0.40.18; fully on the RTX 4050 (`size_vram` = `size` = 3.36 GB, recorded in the report). Local only (127.0.0.1).
- **Decoding:** temperature 0, seed 0, context 8,192, output cap 2,048 tokens, thinking off, JSON-schema structured output. Determinism checked by the review (5 dev documents, repeated in a different order: byte-identical).
- **Prompt v2:** instructions written from the annotation guide, including its HOSPITAL / ID / DATE / possessive boundary rules; 3 few-shot examples chosen deterministically from **train** by greedy cover over entity types *and* boundary conventions, never repeating a template family (`bundle-appt_email+adm_kv-02305`, `rad_brief-00678`, `lab_sms-00097`). Train contains no "hospital followed by a parenthesised department" case (all 219 are in the dev family `ref_form`), so that convention is conveyed by the instruction only.
- **Mapping:** returned strings → every whole-word, case-sensitive occurrence; leading titles/role words stripped from names with the helper shared with Presidio.

| Mode | Precision | Recall | F1 [95% CI] | Macro F1 |
|---|---:|---:|---|---:|
| strict | 0.964 | 0.954 | 0.959 [0.953, 0.965] | 0.969 |
| boundary | 0.967 | 0.957 | 0.962 [0.956, 0.968] | 0.971 |
| partial | 0.978 | 0.967 | 0.973 [0.968, 0.977] | 0.977 |
| overlap | 0.981 | 0.970 | 0.975 [0.971, 0.979] | 0.979 |

- **Leak:** 2,619 of 105,050 gold PII characters (2.49%, 95% CI [1.88%, 3.26%]).
- **Latency:** 4.5 s/doc p50, 11.0 s p95 (GPU, single run).
- **Output reliability (600 docs):** 0 parse failures, 0 truncated generations, 0 invalid types, 2 type conflicts; of 6,550 returned mentions, 18 occur nowhere in the note (hallucinations) and 36 occur only with different casing/spacing (near misses, not mapped).
- **Per-type strict F1:** PATIENT 0.881 · STAFF 0.968 · DATE 0.974 · PHONE 0.991 · EMAIL 0.993 · CNIC 0.998 · ID 0.976 · ADDRESS 0.987 · HOSPITAL 0.952.

### Prompt v1 vs v2 (both dev, same model and mapping rules except as noted)

| | v1 (`a3abe6b`, superseded) | v2 (`0d0c640`, official) |
|---|---:|---:|
| Strict F1 | 0.956 | 0.959 |
| Overlap F1 | 0.977 | 0.975 |
| Leak | 1.71% | 2.49% |
| HOSPITAL strict | 0.884 | 0.952 |
| PHONE strict | 0.962 | 0.991 |
| PATIENT strict | 0.936 | 0.881 |

- **Why v2 is the official configuration (decided before its results):** the M5 review showed that v1's instructions omitted guide rules that the regex and Presidio baselines encode, which made the comparison unfair to the LLM; v2 restores parity. Choosing v1 now because its leak is lower would be selection by outcome.
- **The v2 regression, diagnosed** with `scripts/analyze_llm_misses.py` on the saved raw outputs: all 78 PATIENT boundary errors are predictions *inside* the gold span — names written "Last, First" ("Rogers, Robert") are returned as one part ("Rogers"). Only 65 of 1,260 PATIENT spans are missed entirely. HOSPITAL trades boundary errors for misses (strict FP 104 → 21, but 62 hospitals are now missed entirely vs 23). The likely trigger is the changed few-shot set; isolating it would need another full ablation run, which was not done.
- **Prompt-engineering budget capped at two versions:** each further dev-driven revision makes dev results more optimistic. v1 also differed in mapping details (its own title regex, no near-miss counter), so the v1–v2 difference is not purely the prompt.
- An earlier v1 run (commit `0b266ae`, before title stripping) is also kept under `reports/eval/superseded/`; v1's "Dr." diagnosis (40 of 63 STAFF mentions) came from an uncommitted probe and is **NOT VERIFIED** by a committed script.

### Interpretation

- A 4B instruction-tuned model with 3 examples and no fine-tuning reaches strict F1 0.959 on dev. Its leak (2.49%) is **comparable** to tuned regex (2.30%, CI [1.66%, 3.08%]; the intervals overlap heavily, no paired test), while regex has the higher strict F1 (0.980).
- The fine-tuned transformer leaks far less: RoBERTa 13 characters (0.012%), DeBERTa 4 characters (0.004%), against Qwen's 2,619 — and is ~200× faster per document (22 ms vs 4.5 s).
- Structured output + string mapping made the LLM pipeline mechanically reliable (no malformed output); its errors are boundary conventions and missed entities, which prompts can shift but did not remove.

## E-007 — Error analysis and hybrid system (`hybrid`), dataset v1 / dev

- **Date:** 2026-11-29 · **Commit:** `b8d2c9d` (clean, after the M6 review fixes) · **Checkpoint:** `models/roberta_s7` from `configs/selected_models.yaml`, weights SHA-256 `cb65674d71b9…` (recorded in every report)
- **Reports:** `reports/eval/transformer_v1_dev.json`, `reports/eval/hybrid_v1_dev*.json` (full + ablations), `reports/analysis/dev_errors.json`, `reports/analysis/hybrid_ablation_dev.json`
- **Commands:** `uv run privymed-errors`; `uv run privymed-eval --system hybrid --split dev [--param <rule>=0]`; `uv run python scripts/ablate_hybrid_offline.py` (all variants and superseded rule versions from saved dev predictions, no GPU)

### Error analysis (dev, `privymed-errors`)

| System | Correct | Boundary | Type | Boundary+type | Missed | Spurious |
|---|---:|---:|---:|---:|---:|---:|
| regex | 6,579 | 5 | 10 | 0 | 241 | 0 |
| presidio | 5,191 | 978 | 130 | 113 | 423 | 346 |
| roberta (`roberta_s7`) | 6,806 | 16 | 13 | 0 | 0 | 146 |
| deberta (`deberta_s42`) | 6,815 | 3 | 15 | 0 | 2 | 36 |
| qwen (prompt v2, from raw outputs) | 6,520 | 92 | 19 | 0 | 204 | 66 |

- No dev gold span is missed by all systems; RoBERTa misses none. The oracle gain of adding regex to RoBERTa is at most 6 exactly-correct spans (6,812 vs 6,806), so on dev a hybrid can mainly improve **precision**.
- 129 of RoBERTa's 146 spurious predictions are the "Y" in "Reply Y to confirm" (dev family `appt_sms`, unseen in training) tagged STAFF; 5 of its boundary errors are EMAIL.

### Hybrid rules (each motivated by the analysis above)

- **A — standalone single-letter names removed:** a PATIENT/STAFF span with fewer than 2 letters, no letter on either side, and no other name span within 2 characters (so a split-off initial such as the "B" of "B. Brown" is kept — review M6-5). No gold name in train (17,741) or dev has fewer than 2 letters.
- **B — regex boundaries for structured types:** EMAIL / PHONE / CNIC / ID / DATE model spans take the boundaries of the shortest same-type regex span that **contains** them (review M6-1: the first version snapped to any overlapping regex span, which could shrink or shift a correct span, e.g. "1 March" → "March 11" in "1 March 11:45 PM"; every beneficial snap on train, 686 of 687, and dev, 10 of 10, was an expansion).
- **C — regex additions for structured types:** regex spans no model span overlaps are added (safety net for unseen formats).
- Not used: Qwen (oracle gain ≤ 22 spans, 4.5 s/doc); regex role cues for PATIENT/STAFF (the model is stronger there).

### Results (dev)

| Configuration | Strict F1 [95% CI] | Precision | Recall | Leaked chars / 105,050 |
|---|---|---:|---:|---:|
| RoBERTa alone | 0.984 [0.981, 0.987] | 0.972 | 0.996 | 13 |
| **Hybrid (A+B+C)** | **0.994 [0.992, 0.996]** | **0.992** | 0.997 | **8** |
| − A | 0.985 | 0.974 | 0.997 | 8 |
| − B | 0.993 | 0.991 | 0.996 | 13 |
| − C | 0.994 | 0.992 | 0.997 | 8 |

Latency: ~21 ms/doc p50 (GPU model + CPU regex, single run, 100-document sample; order of magnitude only, see EVALUATION.md). Leak is identical (0.010%) in all configurations except − B (13 characters).

### Development history (disclosed)

- Rule A was revised once on dev. Version 1 removed *every* name span with fewer than 2 letters: strict F1 0.9949 but 17 leaked characters (`scripts/ablate_hybrid_offline.py`, row `superseded_A_v1_with_B_C`) (vs 8 without it), because RoBERTa sometimes emits single-letter fragments of real names inside a word ("K" of "Kiani", pieces of an upper-cased "BHATTI"). Version 2 removes only standalone letters.
- Rule B was revised after the independent review (containing spans only). On dev both versions score identically (strict F1 0.9942, 8 leaked characters; row `superseded_B_v1_with_A_C`): the fix removes a failure mode, not a measured dev error.
- Rules were designed and tuned on dev only; the configuration is pre-registered in `configs/selected_models.yaml` before any test evaluation.

### Interpretation

- The hybrid gain on dev is precision, not recall: one cheap plausibility rule removes a systematic false-positive pattern from an unseen template, and regex boundary snapping removes the remaining structured-type leaks.
- Rule C has no measurable effect on dev; whether the safety net matters is a test-OOD question, so M8 will report the hybrid with rule C both on and off.
- Dev-tuned rules are optimistic on dev by construction. The test-ID and test-OOD evaluations in M8 are the real estimates.

## E-008 — Redaction engine check (`scripts/redaction_check.py`), dataset v1 / dev

- **Date:** 2026-11-29 · **Commit:** `280ac65` (clean) · **Report:** `reports/analysis/redaction_dev.json`
- **Command:** `uv run python scripts/redaction_check.py`
- **Setup:** all 600 dev documents redacted with their **gold** spans (6,835) in each mode, so the redaction step is measured separately from detection. Surrogate seeds are the document index, for a reproducible report; the default in use is a random 256-bit seed.

| Mode | Contract failures | Residual values | Residual words | Label fallbacks | ms/doc |
|---|---:|---:|---:|---:|---:|
| mask | 0 | 0 | 0 | — | 0.22 |
| label (indexed) | 0 | 0 | 0 | — | 0.17 |
| surrogate | 0 | 0 | 0 | 2 (DATE) | 3.18 |

- **Contract:** text outside the spans is identical, and each span is replaced as its mode specifies.
- **Residual values:** a gold value (4+ characters) that still appears anywhere in the output as a whole word.
- **Residual words:** a distinctive word of a real name, hospital or address that appears inside any replacement. Titles, generic place words, and month and label names are excluded (word-names such as "May" or "Date" legitimately reappear as a shifted month or inside "[DATE_1]").
- **The 2 fallbacks:** month names with injected typos ("Apirl", "Dcember"). They are refused and labelled, never guessed and never copied.
- **Timings:** a single run, an order of magnitude only.

### Development history (disclosed)

- **First version** (commit `c09dd63`): surrogates re-created another real value in 6 cases (5 real, 1 substring false alarm). Causes were the shared surnames between patient and doctor in the dataset, and a hospital surrogate drawn equal to the document's real hospital. Fixed with a per-document avoid list.
- **Independent review:** 3 critical, 4 important and 10 minor findings, plus test weaknesses, all fixed in `280ac65`.
  - C1: type-specific surrogates applied to merged or over-extended spans kept the other entity's characters (a full phone number survived).
  - C2, C3: the CLI translated CRLF and decoded Windows stdin as cp1252.
  - I1: a 32-bit seed was enumerable, which would reveal the date shift.
  - I2: hospital and address surrogates reused distinctive real words.
  - I3: an undocumented exception to the avoid list.
  - I4: OverflowError on extreme dates.
  - Each finding has a regression test. The dev check gained the word-level residual count, which would have caught I2.

### Interpretation

- With correct spans, redaction itself adds no measurable leak on dev in any mode. End-to-end leak is therefore dominated by detection (E-001…E-007; the hybrid misses 8 of 105,050 gold characters on dev).
- These are synthetic documents with known formats. Unusual formats fall back to labels; how often that happens on unseen formats is a test-OOD question (M2b/M8).

## E-009 — ONNX export and quantisation (`roberta_s7`), dataset v1 / dev

- **Date:** 2026-11-29 · **Commit:** `7e568f0` (clean; the dirty check covers `src`, `configs`, `scripts`, `tools`)
- **Reports:**
  - `reports/eval/transformer_v1_dev.json` and `reports/eval/onnx_v1_dev_variant{fp32,int8}.json`
  - `reports/eval/inference_benchmark.json` and `reports/eval/browser_feasibility.json`
  - export record `models/onnx/roberta_s7/privymed_onnx_record.json` (git-ignored with the model)
- **Commands:**
  - `uv run privymed-onnx-export`
  - `uv run privymed-eval --system onnx --param variant=<fp32|int8> --split dev`
  - `uv run python scripts/benchmark_inference.py`
  - `uv run python scripts/browser_feasibility.py`
- **Machine:** Ryzen 7 (8 cores / 16 threads), RTX 4050 Laptop, Windows 11; torch 2.11.0+cu128, onnxruntime 1.32.0, onnxruntime-web 1.31.1, Node 26.13.1.

### Export

- **Method:** TorchScript exporter, opset 17, dynamic batch and sequence axes.
- **int8:** ONNX Runtime dynamic quantisation, with per-tensor QInt8 weights and activations quantised at run time. The 24 attention MatMuls between activations stay fp32.
- **Shared processing:** ONNX and PyTorch share windowing and decoding (`WindowedTokenClassifier`). After the refactor, PyTorch's dev predictions are byte-identical to those before it.
- **No PyTorch at inference:** the ONNX path tokenises with the `tokenizers` library (`WindowTokenizer`), whose output equals `transformers` on all 602 dev windows. It imports neither PyTorch nor `transformers`; the benchmark records this per run, and a test checks it in a fresh process.

| | Size (MB) | Max logit diff vs PyTorch | Token argmax disagreements (66 dev docs incl. both multi-window docs, 11,424 tokens) |
|---|---:|---:|---:|
| PyTorch safetensors fp32 | 496.3 | — | — |
| ONNX fp32 | 496.6 | 0.0001 | 0 |
| ONNX int8 | 124.8 | 8.78 | 30 |

### int8 is batch-dependent

- **Cause:** dynamic quantisation computes one activation scale for the whole input tensor, so a window's int8 predictions depend on padding and on the other documents in its batch.
- **Consequence:** in a batching server, one user's redaction would depend on another user's text.
- **Fix:** the int8 detector always runs one window per call and rejects a batch size above 1; a test checks that a document's output does not depend on its batch companions.
- **Superseded figure:** the first version of this experiment scored int8 at batch 32 (strict F1 0.9881, 20 leaked characters). That figure is withdrawn.
- **fp32 is batch-invariant:** 600/600 documents are identical to PyTorch at batch 32.

### Accuracy on dev (600 documents, standard evaluator)

| Backend | Strict F1 [95% CI] | P | R | Leaked chars / 105,050 | Docs identical to PyTorch |
|---|---|---:|---:|---:|---:|
| PyTorch fp32 | 0.9838 [0.981, 0.987] | 0.9721 | 0.9958 | 13 | — |
| ONNX fp32 (batch 32) | 0.9838 | 0.9721 | 0.9958 | 13 | 600 / 600 |
| ONNX int8 (batch 1) | 0.9858 [0.983, 0.988] | 0.9769 | 0.9949 | **18** | 502 / 600 |

- **PyTorch and ONNX fp32 leak the same 13 characters:**
  - 5 in EMAIL, 7 in STAFF and 1 in HOSPITAL;
  - all from 9 *partly* exposed spans;
  - no gold span is missed entirely.
- **int8 leaks 18 characters:**
  - 6 in PATIENT, 6 in STAFF, 3 in EMAIL and 3 in HOSPITAL;
  - **one hospital name is missed entirely;**
  - 3 patient names are partly exposed (truncated boundaries), whereas fp32 exposes no patient name at all.
- **int8's higher F1 is not an improvement.** It comes from STAFF false positives falling from 150 to 98: quantisation noise flips some of the "Reply Y" errors that hybrid rule A removes deliberately (E-007). Meanwhile PATIENT false positives rise from 19 to 28 and ADDRESS from 4 to 11. On the privacy metric it is a regression.

### Speed and memory

- **Protocol:**
  - one document per call (the web-app pattern), over the first 100 dev documents, after 5 warm-up documents;
  - p50 and p95 by linear interpolation;
  - 5 rounds, each configuration in a fresh process, in a seeded shuffled order per round;
  - each value is the median over rounds, with the min–max range across rounds.
- **Window count:** all 100 timed documents fit one 512-token window (`browser_feasibility.json`: 100 windows).
- **Memory:** the Windows peak working set of the process. Import and load times are separate.

| Configuration | p50 ms [range] | p95 ms | Peak memory MB | Load s | Imports PyTorch |
|---|---|---:|---:|---:|---|
| PyTorch CUDA fp32 (RTX 4050) | 14.7 [13.7–16.3] | 21.7 | 1,300 (+525 GPU) | 5.4 | yes |
| PyTorch CPU fp32, 4 threads | 207.5 [204.3–215.4] | 509.8 | 1,247 | 5.2 | yes |
| PyTorch CPU fp32, 2 threads | 304.3 [297.9–308.6] | 721.6 | 1,262 | 5.2 | yes |
| ONNX fp32, 4 threads | 152.8 [147.4–156.7] | 470.6 | 737 | 1.0 | no |
| ONNX fp32, 2 threads | 237.7 [219.1–243.6] | 681.0 | 737 | 1.1 | no |
| ONNX int8, 4 threads | 93.8 [92.1–97.1] | 321.2 | 332 | 0.7 | no |
| ONNX int8, 2 threads | 145.4 [139.9–145.9] | 474.2 | 331 | 0.7 | no |

- **Speed-up over PyTorch CPU, from medians** (ranges in brackets are the extremes of per-round values):
  - ONNX fp32: about 1.3× (1.28× at 2 threads [1.22–1.41], 1.36× at 4 threads);
  - ONNX int8: about 2.1× (2.09× at 2 threads [2.04–2.21], 2.21× at 4 threads);
  - int8 vs ONNX fp32: 1.6× (1.64× at 2 threads, 1.63× at 4 threads).
- **Memory:** dropping PyTorch saves about 0.5 GB (fp32: 737 vs 1,262 MB at 2 threads). int8 needs about a quarter of PyTorch's memory (331 MB).
- **The GPU is 6.4× (vs int8, 4 threads) to 20.7× (vs PyTorch CPU, 2 threads) faster.**
- **p95/p50 ratio:** 1.5 on GPU, 2.4–2.5 for PyTorch CPU, 2.9–3.4 for ONNX. Latency grows with document length (attention cost grows with sequence length); multi-window documents play no part in this sample.

### Browser feasibility (int8, onnxruntime-web WebAssembly backend under Node)

| Threads | p50 ms | p95 ms | Session creation (ms) | Node RSS (MB) | Token agreement with Python ORT |
|---|---:|---:|---:|---:|---:|
| 1 (browser default) | 470.0 | 1,423.8 | 485 | 537 | 16,767 / 16,793 |
| 4 (needs COOP/COEP headers) | 224.0 | 682.3 | 477 | 578 | 16,767 / 16,793 |

- **Feasible, but slow:** a 125 MB download, then a median of 0.47 s per document on one thread (p95 1.4 s).
- **Not exactly the server's output:** the WebAssembly runtime (onnxruntime-web 1.31.1) disagrees with Python ONNX Runtime 1.32.0 on 26 of 16,793 tokens (0.15%). Kernel and version differences are confounded.
- **Node RSS is not tab memory:** it includes Node itself and the model buffer.
- **Not measured:** network download time, JavaScript tokenisation, WebGPU, or any specific browser.

### Development history (disclosed)

- **Invalid first check of the refactor.** The first "byte-identical predictions" check compared a stale file with itself. Since M6, `privymed-eval` writes the registry-default RoBERTa run as `transformer_v1_dev`. The check was redone on the correct files, and three scripts that read the stale name were fixed.
- **Independent review: 1 critical, 7 important and 11 minor findings, all fixed in `7e568f0`.** Every number above was re-measured from that commit. The review found that:
  - int8 was batch-dependent (C1);
  - "6 missed patient names" was wrong: they were truncations (I1);
  - two claims contradicted the data: "the longest documents need two windows" and "p95 ≈ 3× p50 everywhere" (I2, I3);
  - the ONNX path still imported PyTorch through `transformers`, inflating its memory by about 0.47 GB (I4);
  - the dirty check missed `scripts/` (I5);
  - one report's throughput was corrupted when the laptop slept (I6);
  - ratios were over-precise for run-to-run variance, which was ±15% between earlier full runs (I7).

### Interpretation and decision input for M10/M11

- **ONNX fp32 is the default for a CPU server.** It matches PyTorch span for span, runs about 1.3× faster, needs no PyTorch, uses about 0.5 GB less memory, and loads in about 1 s.
- **int8 is a size, memory and speed option, not a free win.** It is 4× smaller, uses a quarter of PyTorch's memory and runs about 2× faster. On dev it leaks 5 more characters and misses one hospital name entirely. It must also run one window per call.
- **Browser inference is possible but not attractive here:** a 125 MB download, about 0.5 s per document, and output that differs slightly from the server's. Server-side inference is the plan.
- **These are dev-split numbers.** Any backend used for reported results must be pre-registered before M8.

## E-010 — Hybrid on an ONNX backbone (web-app system), dataset v1 / dev

- **Date:** 2026-11-29 · **Commit:** `8dca46d` (clean)
- **Reports:**
  - `reports/eval/hybrid_v1_dev.json` (PyTorch backbone, GPU)
  - `reports/eval/hybrid_v1_dev_backendonnx.json` (ONNX fp32 backbone, CPU)
  - `reports/eval/compare_hybrid_v1_dev__hybrid_v1_dev_backendonnx.json`
- **Commands:**
  - `uv run privymed-eval --system hybrid --split dev`
  - `uv run privymed-eval --system hybrid --param backend=onnx --split dev`
  - `uv run python scripts/compare_predictions.py hybrid_v1_dev hybrid_v1_dev_backendonnx`

| Backbone | Strict F1 [95% CI] | P | R | Leak | Docs identical to PyTorch hybrid |
|---|---|---:|---:|---:|---:|
| PyTorch fp32 | 0.994 [0.992, 0.996] | 0.992 | 0.997 | 0.010% | — |
| ONNX fp32 | 0.994 [0.992, 0.996] | 0.992 | 0.997 | 0.010% | 600 / 600 (0 spans differ) |

- **The result is expected:** ONNX fp32 matches PyTorch span for span (E-009), and the rules are deterministic.
- **Why it matters:** the web app (`docs/WEB.md`) serves the evaluated hybrid without PyTorch.

## E-011 — In-browser pipeline (static Space), dataset v1 / dev

- **Date:** 2026-11-30.
- **Commits (all clean):**
  - Python references and int8 parity: `504d774`;
  - fp32 parity: `02c3737` (parity code unchanged since `504d774`).
- **Reports:**
  - `reports/eval/hybrid_v1_dev_backendonnx-int8_regex_add0_regex_snap0.json`;
  - `reports/eval/hybrid_v1_dev_backendonnx_regex_add0_regex_snap0.json`;
  - `reports/eval/browser_parity_dev_{int8,fp32}.json`.
- **Commands:**
  - `uv run privymed-eval --system hybrid --param backend=onnx-int8 --param regex_snap=0 --param regex_add=0 --split dev` (and `backend=onnx`);
  - `uv run python scripts/browser_parity.py --variant int8|fp32`.
- **Why:** Hugging Face now requires a paid plan for Docker Spaces, so the public demo is a free **static** Space. Inference runs in the visitor's browser with ONNX Runtime Web (WebAssembly), and no text leaves the device.
- **Browser system:** RoBERTa int8 plus hybrid rule A (the standalone-letter name filter). Rules B and C need the full regex detector, which was not ported. It uses Label and Mask modes; Surrogate needs the Python entity factory.

### Parity of the JavaScript port with Python

| Check | Result |
|---|---|
| Tokenizer (JS byte-level BPE vs Python `tokenizers`): 600 dev notes + 4 edge cases (emoji, accents, whitespace, a 3-window note, empty text) | 607 windows, 97,716 tokens: **0** id, offset or window mismatches |
| Pipeline, **fp32** model (WASM vs Python ONNX Runtime) | **600 / 600** documents identical, 0 differing spans |
| Pipeline, **int8** model (WASM vs Python ONNX Runtime) | 564 / 600 identical; 46 spans only in the browser, 46 only in Python |

The fp32 result shows the port itself is exact: tokenizer, windowing, decoding, `trim_boundaries` and rule A. The int8 differences come from int8 arithmetic that differs between ONNX Runtime's WebAssembly and CPU kernels. E-009 measured the same effect at the token level (26 of 16,793 tokens).

### Accuracy on dev (600 documents, 105,050 gold PII characters)

| Configuration | Runtime | Strict F1 | Leaked chars |
|---|---|---:|---:|
| RoBERTa fp32 + rule A | Python ONNX Runtime | 0.9931 | 13 |
| RoBERTa fp32 + rule A | Browser (WASM) | 0.9931 | 13 |
| RoBERTa int8 + rule A | Python ONNX Runtime | 0.992 | 18 |
| **RoBERTa int8 + rule A (deployed demo)** | **Browser (WASM)** | **0.9918** | **22** |
| *Full hybrid, rules A+B+C (server app, E-007)* | *Python* | *0.994* | *8* |

- **Speed under Node, single-threaded WASM, one window per call:** 600 documents in 349 s for int8 (about 0.58 s per document) and 639 s for fp32 (about 1.07 s per document).
- **Model downloads:** 125 MB (int8) vs 497 MB (fp32). The demo uses int8 for download size and speed. It misses 9 more characters than the full server hybrid; the Space card and the UI state this.

### Deployment

- **Public model repo:** `faceabdu11aahh/privymed-roberta-onnx`. It holds fp32 and int8 ONNX, the tokenizer, the label map, the export and train records with SHA-256 hashes, and the model card.
- **Static Space:** `faceabdu11aahh/privymed`, a static build of commit `504d774`. The page, JS, CSS and WebAssembly are served from the Space; the WASM file redirects to `*.hf.co` with CORS allowed and `application/wasm`. Hugging Face allows the Space's origin on model downloads. A strict CSP meta tag allows network access only to Hugging Face.
- **NOT VERIFIED:** the full in-browser run (download, inference, redaction) in a real browser. It was tested under Node only; the owner's browser check is pending.

## E-012 — Milestone 8 final evaluation, test-ID (v1) and test-OOD (ood_v1)

- **Date:** 2026-12-05/06. **One run**, commit `284dc24` (clean tree), systems fingerprint `f0ec1bc45e57…` equal to the one frozen in `data/manifests/ood_v1.json` before the test-OOD review started. Both manifests verified (SHA-256) before any test file was read.
- **Command:** `uv run privymed-final`. **Report:** `reports/eval/final/m8_final.json`. The script refuses a dirty tree, a changed fingerprint or a second run. Rehearsed on dev (`reports/eval/final/m8_dryrun_dev.json`, re-run after the test run so the record covers all five): the five non-LLM systems reproduce their earlier dev scores (regex 0.9798, Presidio 0.7309, RoBERTa 0.9838, DeBERTa 0.9945, hybrid 0.9942). The LLM path was not rehearsed through this script; it is the same runner code as E-006.
- **Systems:** the six pre-registered configurations (`configs/selected_models.yaml`): regex, Presidio, RoBERTa `roberta_s7`, DeBERTa `deberta_s42`, Qwen 3.5 4B prompt v2 (Ollama 0.40.21), hybrid (`roberta_s7` + rules A, B, C).
- **test-OOD gold:** reviewed by Claude (Anthropic) under the documented protocol; a random sample of 20 notes checked by the owner, agreement 77.7%.
- Strict micro F1 with the 95% document bootstrap (1,000 resamples, seed 0). "Missed" = gold PII characters not covered by any prediction.

### Headline results

| System | test-ID strict F1 [95% CI] | test-ID missed chars (of 198,012) | test-OOD strict F1 [95% CI] | test-OOD missed chars (of 36,262) |
|---|---|---:|---|---:|
| Regex | 0.9071 [0.9023, 0.9121] | 28,441 (14.4%) | 0.5127 [0.4915, 0.5365] | 19,445 (53.6%) |
| Presidio | 0.6793 [0.6733, 0.6855] | 25,155 (12.7%) | 0.5305 [0.5047, 0.5566] | 6,538 (18.0%) |
| RoBERTa | 0.9850 [0.9824, 0.9874] | 54 | 0.8074 [0.7843, 0.8299] | 462 (1.3%) |
| **DeBERTa** | **0.9952 [0.9940, 0.9963]** | **15** | **0.8515 [0.8312, 0.8704]** | **354 (1.0%)** |
| Qwen LLM | 0.9301 [0.9251, 0.9346] | 9,525 (4.8%) | 0.8200 [0.7987, 0.8404] | 2,146 (5.9%) |
| Hybrid | 0.9890 [0.9871, 0.9909] | 19 | 0.8318 [0.8087, 0.8540] | 418 (1.2%) |

- **In format (test-ID),** the transformers and the hybrid stay close to their dev scores (RoBERTa 0.984 → 0.985, hybrid 0.994 → 0.989, DeBERTa 0.9945 → 0.9952). Regex falls from 0.980 on dev to 0.907. A likely explanation, NOT VERIFIED (no error analysis is run on test): test-ID families use wordings the rules were not written for, since rule cues come from train/dev only, by design.
- **Out of format (test-OOD),** every system drops. The order of the trained systems is unchanged: DeBERTa, then the hybrid, then RoBERTa, but no transformer is near its in-format score. The LLM drops least (0.930 → 0.820) yet misses four to six times more characters than the transformers. Regex collapses (recall 0.372).
- **The hybrid over RoBERTa:** +0.004 strict F1 in format and +0.024 out of format, with fewer missed characters on both sets. **DeBERTa,** the pre-registered accuracy variant, is the best system on both sets; the hybrid (deployed in the web app) is second.

### Latency and throughput (same laptop, see Environment in PROJECT_STATUS)

Per-document p50, 3 repeated runs on the first 100 test-ID notes (LLM: 20), torch fixed at 8 CPU threads; the 5 warm-up notes are also in the timed sample; throughput from the scored whole-split run on test-ID (batched for the transformer systems).

| System | Device | p50 ms/doc (3 runs) | Throughput, docs/s |
|---|---|---|---:|
| Regex | CPU | 0.64 (0.640, 0.651, 0.631) | 1,133 |
| Presidio | CPU (spaCy) | 37.6 | 22.9 |
| RoBERTa | RTX 4050 | 13.9 | 47.4 |
| DeBERTa | RTX 4050 | 33.5 | 23.2 |
| Qwen LLM | RTX 4050 via Ollama | 3,880 (3,883, 3,865, 3,880) | 0.2 |
| Hybrid | RTX 4050 + CPU rules | 23.5 | 13.2 |

Exact per-run values are in the report. The LLM had 0 parse failures (test-ID 68 of 12,118 mentions hallucinated, test-OOD 13 of 2,036).

### Pre-registered sensitivity analysis (test-OOD, three golds)

| System | Planted only | Planted + review adds | Final gold |
|---|---|---|---|
| DeBERTa | 0.8191 (rank 1) | 0.8500 (1) | 0.8515 (1) |
| Hybrid | 0.7983 (3) | 0.8303 (2) | 0.8318 (2) |
| Qwen LLM | 0.8108 (2) | 0.8185 (3) | 0.8200 (3) |
| RoBERTa | 0.7730 (4) | 0.8059 (4) | 0.8074 (4) |
| Presidio | 0.5022 (5) | 0.5290 (5) | 0.5305 (5) |
| Regex | 0.4868 (6) | 0.5121 (6) | 0.5127 (6) |

- Kendall's tau against the final-gold ranking: strict F1 0.867 (planted only) and 1.0 (planted + adds); characters missed 1.0 on both.
- The only pair ordered differently is **hybrid vs LLM on the planted-only gold:** F1 difference −0.0125, paired 95% CI [−0.0301, 0.0057]. The CI includes 0, so the two are **not distinguishable** on that gold. Under the pre-registered reading, the headline needs no caveat.
- **Review-added spans:** 187 final-gold spans overlap no planted value. Each source had proposed exactly that span (same start, end and label) as a flag: DeBERTa 154, RoBERTa 153, hybrid 152, Presidio 117, review pattern 107, regex 89, LLM 87, name word 63. The trained systems' own proposals account for most added spans, so part of their gain from planted to final gold came through their own flags.

### Limits

- Synthetic data only; the test-OOD notes were written by a local LLM in unseen styles, and their gold was reviewed by Claude with a 20-note owner audit (77.7% agreement), not by multiple human annotators.
- Each latency figure is from one laptop and one session; the scores are deterministic, the timings are not.
- These results do not show suitability for real clinical data and make no compliance claim.

## E-013 — Detection model v1.1: word snap and clinical-code filter, dataset v1 / dev

- **Date:** 2026-12-06. **Dev only.** The test sets were spent at Milestone 8 (E-012), so **v1.1 has no test-set numbers**, and the E-012 results describe v1.0, not v1.1.
- **Commit:** `bb49ee6` (clean tree; every report in `reports/eval/v1.1/` records `dirty: false`). Re-run 2026-12-09: identical to the preview numbers below.
- **Why:** the owner's synthetic test note (`tests/fixtures/owner_test_note_2026-12-06.txt`) gave `[PATIENT_4]i`, `[HOSPITAL_3][ADDRESS_4]`, `[ID_3]-[ID_4]6` and `([ID_2])` on the v1.0 server app. Running the same file through the Python pipeline reproduces the download byte for byte, so upload, offset conversion and download are not involved. The cause is in the model output: the tokenizer splits words into pieces ("Lah" + "ore", "j" + "i", "V" + "6"), RoBERTa labelled the pieces of one word differently, and nothing made them agree. "ICD-10 E11.9" and "V4" were tagged as ID; train and dev contain no clinical codes at all.
- **Rules (hybrid, `src/privymed/hybrid/fusion.py`; ported to `web/src/infer/pipeline.ts`):**
  - **D `word_snap`:** a span edge inside a word (letters or digits on both sides) moves to the word's edge; the existing overlap step then keeps the longer span. No gold span in train (44,747) or dev (6,835) starts or ends inside a word.
  - **E `code_filter`:** ID spans whose whole text is an ICD-10 code (`E11.9`, `ICD-10 E11.9`) or a precordial ECG lead (`V4`, `V4-V6`) are dropped. No gold ID in train (5,616) or dev (203) has that shape.
- **Commands:** `uv run privymed-eval --system hybrid --split dev` with `--param word_snap=0 --param code_filter=0` for v1.0, without them for v1.1; `--param backend=onnx` for the server backbone; single-rule ablations with one rule off; `uv run python scripts/browser_parity.py --variant fp32|int8 --reports reports/eval/v1.1` after the matching Python reference runs (`--param backend=onnx|onnx-int8 --param regex_snap=0 --param regex_add=0`). Reports in `reports/eval/v1.1/`.

### Results (dev, 600 documents, 6,835 gold spans, 105,050 gold PII characters)

| System | Strict F1 v1.0 | Strict F1 v1.1 | Missed chars v1.0 | Missed chars v1.1 |
|---|---|---|---:|---:|
| Hybrid, PyTorch and ONNX fp32 (identical) | 0.9942 (TP 6,811, FP 55, FN 24) | **0.9961** (TP 6,817, FP 36, FN 18) | 8 | **7** |
| In-browser fp32 (rule A only in v1.0; A, D, E in v1.1) | 0.9931 | 0.9950 | 13 | 12 |
| In-browser int8 (the static demo) | 0.9918 | 0.9927 | 22 | 18 |

- **Ablation:** D alone gives the whole change (0.9961); E alone changes nothing (0.9942), because dev has nothing for it to act on. E's evidence is the owner's note and the regression tests (`tests/test_model_v11.py`, `web/src/infer/infer.test.ts`).
- **Browser port:** fp32 is identical to Python on 600/600 dev documents (0 spans only in either). int8 matches on 571/600 (v1.0: 564/600); the remaining differences are int8 kernel differences between ONNX Runtime and onnxruntime-web, as in E-011.
- **Owner's note after v1.1:** "Rubina ji", "Mayo Hospital Lahore" (as one HOSPITAL), "V4-V6" and "ICD-10 E11.9" come out right. Still missed: "Bilal" in the Roman-Urdu line and the Urdu-script name (task 4.5, idea R14).

### Limits

- Dev was seen during development of v1.0 and v1.1. The dev gain is a check that the rules do no harm, not an unbiased estimate.
- Rule E is a shape filter. A real identifier shaped like an ICD-10 code (a letter and two digits) would be dropped. None exists in train or dev, but other hospitals' formats are unknown. A learned fix is idea R13.
- No test-set result exists for v1.1, and none will: the next accuracy claim needs a new evaluation set (task 3.8).

## E-014 — CPU-only speed and memory of the hybrid (launch plan 2.3), dataset v1 / dev

- **Date:** 2026-12-09. **Machine: laptop, CPU only, not a server.** AMD Ryzen 7 (Family 25 Model 68), 8 cores / 16 threads, 16.5 GB RAM, Windows 11, on mains power at start and end. ONNX Runtime `CPUExecutionProvider` only; workers run with `CUDA_VISIBLE_DEVICES=""` and do not import PyTorch.
- **Commit:** `a8362e9` (clean). **Command:** `uv run python scripts/benchmark_cpu.py` (3 rounds, configuration order shuffled per round, seed 23). **Report:** `reports/eval/v1.1/cpu_benchmark.json`.
- **System:** hybrid with v1.1 rules on ONNX fp32: `roberta_s7` (shipped, 497 MB) and `deberta_s42` (task 2.5 candidate, 736 MB).
- **Notes:** "short" = the first 300 dev notes (mean 473 characters, 67 words); "long" = 60 notes made by joining 5 dev notes each (mean 2,375 characters, 333 words). Single = one note per call; batch32 = 32 notes per call.

### Results (median of 3 rounds; notes per hour range in brackets; latency per single-note call)

| Model / setting | Short notes/h | Short p50 / p95 ms | Long notes/h | Long p50 / p95 ms | Peak MB | Load s |
|---|---:|---:|---:|---:|---:|---:|
| RoBERTa, 1 note, 2 threads | 13,400 [12,600–22,400] | 214 / 652 | 2,100 [2,000–3,700] | 1,716 / 2,375 | 735 | 1.0 |
| RoBERTa, 1 note, 4 threads | 23,300 [18,700–23,400] | 118 / 371 | 3,700 [3,000–3,700] | 1,002 / 1,383 | 736 | 1.0 |
| RoBERTa, 1 note, 8 threads | 32,600 [29,200–34,900] | 87 / 278 | 5,000 [4,300–5,200] | 721 / 1,070 | 736 | 1.0 |
| RoBERTa, 32 notes, 8 threads | 9,500 [9,100–10,900] | — | 3,200 [3,100–3,600] | — | 2,991 | 1.1 |
| DeBERTa, 1 note, 2 threads | 14,300 [14,000–23,400] | 197 / 614 | 2,700 [2,200–3,600] | 1,225 / 2,165 | 1,225 | 2.0 |
| DeBERTa, 1 note, 4 threads | 24,600 [20,000–24,700] | 110 / 342 | 3,700 [3,100–4,100] | 990 / 1,386 | 1,226 | 2.0 |
| DeBERTa, 1 note, 8 threads | 35,300 [30,000–35,500] | 77 / 250 | 5,100 [4,400–5,100] | 730 / 1,034 | 1,226 | 2.0 |
| DeBERTa, 32 notes, 8 threads | 10,700 [9,600–10,800] | — | 3,200 [2,700–3,200] | — | 3,847 | 2.0 |

- **On CPU, DeBERTa is not slower than RoBERTa:** its short-note medians are 5–8% higher than RoBERTa's (inside the round-to-round spread), and on long notes it is level or ahead, while it was slower on the GPU (E-012: 33.5 vs 13.9 ms). A likely reason, not measured here: its tokenizer splits dev notes into fewer pieces (mean 127 vs 160 tokens, `reports/data/v1_token_stats.json`). It needs 1.7x the memory (1,226 vs 736 MB) and 1.5x the disk.
- **Batching 32 notes is slower than one at a time**, and uses 3–4 GB. Likely cause: every note in a batch is padded to the longest one. The server app sends one note per call.
- **Threads:** going from 2 to 8 threads gives about 2.4x on short notes.
- **Variance:** the same setting varied by up to 1.85x between rounds (largest at 2 threads, where round 3 was much faster for both models). The laptop's clock and power state were not controlled, so medians are a rough guide only.

### Limits

- One laptop, not a server; hospital hardware, virtualisation and other load will differ. The pilot hospital's server number replaces this (task 2.3 note).
- Dev notes only; real hospital notes may be longer.
- Timing is detection plus rules, not the HTTP layer, sign-in or the database.

## E-015 — Detection model v1.2: punctuation merge, dataset v1 / dev

- **Date:** 2026-12-09. **Dev only;** v1.2 has no test-set numbers (the test sets were spent at E-012).
- **Commit:** `7106f25` (clean tree; every report in `reports/eval/v1.2/` records `dirty: false`), identical to the preview run before the commit. Ablation `hybrid_v1_dev_backendonnx_punct_merge0.json`: the server hybrid scores the same with rule F off.
- **Why:** the owner's real-browser check of the public demo (int8, in the browser) gave `[EMAIL_1].[EMAIL_2]` for "rubina.qureshi68@example.com" in `tests/fixtures/owner_test_note_2026-12-06.txt`. The Python int8 configuration reproduces the split; the server hybrid does not, because regex rule B joins it. The browser runs no regex rules.
- **Rule F `punct_merge`** (`src/privymed/hybrid/fusion.py`, ported to `web/src/infer/pipeline.ts`): two spans of the same type separated only by `.` `-` `/` `@`, with no whitespace, become one span. It runs after overlap resolution and before rule E. No pair of gold spans in train (44,747) or dev (6,835) has the same type and only these characters between them.
- **Commands:** as E-013. Server: `uv run privymed-eval --system hybrid --split dev --param backend=onnx`. Browser references: `--param regex_snap=0 --param regex_add=0` with `backend=onnx` and `backend=onnx-int8`, then `scripts/browser_parity.py --variant fp32|int8 --reports reports/eval/v1.2`.

### Results (dev, 600 documents, 6,835 gold spans, 105,050 gold PII characters)

| System | v1.1 strict F1, missed chars | v1.2 strict F1, missed chars |
|---|---|---|
| Server hybrid (ONNX fp32, rules A–F) | 0.9961, 7 | 0.9961, 7 (TP 6,817, FP 36, FN 18) |
| In-browser fp32 (rules A, D, E, F) | 0.9950, 12 | **0.9961, 7** |
| Python int8 reference (same rules) | 0.9932, 17 | 0.9939, 14 |
| In-browser int8 (the public demo) | 0.9927, 18 | **0.9938, 13** |

- **Server:** the same scores as v1.1. Rule B already did this job.
- **Browser fp32:** 600/600 documents identical to Python. With rule F it reaches the server's score without any regex rules.
- **Browser int8:** 575/600 documents identical to the Python int8 run (v1.1: 571/600). The rest are int8 kernel differences between ONNX Runtime and onnxruntime-web, as in E-011.
- **Owner's note:** the int8 configuration now gives one EMAIL span (`tests/test_model_v12.py`).

### Limits

- Dev was seen during development. The gain checks that the rule does no harm on dev; it is not an unbiased estimate.
- A real text could hold two different identifiers of one type joined by these characters, such as a date range written "03/2024-04/2024". Rule F would join them into one span. Both are still redacted, but they count as one entity. Train and dev contain no such case.

## E-016 — Rules for the v2 types (`regex_v2`), dataset v2 / dev (PKLI P2)

- **Date:** 2026-12-17. **Dev only.** The held-out eval-v2 set (`data/manifests/v2.json`, frozen at `649ea7a`) was not opened; it is run once at the end of the P3 bake-off.
- **Commit:** `adae9d6`. Command: `uv run --no-sync privymed-eval --system regex_v2 --manifest data/manifests/v2.json --split dev --report-dir reports/eval/v2` (`reports/eval/v2/regex_v2_v2_dev.json`).
- **What:** `src/privymed/detectors/regex_v2.py` = the v1 rules plus shape rules (URL, IP, IBAN, card, plate) and cue rules (GOV_ID, accounts and wallets, device serials, ages, LOCATION, GROUP, OCCUPATION, EMPLOYER). Cues in `detectors/cues.py`, each tested to occur in v2 train/dev (`tests/test_cues.py`). One dev iteration: upper-case URLs, an IP before a full stop, plate-shaped IDs and dates (`MRN-2017`, `AUG-2020`) and upper-case `AGE:`.

### Results (v2 dev, 900 documents, 11,404 gold spans, 163,495 gold identifier characters)

Strict micro: precision 0.993, recall 0.812, F1 0.893 (95% CI 0.886 to 0.901); 22,237 gold characters missed (13.6%).

| Type | P | R | F1 | | Type | P | R | F1 |
|---|---|---|---|---|---|---|---|---|
| PATIENT | 0.963 | 0.642 | 0.771 | | AGE | 0.997 | 0.991 | 0.994 |
| STAFF | 0.996 | 0.751 | 0.857 | | GOV_ID | 1.000 | 0.986 | 0.993 |
| DATE | 1.000 | 0.999 | 1.000 | | FINANCIAL | 1.000 | 1.000 | 1.000 |
| PHONE | 1.000 | 1.000 | 1.000 | | VEHICLE | 1.000 | 0.982 | 0.991 |
| EMAIL | 1.000 | 1.000 | 1.000 | | WEB | 1.000 | 1.000 | 1.000 |
| CNIC | 0.996 | 1.000 | 0.998 | | DEVICE_ID | 1.000 | 0.961 | 0.980 |
| ID | 1.000 | 0.950 | 0.974 | | LOCATION | 1.000 | 0.381 | 0.552 |
| ADDRESS | 1.000 | 0.994 | 0.997 | | OCCUPATION | 1.000 | 0.320 | 0.484 |
| HOSPITAL | 0.991 | 0.854 | 0.918 | | EMPLOYER | 1.000 | 0.938 | 0.968 |
| | | | | | GROUP | 1.000 | 0.530 | 0.693 |

- The structured new types (WEB, FINANCIAL, GOV_ID, VEHICLE, DEVICE_ID, AGE) are well covered by rules on dev. LOCATION, OCCUPATION and GROUP without a cue are mostly missed, as expected: they need the model (E-017).
- **Limits:** dev was used to write the rules, so these numbers are optimistic; the v2 data comes from the same generator author as the rules (CLAUDE.md rule 3); synthetic only.

## E-017 — RoBERTa recipe on dataset v2 (19 types), v2 / dev (PKLI P2)

- **Date:** 2026-12-17, laptop GPU on mains power. **Dev only;** eval-v2 not opened.
- **Training:** `uv run --no-sync privymed-train --config configs/train/roberta_v2.yaml` at commit `efa6921` (clean). The v1 recipe unchanged (E-004 hyper-parameters, seed 7), 37 labels. Best dev strict F1 0.9314 at epoch 2 of 4; 556 s; peak GPU memory 3.7 GiB (`reports/train/roberta_v2_s7.json`). Weights in `models/roberta_v2_s7` (not in git).
- **Evaluation:** `uv run --no-sync privymed-eval --system transformer --manifest data/manifests/v2.json --split dev --param checkpoint=models/roberta_v2_s7 --report-dir reports/eval/v2` (`reports/eval/v2/transformer_v2_dev_roberta_v2_s7.json`).

### Results (v2 dev, 900 documents, 11,404 gold spans, 163,495 gold identifier characters)

Model alone, no rules: strict micro precision 0.925, recall 0.938, F1 0.931 (95% CI 0.926 to 0.937); macro F1 0.869; **375 gold characters missed (0.23%)**, against 22,237 (13.6%) for the rules alone (E-016).

| Type | P | R | F1 | | Type | P | R | F1 |
|---|---|---|---|---|---|---|---|---|
| PATIENT | 0.941 | 0.958 | 0.950 | | AGE | 0.945 | 1.000 | 0.972 |
| STAFF | 0.987 | 0.967 | 0.977 | | GOV_ID | 0.404 | 0.434 | 0.419 |
| DATE | 1.000 | 1.000 | 1.000 | | FINANCIAL | 0.757 | 0.704 | 0.730 |
| PHONE | 0.943 | 1.000 | 0.970 | | VEHICLE | 0.973 | 0.982 | 0.977 |
| EMAIL | 0.665 | 0.802 | 0.728 | | WEB | 0.935 | 0.951 | 0.943 |
| CNIC | 0.859 | 1.000 | 0.924 | | DEVICE_ID | 0.851 | 0.845 | 0.848 |
| ID | 0.927 | 0.785 | 0.850 | | LOCATION | 0.896 | 0.924 | 0.910 |
| ADDRESS | 0.970 | 1.000 | 0.985 | | OCCUPATION | 0.758 | 0.805 | 0.781 |
| HOSPITAL | 0.988 | 0.996 | 0.992 | | EMPLOYER | 0.887 | 0.979 | 0.931 |
| | | | | | GROUP | 0.712 | 0.564 | 0.629 |

- **Model and rules are complementary.** The model finds what rules miss (LOCATION 0.910 vs 0.552, OCCUPATION 0.781 vs 0.484, names); the rules are near-perfect where the model confuses look-alike numbers (GOV_ID 0.419 vs 0.993, FINANCIAL 0.730 vs 1.000, EMAIL 0.728 vs 1.000, and CNIC false positives, mostly NICOP and B-form numbers that have the CNIC shape). A v2 hybrid (model + `regex_v2`) is the next measurement (P3).
- **GROUP is the weakest type** (recall 0.564): castes such as "Awan" or "Syed" are also surnames, and the dev split uses different word lists from train (pools are partitioned per split).
- **Not comparable with v1 numbers:** v2 dev has 19 types, new document families and held-out word lists; v1 dev F1 (0.984, E-009) is on 9 types.
- **Limits:** one seed; dev was used to pick the epoch; synthetic data from the same author as the rules and templates.

## E-018 — Hybrid v2 (RoBERTa v2 + `regex_v2` + rule G), v2 / dev (PKLI P3)

- **Date:** 2026-12-17. **Dev only;** eval-v2 not opened. Commit `b1c1adf`.
- **Command:** `uv run --no-sync privymed-eval --system hybrid --manifest data/manifests/v2.json --split dev --param checkpoint=models/roberta_v2_s7 --param v2=1 --report-dir reports/eval/v2` (`reports/eval/v2/hybrid_v2_dev_roberta_v2_s7_v21.json`).
- **What:** the v1 hybrid rules A to F, with the v2 rules (`regex_v2`), rules B and C extended to GOV_ID, FINANCIAL, VEHICLE, WEB, DEVICE_ID and AGE, and new rule G (a model span overlapped by a differently labelled regex span of those types takes the regex span). Rule G was designed from the E-017 dev confusions (NICOP and B-form called CNIC); its effect is measured on the same dev set, so it is optimistic.

### Results (v2 dev, 900 documents, 163,495 gold identifier characters)

Strict micro F1 **0.965** (precision 0.965, recall 0.965; 95% CI 0.961 to 0.969), macro F1 0.950; **298 gold characters missed (0.18%)**, against 375 for the model alone (E-017) and 22,237 for the rules alone (E-016).

| Type | F1 model (E-017) | F1 hybrid v2 | | Type | F1 model | F1 hybrid v2 |
|---|---|---|---|---|---|---|
| PATIENT | 0.950 | 0.955 | | AGE | 0.972 | 0.970 |
| STAFF | 0.977 | 0.981 | | GOV_ID | 0.419 | 0.929 |
| DATE | 1.000 | 1.000 | | FINANCIAL | 0.730 | 0.994 |
| PHONE | 0.970 | 1.000 | | VEHICLE | 0.977 | 1.000 |
| EMAIL | 0.728 | 1.000 | | WEB | 0.943 | 1.000 |
| CNIC | 0.924 | 0.998 | | DEVICE_ID | 0.848 | 0.977 |
| ID | 0.850 | 0.975 | | LOCATION | 0.910 | 0.921 |
| ADDRESS | 0.985 | 0.985 | | OCCUPATION | 0.781 | 0.789 |
| HOSPITAL | 0.992 | 0.992 | | EMPLOYER | 0.931 | 0.950 |
| | | | | GROUP | 0.629 | 0.643 |

- The rules fix the number types; what remains is in the types only the model can find: GROUP (0.643), OCCUPATION (0.789; not redacted by default), LOCATION (0.921). These decide the bake-off.

## E-019 — Bake-off candidates on v2 / dev (PKLI P3)

- **Date:** 2026-12-17 (training) and 2026-12-18 (scoring); laptop GPU on mains power. **Dev only;** eval-v2 not opened.
- **Training** (`configs/train/<name>.yaml`, reports in `reports/train/`): DeBERTa-v3-base (`deberta_v2`: 2,222 s, 5.4 GiB, best epoch 3), OpenMed PII SuperClinical Small (`openmed_small_v2`: 665 s, 4.5 GiB, best epoch 4), mmBERT-base (`mmbert_v2`: 13,642 s, 6.2 GiB peak, above the 6 GB card, so Windows spilled into system memory, best epoch 3). Every candidate got a fresh 37-label head and the same v2 train data and recipe.
- **Scoring:** `privymed-eval --system transformer|hybrid --manifest data/manifests/v2.json --split dev --param checkpoint=models/<run> [--param v2=1]` (`reports/eval/v2/`). Latency: PyTorch on the laptop GPU, mean ms per document from those reports, one run each (indicative only; CPU speed after the choice).

### Results (v2 dev, 900 documents, 163,495 gold identifier characters)

| System | Strict F1 | Missed chars | GROUP | LOCATION | OCCUPATION | EMPLOYER | GOV_ID | ms/doc (GPU) |
|---|---|---|---|---|---|---|---|---|
| Rules only (`regex_v2`) | 0.893 | 22,237 | 0.693 | 0.552 | 0.484 | 0.968 | 0.993 | 1.3 |
| RoBERTa alone | 0.931 | 375 | 0.629 | 0.910 | 0.781 | 0.931 | 0.419 | 14.7 |
| RoBERTa hybrid | 0.965 | **298** | 0.643 | 0.921 | 0.790 | 0.950 | 0.929 | 17.1 |
| DeBERTa-v3 alone | 0.955 | 325 | 0.647 | 0.956 | 0.786 | 0.714 | 0.468 | 29.2 |
| DeBERTa-v3 hybrid | **0.972** | 311 | 0.683 | 0.961 | 0.790 | 0.766 | 0.938 | 70.5 |
| OpenMed Small alone | 0.949 | 458 | 0.601 | 0.949 | 0.908 | 0.462 | 0.574 | 19.0 |
| OpenMed Small hybrid | 0.966 | 481 | 0.613 | 0.967 | **0.908** | 0.546 | 0.993 | 19.6 |
| mmBERT alone | 0.919 | 1,349 | 0.856 | 0.943 | 0.632 | 0.688 | 0.345 | 34.7 |
| mmBERT hybrid | 0.968 | 1,094 | **0.910** | 0.963 | 0.637 | 0.750 | 0.947 | 26.1 |

- **No candidate wins everything on dev.** RoBERTa hybrid leaves the fewest characters visible; DeBERTa-v3 hybrid has the best strict F1; mmBERT is clearly best on GROUP (religion, caste, ethnicity: 0.910 vs 0.61 to 0.68) but leaves the most characters; OpenMed Small is best on OCCUPATION (0.908) but weak on EMPLOYER.
- **mmBERT's GROUP lead** fits its multilingual pre-training (castes and sects are South Asian words), but its DEVICE_ID and VEHICLE are weak alone (0.083, 0.715); the rules repair them in the hybrid.
- **Limits:** one seed each; dev picked the epoch; the GPU latency is one run per system and the DeBERTa hybrid figure (70.5 ms) is far above DeBERTa alone (29.2 ms), so it is probably disturbed by other load: NOT VERIFIED; synthetic data only.

## E-020 — The single eval-v2 run of the bake-off (PKLI P3)

- **Date:** 2026-12-18. `uv run --no-sync python scripts/eval_v2_final.py` at commit `cce7e41` (clean), pre-registration `configs/bakeoff_v2.yaml` (commit `bc1212c`, SHA-256 `4b3cdb0b99ee...`). Report: `reports/eval/v2/final/eval_v2_final.json`. **Run once; nothing was tuned after it.** Laptop GPU on mains power.
- **Data:** eval-v2 (`data/manifests/v2.json`, `test_id`, 1,500 documents, 19,836 gold spans): held-out template families and word lists, never opened before this run.

### Results (eval-v2)

Primary metric (pre-registered): gold characters left visible over the types redacted by default (all but AGE, OCCUPATION, EMPLOYER; 260,883 gold characters).

| System | Missed (default types) | Missed (all) | Strict F1 | False positives | GROUP F1 | ms/doc (GPU) |
|---|---|---|---|---|---|---|
| Rules only | 52,306 | 60,101 | 0.824 | 303 | 0.000 | 1.4 |
| RoBERTa alone | 1,212 | 1,244 | 0.941 | 1,276 | 0.496 | 25.4 |
| RoBERTa hybrid | 244 | 265 | 0.963 | 767 | 0.496 | 33.4 |
| DeBERTa-v3 alone | 130 | 166 | 0.964 | 925 | 0.625 | 55.2 |
| DeBERTa-v3 hybrid | 125 | 160 | 0.975 | 542 | **0.727** | 56.8 |
| OpenMed Small alone | 226 | 361 | 0.955 | 1,139 | 0.379 | 27.8 |
| **OpenMed Small hybrid** | **74** | 179 | **0.976** | 543 | 0.406 | 33.2 |
| mmBERT alone | 343 | 438 | 0.914 | 2,831 | 0.425 | 70.6 |
| mmBERT hybrid | 261 | 341 | 0.934 | 2,083 | 0.673 | 67.7 |

- **By the pre-registered rule, OpenMed Small hybrid comes first** (74 characters missed), with the best strict F1 (0.976) and the speed of the current RoBERTa hybrid. No other system is within 10% of its missed count, so the speed clause does not apply.
- **Its weak point is GROUP** (religion, sect, caste, ethnicity: F1 0.406), the owner's new hidden type; DeBERTa-v3 hybrid does best there (0.727) and is second overall (125 missed), at about 1.7x the GPU time. GROUP spans are short words, so they weigh little in a character count.
- **The v2 hybrid rules help every model:** missed characters fall by 2 to 5x and false positives by about 40%.
- **mmBERT's dev lead on GROUP did not hold on eval-v2** (0.673 vs 0.910 on dev), and it has the most false positives.
- **Limits:** one seed per model; synthetic data from the same author as templates and rules; held-out families and word lists, but the same generator; GPU latency is one run per system (CPU speed: NOT MEASURED); no real notes (task 3.8 / PKLI P4). The choice is the owner's.

## E-021 — Model v2.0 candidate (OpenMed Small hybrid) with rule H, v2 / dev

- **Date:** 2026-12-18, after the owner chose OpenMed PII Small hybrid as model v2.0. **Dev only:** eval-v2 is spent (E-020) and is not run again; the eval-v2 numbers in E-020 are for the system without rule H.
- **Commit:** `9f6e5ce`. `privymed-eval --system hybrid --manifest data/manifests/v2.json --split dev --param checkpoint=models/openmed_small_v2_s42 --param v2=1` (`reports/eval/v2/hybrid_v2_dev_openmed_small_v2_s42_v21.json`, overwritten from E-019).
- **Rule H** (`hybrid/fusion.py`, v2 mode): a GROUP span over "Christian / Shia" is split at the " / ". On dev, 122 of the 137 GROUP misses of the OpenMed hybrid were such merged pairs; 15 were ethnicities labelled LOCATION, HOSPITAL or EMPLOYER, or missed.
- **Dev results:** GROUP F1 0.613 to **0.928** (precision 0.905, recall 0.953); strict micro F1 0.966 to **0.974**; gold characters missed unchanged at 481 (the rule only fixes boundaries, so nothing more is hidden or revealed).
- **Limits:** designed and measured on the same dev set; no word list was added (the generator's word lists are split by family and split, so a list built from train would not cover dev or eval words, and a full list would leak the eval pools).

## E-022 — ONNX export of model v2.0 (OpenMed Small), v2 / dev

- **Date:** 2026-12-18, commit `c0a20bb`. `uv run --no-sync privymed-onnx-export --checkpoint models/openmed_small_v2_s42 --out models/onnx/openmed_small_v2_s42`: fp32 565.8 MB, int8 (dynamic) 160.5 MB; record with file and source-weight SHA-256 in `models/onnx/openmed_small_v2_s42/privymed_onnx_record.json` (not in git; fp32 SHA-256 `231bb1fc...462639`, source weights `c7a174fe...699ba3`). Logit parity on the exporter's fixed v1 dev sample: fp32 argmax agreement 1.0 (max logit difference 1.4e-5); int8 0.997 (28 token disagreements).
- **Span parity on all 900 v2 dev notes** (hybrid v2, `scripts/compare_predictions.py`, `reports/eval/compare_hybrid_v2_dev_openmed_small_v2_s42_v21__*.json`):
  - **ONNX fp32: 900 of 900 notes identical to PyTorch.** Strict F1 0.974, 481 characters missed (as E-021).
  - **ONNX int8: 638 of 900 identical;** strict F1 0.965 and 1.08% of gold characters missed (1,761), against 0.29% for fp32. **int8 is not good enough to ship**; the in-browser demo, which needs int8, stays on model v1.2.

## E-023 — Model v2.0 after the review's rule G change, v2 / dev

- **Date:** 2026-12-18, commit `864c712` (rule G changed at `1b7a641`: the regex span must cover 80% of the model span and must not turn a redacted type into an off-by-default one). **Dev only;** eval-v2 is spent and was not run again.
- **Commands:** `privymed-eval --system hybrid --manifest data/manifests/v2.json --split dev --param checkpoint=models/openmed_small_v2_s42 --param v2=1 --param backend=torch|onnx` (`reports/eval/v2/hybrid_v2_dev_backend{torch,onnx}_openmed_small_v2_s42_v21.json`).
- **Results:** strict F1 0.974 (precision 0.966, recall 0.983), GROUP F1 0.928, as in E-021; **gold characters missed 481 to 439** (0.29% to 0.27%): the stricter rule G no longer replaces long model spans with short regex spans. PyTorch and ONNX fp32: 900 of 900 dev notes identical (`reports/eval/compare_hybrid_v2_dev_backendtorch_*__*backendonnx*.json`).

## E-024 — Model v2.0 in the browser, v2 / dev

- **Date:** 2026-12-23. **Question:** can the public demo run v2.0? Dynamic int8 was not good enough (E-022: 1.08% of characters missed).
- **Method:** `privymed.onnx.web` stores the word-embedding table (one scale per row) and the MatMul weights (one scale per output column) as int8 and keeps all arithmetic in fp32. 566 MB becomes 143.9 MB, and predictions do not depend on the batch. The browser also gets the v2 rules (generated from `regex_v2.py` by `scripts/export_browser_rules.py`), rules B, C, G and H, and a DeBERTa tokenizer.
- **Command:** `uv run python scripts/browser_parity.py` (`reports/eval/v2/browser_parity_dev_web.json`; onnxruntime-web, WebAssembly, under Node). **Dev only;** eval-v2 is spent and was not run.

| 900 v2 dev notes | Strict F1 | Characters missed (of 163,495) |
|---|---:|---:|
| Server hybrid, fp32 | 0.974 | 439 (0.27%) |
| **Browser** | **0.974** | **468 (0.29%)** |
| Dynamic int8 (E-022) | 0.965 | 1,761 (1.08%) |

- **Parity:** tokens and offsets identical on 900 notes plus 7 edge cases; spans identical to Python with the same model file on 900 of 900 notes. 878 of 900 notes are identical to the server's fp32 hybrid.
- **Limits:** synthetic notes used during development, so optimistic; no held-out number for this variant.
