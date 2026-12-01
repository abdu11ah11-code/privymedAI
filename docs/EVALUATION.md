# Evaluation protocol

All systems (regex, Presidio, transformer, LLM, hybrid) are scored by one evaluator, `privymed.evaluation`, on character-offset spans (ADR-001). This document defines exactly what the numbers mean.

## Matching modes

| Mode | A prediction is a true positive when it… | Question answered |
|---|---|---|
| `strict` | has exactly the gold boundaries **and** label | Is it exactly right? (headline metric) |
| `boundary` | has exactly the gold boundaries (any label) | Did it find the right text? |
| `partial` | overlaps the gold span and has its label | Is it roughly right? |
| `overlap` | overlaps the gold span (any label) | Would redaction have hidden it? (privacy view) |

## Rules common to all modes

- **One-to-one matching, maximum cardinality.** A prediction matches at most one gold span and vice versa. The matching maximises the number of matched pairs, then total character overlap (Hungarian algorithm via `scipy.optimize.linear_sum_assignment`; deterministic). An earlier greedy largest-overlap-first rule was not optimal when predictions overlap several gold spans (review M3-4: gold `[0,10)` `[10,20)`, predictions `[2,18)` `[0,3)` → greedy 1 TP, optimal 2 TP). It produced identical counts for the regex and Presidio baselines, whose outputs never overlap.
- **Duplicates.** Predictions with the same `(start, end, label)` are collapsed before matching.
- **Attribution.** True positives and false negatives are counted under the gold label; false positives under the predicted label. (So in `boundary` mode a wrong-label prediction is credited to the gold type.)
- **Missing documents** count as "no predictions". Predictions for unknown `doc_id`s are an error.
- **Micro** scores pool counts over all labels. **Macro** F1 averages per-label F1 over labels present in gold. Consequence: false positives of a label that never occurs in gold lower micro precision but not macro F1.
- **Same range, two labels.** Deduplication is by `(start, end, label)`, so a system that emits PATIENT and STAFF on the same range gets at most one TP and at least one FP, even in label-agnostic modes. Systems should emit one label per range.

## Leak rate

The share of gold PII **characters** not covered by any prediction, ignoring labels and boundaries. This is the most direct privacy metric: 0% means every character of every gold entity would have been redacted.

## Confidence intervals

95% percentile bootstrap over **documents** (1,000 resamples, fixed seed). Resampling documents rather than spans respects the fact that spans within one document are correlated.

## Latency

Per-document wall-clock time of `Detector.detect`, single process, after a warm-up on the first five documents; model loading is reported separately as `first_call_ms`. Each report is a **single run**: repeated runs varied by up to ~35% (review M3-7: Presidio p50 20.9 vs 28.0 ms), so latency is reported as an order of magnitude until Milestone 8, which will use repeated runs, a fixed thread count, batched inference for batch-capable systems, and record the device.

## Verification of the evaluator itself

- Hand-computed counts for one document exercising every mode (`tests/test_metrics.py`).
- Maximum-cardinality matching checked against a brute-force optimum on 1,200 random cases with overlapping predictions, plus the review counterexample.
- Edge cases: one prediction covering two gold spans, two predictions on one gold span, entity-free documents, missing documents, macro with absent labels.
- **Cross-check:** strict micro precision/recall/F1 equal `seqeval` (IOB2, strict mode) on 435 generated documents with realistic perturbations (misses, relabels, shrunk spans, spurious predictions).

## Error taxonomy (`privymed-errors`, dev only)

Each **gold span** gets one category per system, from the predictions that overlap it, taking the best available in this order:

1. **correct** — some overlapping prediction has the same `(start, end, label)`;
2. **type** — some overlapping prediction has the same offsets but another label;
3. **boundary** — some overlapping prediction has the same label but other offsets;
4. **boundary+type** — overlapping predictions exist, none with the right offsets or label;
5. **missed** — no prediction overlaps it (its characters leak).

A prediction that overlaps no gold span is **spurious** (over-redaction). Unlike the metrics, this is not a one-to-one matching: one long prediction covering two gold spans counts as "boundary" for both. The five gold categories therefore add up to the gold count, but predictions are not partitioned.

*Complementarity* compares systems per gold span. `oracle_union_found` is the number of gold spans that at least one system in a set overlaps (a bound on leak for any union of those systems); `oracle_union_correct` is the number at least one gets exactly right (a bound on strict TP for any fusion that picks among their spans).

## Data usage

- Development and tuning: `train` and `dev` only.
- `test_id` and `test_ood`: evaluated once at Milestone 8 by the final-evaluation script, after `verify_manifest()` passes (CLAUDE.md rule 3).

## Milestone 8: test-OOD gold sensitivity analysis (pre-registered 2026-12-02)

Fixed before the test-OOD review started. Its purpose is to show how much the human review changes the results, and so how much the review's own choices matter.

- **Three golds over the same notes,** written by `privymed-review freeze` and guarded like the test set:
  1. `test_ood_planted`: the planted values only;
  2. `test_ood_planted_adds`: the planted values plus the review-added spans that overlap no planted span;
  3. `test_ood`: the final reviewed gold.
- **Systems:** the six pre-registered configurations, unchanged since the review started: regex, Presidio, RoBERTa (`roberta_s7`), DeBERTa (`deberta_s42`), the Qwen LLM with prompt v2, and the hybrid. The run refuses if the systems fingerprint differs from the one in `data/manifests/ood_v1.json`.
- **Metrics on each gold:**
  - strict micro F1 (primary), with the 95% document bootstrap (1,000 resamples, fixed seed);
  - PII characters missed (secondary).
- **Reported for each gold:**
  - the full table;
  - the system ranking by strict F1 and by characters missed (equal values share a rank);
  - Kendall's tau between each ranking and the final-gold ranking;
  - **every pair of systems whose order differs from the final gold,** with a paired bootstrap 95% CI of their strict-F1 difference on that gold (both systems scored on the same document resamples).
- **Also reported, descriptively:** for each system, how many review-added spans in the final gold it had proposed as a flag (from the saved `flag_sources`). Credit that came through a system's own proposals is visible this way.
- **How the results are read:**
  - Headline results use the final gold.
  - The sensitivity analysis is descriptive.
  - A rank change whose paired CI includes 0 is called "not distinguishable". A rank change whose CI excludes 0 is stated next to the headline results as a caveat.
  - Nothing in this analysis feeds back into any system.
