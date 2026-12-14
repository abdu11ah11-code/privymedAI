# Roadmap

The milestones below (research build) are done. Work from 2026-12-06 follows the binding launch plan, [plans/LAUNCH_PLAN.md](../plans/LAUNCH_PLAN.md) (current phase there).

Status values: NOT STARTED · IN PROGRESS · DONE (verified) · BLOCKED

| # | Milestone | Status | Completion criteria (quality gate) |
|---|---|---|---|
| 0 | Feasibility & architecture | DONE | Architecture approved by owner (2026-11-26) |
| 1 | Foundation | DONE | git + GitHub remote, uv env, schema + Detector interface, tests/ruff/mypy pass, docs skeleton |
| 2 | Synthetic dataset engine | DONE (v1 frozen) | ≥15 template families, ≥8 doc types, validator 0 errors, family-level splits, leakage check passes, stats report |
| 2b | OOD test set | DONE (frozen: 201 notes, 2,638 gold spans, `data/manifests/ood_v1.json`; gold reviewed by Claude under the docs/OOD.md protocol, owner checked a random 20 notes, agreement 77.7%; spent at Milestone 8) | 150–300 LLM-written notes, every annotation manually verified |
| 3 | Baselines + span evaluator | DONE | Regex + Presidio implement `Detector`; evaluator matches hand-computed cases; seqeval cross-check |
| 4 | Transformer training | DONE | 3 candidates × 3 seeds on dev; checkpoint reload reproduces dev score; experiments logged |
| 5 | Qwen LLM baseline | DONE | Prompt + schema documented; parse/hallucination failures counted; same docs and evaluator |
| 6 | Error analysis → hybrid | DONE | Error taxonomy on dev; each fusion rule justified by a dev finding; ablations |
| 7 | Redaction engine | DONE | Mask / label / surrogate modes; non-PII text preserved byte-for-byte (property tests) |
| 8 | Frozen final test evaluation | DONE (E-012, commit `284dc24`) | One-shot run, test hash logged, bootstrap CIs, all systems same data; pre-registered test-OOD gold sensitivity analysis (docs/EVALUATION.md) |
| 9 | ONNX optimisation | DONE | Size / latency p50,p95 / memory / F1 delta measured; browser feasibility measured |
| 10 | Web application | DONE | FastAPI + React features working; API tests; no input logging |
| 11 | Deployment | DONE (static Space + model repo; owner's real-browser run done 2026-12-09, launch plan 2.2; every deploy checked with `web/scripts/space_check.mjs`) | Live HF Space verified; model on HF Hub; health check; disclaimer |
| 12 | Portfolio completion | DONE (README, docs/REPORT.md, docs/PORTFOLIO.md, screenshots) | README, report, screenshots, resume bullets, interview prep — every number traceable to a results file |

## Milestone 1 tasks

- [x] Install toolchain (Git, uv, Node LTS, GitHub CLI)
- [x] `git init`, noreply commit identity
- [x] `pyproject.toml`, uv environment, dev tooling (pytest, ruff, mypy)
- [x] `Span` / `Document` / `EntityType` contracts with validation
- [x] `Detector` base class
- [x] JSONL I/O, config loader, logging, seeding
- [x] Tests
- [x] Docs skeleton + CLAUDE.md
- [x] Independent review (0 critical, 7 important, 8 minor; all important + minor fixed except Document hashability — not needed)
- [x] First commit
- [x] GitHub remote + push (github.com/abdu11ah11-code/privymedAI)

## Milestone 2 tasks

- [x] 2.1 Entity value generators (`EntityFactory`) + annotation guide
- [x] 2.2 Template engine: offsets recorded at build time, per-note cast consistency, choice/optional syntax, per-document seeds
- [x] 2.3 24 template families across 9 document types + template lint tests
- [x] 2.4 Hard cases + length/balance fixes
  - Added: narrative paragraphs, same-patient bundles, contact-heavy families, CSV adjacency,
    2 entity-free families, ambiguous names (~5%/name part), shared doctor/patient surnames (8%),
    offset-safe noise on an independent RNG (every noisy doc has an exact clean twin).
  - Measured (3,000 docs, 30% bundles): mean 80 words (was 48), CNIC/EMAIL/ADDRESS 3.6/3.9/4.0%
    (was 2.5/2.9/3.2%), entity-free 5.1%.
  - Open: length still below the 150–400 token target in words; measure real subword token
    counts in M4 and set bundle ratio/size as a 2.5 config parameter.
- [x] 2.5 Family-level splits + hashed manifests (`privymed-generate`, `verify_manifest`, clean-tree guard)
  - Prototype (200 docs, split_seed 7): valid assignment on attempt 4; test-ID families =
    appt_booking, dis_letter, lab_table, rx_label, protocol_note; all 9 types in every split.
  - v1 (4000/600/1000) will be generated and its manifest committed **after** 2.6 validation passes.
- [x] 2.6 Validator + statistics report + near-duplicate / leakage checks (`privymed-validate`)
  - Full-size trial build: 0 errors. Validator exposed HOSPITAL memorisation (93.7% of test
    strings seen in train) → per-split hospital cores + narrative pools → 0.6%. Entity-free share
    equalised via `entity_free_ratio` (was 3.8/13.2/14.6%, now 6.7/4.7/5.8%).
  - Documented limitations: per-type mix differs across splits (family composition; dev has ~200
    IDs); 17–26% of eval PATIENT/STAFF whole strings and **71–80% of their tokens** also occur in
    train (finite name pools; see ADR-007).
- [x] Independent review: 0 critical, 5 important, 8 minor — all addressed (ADR-007), with
  regression tests in `tests/test_review_m2.py` (incl. the reviewer's simulated family leak).
- [x] Freeze v1 from a clean tree (commit `03e0263`) → validate (0 errors, 0 warnings) → manifest + report committed

## Milestone 3 tasks

- [x] 3.1 Span evaluator: strict / boundary / partial / overlap, leak rate, bootstrap CIs; seqeval cross-check (docs/EVALUATION.md)
- [x] 3.2 Regex baseline — dev strict F1 0.980, leak 2.30% (E-001; tuned 3 iterations on dev)
- [x] 3.3 Presidio baseline — dev strict F1 0.731, overlap 0.903, leak 13.48% (E-002)
- [x] 3.4 `privymed-eval` runner: manifest check, test-split guard, dev-only sweeps, latency
- [x] Independent review: 1 critical (test-template cues leaked into rules), 5 important, minors — all fixed; E-001/E-002 re-run from clean commit `a5c620b`

## Milestone 4 tasks

- [x] 4.1 CUDA environment: torch 2.11.0+cu128, RTX 4050 verified (bf16 capable)
- [x] 4.2 Subword statistics (train/dev): mean ~175 tokens/doc; windows 512/64; tokenizer offset audit
- [x] 4.3 Span <-> subword alignment (label-all-subwords) with real-tokenizer round-trip tests
- [x] 4.4 Training pipeline (bf16, fp32 master weights, dev span-F1 selection, run records) and windowed inference
- [x] 4.5 Grid 3 models x 3 seeds -> RoBERTa primary (dev strict F1 0.9852 +/- 0.0036, `roberta_s7`), DeBERTa pre-registered accuracy variant (0.9931 +/- 0.0069, `deberta_s42`); configs/selected_models.yaml
- [x] Independent review: 0 critical, 3 important (RoBERTa merged-prefix labels, bf16 order dependence, epoch-cap / over-fitting claim), 9 minor - all fixed; RoBERTa retrained, all 9 checkpoints re-scored with fp32 inference

## Milestone 5 tasks

- [x] 5.1 Ollama 0.40.18 + qwen3.5:4b (Q4_K_M, digest d8b0f5e9760c), 100% GPU
- [x] 5.2 Prompt from the annotation guide, JSON-schema output, 3 deterministic train-only examples
- [x] 5.3 String-to-offset mapping with parse-failure / hallucination / invalid-type accounting
- [x] 5.4 LLMDetector + dev evaluation (E-006): prompt v2 official — strict F1 0.959, leak 2.49% (comparable to regex), 0 parse failures, 18/6,550 hallucinated
- [x] Independent review: 0 critical, 4 important (unsupported leak claim, prompt missing guide rules, near-duplicate few-shot examples, unscripted figures), 7 minor - all addressed; prompt v2 re-run

## Milestone 6 tasks

- [x] 6.1 Saved per-run predictions (git-ignored); LLM predictions rebuilt from raw outputs
- [x] 6.2 `privymed-errors`: error taxonomy, breakdowns, complementarity (dev)
- [x] 6.3 Evidence: RoBERTa misses nothing on dev; 129/146 false positives = "Reply Y"; oracle gain from regex ≤ 6 spans
- [x] 6.4 Hybrid (rules A/B/C) with ablations: dev strict F1 0.994, 8 leaked chars (RoBERTa 0.984, 13)
- [x] Independent review: 0 critical, 3 important (rule B could shrink/shift spans, string flags parsed as true, reports did not identify the weights), minors (split-off initials dropped by rule A, unscripted rule-A-v1 figure) - all fixed; E-007 re-run from clean commit `b8d2c9d`

## Milestone 7 tasks

- [x] 7.1 Engine: mask / label (plain, indexed) / surrogate; overlap merging; replacement offset records; count-only summaries
- [x] 7.2 Surrogates: per-document consistency, format-preserving numbers, date shifting, label fallback, per-document avoid list, unguessable default seed
- [x] 7.3 Property tests (`hypothesis`): text outside spans byte-for-byte in every mode; `privymed-redact` CLI; dev gold check (E-008: 0 contract failures, 0 residual values or words)
- [x] Independent review: 3 critical (leak through merged/over-extended spans, CLI CRLF translation, cp1252 stdin), 4 important (enumerable seed, reused place words, undocumented avoid exception, date overflow), 10 minor - all fixed with regression tests (`280ac65`)

## Milestone 9 tasks

- [x] 9.1 `WindowedTokenClassifier`: one tokenise/window/decode path for PyTorch and ONNX Runtime (dev predictions byte-identical after the refactor)
- [x] 9.2 `privymed-onnx-export`: fp32 export (opset 17) + dynamic int8 quantisation, logit parity on dev; `OnnxDetector` (`--system onnx`)
- [x] 9.3 Benchmark (E-009): size, p50/p95 latency (5 shuffled rounds, 2/4 threads), peak memory per process, dev F1/leak deltas and span agreement - fp32 exact and ~1.3x faster without PyTorch, int8 ~2.1x faster but 18 vs 13 leaked characters
- [x] 9.4 Browser feasibility: onnxruntime-web WASM under Node, int8 p50 0.47 s/doc on 1 thread, 125 MB
- [x] Independent review: 1 critical (int8 batch-dependent), 7 important (truncations reported as misses, two unsupported claims, PyTorch still imported via transformers, dirty check missed scripts/, slept-run throughput, over-precise ratios), 11 minor - all fixed; every E-009 number re-measured from clean commit `7e568f0`

## Milestone 10 tasks

- [x] 10.1 FastAPI backend (`privymed-serve`): health, systems, examples, redact; hybrid on an ONNX fp32 backbone (E-010: 600/600 dev documents identical to the PyTorch hybrid); one shared model session
- [x] 10.2 React + TypeScript UI (Vite): examples, system / mode controls, detected and redacted views, legend, copy; code-point -> UTF-16 offsets (vitest)
- [x] 10.3 Privacy: exception firewall middleware, streaming body limit, no text in logs / errors / access log, bounded concurrency, security headers on every response; API tests incl. a real-uvicorn log-capture test (mutation-checked)
- [x] Independent review: 1 critical (exception tracebacks with request text reached uvicorn's log), 4 important (chunked body bypassed the size limit, unbounded CPU, a validation test that could not fail, "best dev result" wording), 10 minor - all fixed (`8dca46d`)
