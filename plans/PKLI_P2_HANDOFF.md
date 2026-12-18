# PKLI upgrade P2 (more categories): handoff

Worktree `C:\PrivMed AI\.worktrees\p2`, branch `pkli-p2-categories` from `main` at `96fadd5`. Pushed after each step (owner said yes, 2026-12-17); not merged. Rules: `CLAUDE.md`; launch plan section "PKLI upgrade", item P2.

## Steps

1. **Taxonomy draft** `docs/CATEGORIES_V2.md`: 9 v1 types unchanged plus AGE, GOV_ID, FINANCIAL, VEHICLE, WEB, DEVICE_ID, LOCATION, OCCUPATION (off), EMPLOYER (off); no HEALTH_ID (stays ID); v2-to-v1 mapping; open questions for PKLI. DRAFT until PKLI sends its list. Owner decisions 2026-12-17: AGE, OCCUPATION, EMPLOYER off by default (visible); new type GROUP (religion, sect, caste/biradari, ethnicity) on. 19 types.
2. **Done.** Schema (`EntityType` + `V1_TYPES`, `OFF_BY_DEFAULT`, `report_types`): new types appended so v1 label ids (19) and model v1.2 are unchanged. Metrics and validation tables keep the v1 shape and add v2 types only when present. Generator split shares use the types the families produce (v1 data reproduces exactly). LLM system pinned to v1 types. Policy default = all types except AGE/OCCUPATION/EMPLOYER. Web: `ENTITY_ORDER`, colours, docs table (+ note that the current model detects only the first nine). Do not run `npm run build` in this worktree: `web/dist` is a junction to the main checkout's build.
3. **Done.** Generator v2 (`entities_v2.py`, `families_v2.py`: 16 families in 4 document types; v2 annotates ages and lone cities; v1 families keep their v1 split; v1 data byte-identical, tested). Data v2 (`configs/data_v2.yaml`, git-ignored `data/synthetic/v2/`): train 6000 docs / 71966 spans, dev 900 / 11404, held-out eval-v2 (`test_id.jsonl`) 1500 / 19836. **eval-v2 is frozen** by `data/manifests/v2.json` (commit of this step), before any v2 model or rule: do not open `test_id.jsonl` or print anything from it while developing; it is run once at the end of P3 (pre-registered in `docs/MODEL_BAKEOFF.md`). Validation: 0 errors; 2 warnings (AGE strings in dev/eval also occur in train: expected for small numbers). Not done: Urdu-script and Roman-Urdu name variants (left for launch plan 4.5). The web catalog (`web/src/static/catalog.json`) must be rebuilt in the main checkout at merge time (`privymed-catalog build`): in this worktree the junction-linked v1 data resolves outside `data/` and is sealed.
4. **Done.** `regex_v2` detector (v1 regex and hybrid unchanged), v2 cues tested against v2 train/dev; dev strict F1 0.893 (E-016, `reports/eval/v2/regex_v2_v2_dev.json`).
5. **Done.** `models/roberta_v2_s7` (not in git), best dev strict F1 0.9314 at epoch 2, 556 s, 3.7 GiB (`reports/train/roberta_v2_s7.json`); per type in E-017 (`reports/eval/v2/transformer_v2_dev_roberta_v2_s7.json`). Model and rules are complementary: next is the v2 hybrid (model + `regex_v2`), which needs a v2 path in `hybrid/fusion.py` (it uses the v1 `RegexDetector`).

P3 draft: `docs/MODEL_BAKEOFF.md` (candidates from the model cards, protocol, pre-registration to be frozen before eval-v2).

Then P3 (model bake-off), dev v2 only; eval-v2 run once at the end, pre-registered.

## P3 (model bake-off)

1. **Hybrid v2 done** (`b1c1adf`): `HybridDetector(v2=True)` / `--param v2=1`; dev strict F1 0.965, 298 chars missed (E-018).
2. **DeBERTa-v3 on v2 trained** (`configs/train/deberta_v2.yaml`, `models/deberta_v2_s42`, `reports/train/deberta_v2_s42.json`): best dev strict F1 0.9551 at epoch 3 (model alone), 2,222 s, 5.38 GiB. Hybrid v2 with DeBERTa on dev: strict F1 0.972, leak 0.19% (report in `reports/eval/v2/`, not yet written up as E-019).
3. **Running when the session paused (2026-12-17 ~15:00):** one background shell chain trains `configs/train/openmed_small_v2.yaml` then `configs/train/mmbert_v2.yaml` (logs in the session scratchpad; results land in `reports/train/` and `models/`). Check `reports/train/openmed_small_v2_s42.json` and `mmbert_v2_s42.json`; if missing, rerun `uv run --no-sync privymed-train --config <file>` on mains power.
4. **Next:** score each new checkpoint on v2 dev alone and with `--param v2=1`; write E-019..E-021; Privacy Filter zero-shot helper (weights downloaded; `pipeline("token-classification", model="openai/privacy-filter")`, map its 8 categories to ours, judge by missed characters only); GLiNER not started; OpenMed Large and full Privacy Filter fine-tuning estimated not to fit 6 GB (NOT MEASURED); speed with `scripts/benchmark_scale.py`; then the pre-registration commit in `docs/MODEL_BAKEOFF.md` and the single eval-v2 run. Do not pick the winner: the owner decides.

## Model v2.0 (owner decision 2026-12-18)

- OpenMed PII Small hybrid is model v2.0 (`docs/MODEL_CHOICE.md`), release 1.3.0, server default "hybrid"; v1.2 kept as "hybrid_v1"; the in-browser demo stays on v1.2.
- Rule H (GROUP split, E-021), ONNX export (E-022: fp32 identical on dev, int8 not shippable).
- Independent review (2026-12-18): 5 medium, 4 low, all addressed: rule G now needs 80% cover and never demotes a redacted type to an off-by-default one; legacy 9-type policies also redact the default-on v2 types under v2.0; "hybrid" falls back to "hybrid_v1" when the v2.0 model is missing; text fixes (Account, docs page, bake-off doc); benchmark model_version; training head guard. Note: the v2 cue test skips when `data/synthetic/v2` is not generated (as the v1 cue test does), so run `privymed-generate --config configs/data_v2.yaml` before changing `cues.py`.
- Done 2026-12-18: dev re-check after rule G (E-023: 439 chars missed, F1 0.974); `fetch_model.py` + Dockerfile fetch and SHA-verify v2.0 too (optional, offline-capable). Open: publishing the v2.0 export (owner's decision; Apache-2.0 NOTICE must travel with it); merge into main (owner).
