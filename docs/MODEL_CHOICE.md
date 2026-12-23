# Which model should the product ship?

## Decision for model v2.0 (owner, 2026-12-18, PKLI upgrade P3)

**Model v2.0 is OpenMed PII SuperClinical Small, fine-tuned on dataset v2 (19 types), inside the v2 hybrid (`regex_v2` rules and rule G).** The owner chose it on the decision card in the project chat on 2026-12-18, after the single eval-v2 run (E-020, `docs/MODEL_BAKEOFF.md`).

- **Why:** fewest identifier characters left visible on eval-v2 over the default-redacted types (74 of 260,883; DeBERTa-v3 hybrid 125; RoBERTa hybrid 244), the best strict F1 (0.976), at the GPU speed of the current RoBERTa hybrid.
- **Known weakness:** GROUP (religion, sect, caste, ethnicity), F1 0.406 on eval-v2, against 0.727 for DeBERTa-v3. Follow-up: rules for GROUP from train/dev, measured on dev only (eval-v2 is spent).
- **Licence:** Apache-2.0 (model card of `OpenMed/OpenMed-PII-SuperClinical-Small-44M-v1`; base model microsoft/deberta-v3-small, MIT). Attribution in `NOTICE`.
- **Model v1.2 (RoBERTa, 9 types) stays available**; the public static demo stayed on v1.2 until 2026-12-23, when an in-browser version of v2.0 worked (E-024).

## Earlier decision (task 2.5)

## Decision (owner, 2026-12-09)

**The product keeps the RoBERTa hybrid (option A) as its detection model.**

Reasons:
- **Accuracy:** almost the same as DeBERTa's.
- **Memory:** 736 MB peak, against 1.2 GB for DeBERTa (§4).
- **Download:** smaller, 497 MB against 736 MB.
- **One model everywhere:** the same model runs in the public demo. DeBERTa has no working in-browser version.

**Follow-up:** re-compare both models on the pilot hospital's held-out notes (task 3.8).

The rest of this page is the evidence prepared for the decision. Every number comes from a committed report, and the source is named next to it.

## The two candidates

| | **A. RoBERTa hybrid** (ships today) | **B. DeBERTa hybrid** |
|---|---|---|
| Model | `roberta_s7`, ONNX fp32 | `deberta_s42`, ONNX fp32 |
| Rules | v1.1 rules A–E (the same for both) | v1.1 rules A–E |
| Release | detection model v1.1 | would be detection model v2.0, a new release |

B uses the same rules and code path. It is the same hybrid with a different `model_dir`, and `--param backend=onnx` already accepts either model.

## 1. Accuracy on the frozen test sets (v1.0 only, E-012)

Source: `reports/eval/final/m8_final.json`, summarised in `docs/REPORT.md` §4.2. The test sets ran once at Milestone 8 and cannot be run again.

| System | test-ID strict F1 [95% CI] | test-ID missed PII chars | test-OOD strict F1 [95% CI] | test-OOD missed PII chars |
|---|---|---:|---|---:|
| DeBERTa alone | 0.9952 [0.9940, 0.9963] | 15 of 198,012 | 0.8515 [0.8312, 0.8704] | 354 of 36,262 (1.0%) |
| RoBERTa hybrid v1.0 | 0.9890 [0.9871, 0.9909] | 19 of 198,012 | 0.8318 [0.8087, 0.8540] | 418 of 36,262 (1.2%) |

- **Test-ID:** the confidence intervals do not overlap, so DeBERTa alone is better than the v1.0 hybrid.
- **Test-OOD:** the intervals overlap, and no paired test was pre-registered for this pair.
- **What was never tested:** DeBERTa *with* the rules (option B) and the v1.1 rules on either model. Neither has a test-set number. An accuracy claim for either v1.1 system needs a new evaluation set (task 3.8).

## 2. Accuracy on dev (v1.1 rules, E-013, clean commit `bb49ee6`)

Source: `reports/eval/v1.1/`. Dev has 600 notes and 6,835 gold spans. It was used for tuning, so these numbers are optimistic for both systems.

| System | Strict F1 | TP / FP / FN | Missed PII chars | Report |
|---|---:|---|---:|---|
| DeBERTa hybrid, v1.1 rules (B) | 0.9969 | 6,816 / 24 / 19 | 4 | `hybrid_v1_dev_backendonnx_deberta_s42.json` |
| DeBERTa hybrid, v1.0 rules | 0.9966 | 6,815 / 27 / 20 | 4 | `…deberta_s42_code_filter0_word_snap0.json` |
| DeBERTa alone | 0.9945 | 6,815 / 56 / 20 | 4 | `onnx_v1_dev_model_dirmodels/onnx/deberta_s42.json` |
| RoBERTa hybrid, v1.1 rules (A) | 0.9961 | 6,817 / 36 / 18 | 7 | `hybrid_v1_dev_backendonnx.json` |

- **On dev the two are close.** B has 12 fewer false positives and 3 fewer missed characters; A has one fewer missed span.
- **Earlier evidence on seed noise:** at Milestone 4, DeBERTa's dev lead over RoBERTa was within seed noise (E-003–E-005), and RoBERTa was chosen for speed and size. The test sets later showed DeBERTa ahead.

## 3. The owner's test note (an anecdote, not a measurement)

On `tests/fixtures/owner_test_note_2026-12-06.txt`, DeBERTa produced none of the four v1.0 errors, even with the v1.0 rules, and it also caught "Bilal". RoBERTa needed the v1.1 rules to fix them. This is one synthetic note, so it says nothing general.

## 4. Size, memory and speed

| | A. RoBERTa | B. DeBERTa | Source |
|---|---:|---:|---|
| ONNX fp32 file | 497 MB | 736 MB | export records (`models/onnx/*/privymed_onnx_record.json`; DeBERTa copied to `reports/eval/v1.1/onnx_export_deberta_s42.json`) |
| fp32 matches PyTorch (argmax, dev parity windows) | identical (E-009) | identical: 0 of 9,243 tokens differ | same |
| int8 (browser) variant | 125 MB, usable (E-009, E-010) | **broken**: argmax agrees on 4.9% of tokens | same |
| GPU p50 per note (E-012, RTX 4050) | 23.5 ms (hybrid) | 33.5 ms (DeBERTa alone) | `docs/REPORT.md` §4.3 |
| CPU short notes/hour, 1 note per call, 2 / 8 threads | 13,400 / 32,600 | 14,300 / 35,300 | E-014, `reports/eval/v1.1/cpu_benchmark.json` |
| CPU long notes (333 words)/hour, 2 / 8 threads | 2,100 / 5,000 | 2,700 / 5,100 | same |
| CPU p50 per short note, 8 threads | 87 ms | 77 ms | same |
| CPU peak memory, 1 note per call | 736 MB | 1,226 MB | same |
| Model load time | 1.0 s | 2.0 s | same |

**CPU numbers are from a laptop, CPU only, not a server** (E-014). On CPU, DeBERTa is **not** slower: its medians are level with or up to 8% above RoBERTa's, inside the round-to-round spread (up to 1.85x). A likely reason, not measured: its tokenizer splits dev notes into fewer pieces (127 vs 160 tokens on average). The launch plan's "slower" holds on the GPU only. The real costs are memory (1.7x) and disk (1.5x).

## 5. What each choice means for the product

**A. Keep the RoBERTa hybrid**
- Nothing changes: the server and the browser demo run the same model.
- It has the only shipped system with real test numbers (v1.0, E-012).
- It misses more on test (19 vs 15 characters in format; 1.2% vs 1.0% out of format, DeBERTa alone).

**B. Switch the server to the DeBERTa hybrid**
- **Accuracy:** it is the more accurate model on both test sets (alone, v1.0) and on dev (with the rules).
- **Size:** it is a new release (model v2.0) with a 736 MB download instead of 497 MB, and about 490 MB more memory (1.2 GB vs 0.7 GB peak). CPU speed is about the same (§4).
- **No in-browser DeBERTa:** the int8 export is broken. The public demo, which runs in the browser, would keep RoBERTa int8, so the demo and the hospital product would run different models. The demo page would have to say so.
- **Claims:** the same limits as A for v1.1. Any accuracy wording must name the system that was measured (for example, "DeBERTa alone, v1.0, measured on a published synthetic benchmark"), until task 3.8 measures the shipped system.

**C. Decide after a new evaluation set (task 3.8)**
- Run both v1.1 systems once on a fresh set, then choose.
- Phase 2 ships A in the meantime.

## 6. Questions put to the owner (answered by the decision above)

1. Is the accuracy gain worth a 240 MB larger download and about 490 MB more memory per server, at about the same CPU speed?
2. Is it acceptable for the browser demo and the hospital product to run different models?
3. Should the decision wait for task 3.8 (option C)?
