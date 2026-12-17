# PKLI upgrade P2 (more categories): handoff

Worktree `C:\PrivMed AI\.worktrees\p2`, branch `pkli-p2-categories` from `main` at `96fadd5`. Pushed after each step (owner said yes, 2026-12-17); not merged. Rules: `CLAUDE.md`; launch plan section "PKLI upgrade", item P2.

## Steps

1. **Taxonomy draft** `docs/CATEGORIES_V2.md`: 9 v1 types unchanged plus AGE, GOV_ID, FINANCIAL, VEHICLE, WEB, DEVICE_ID, LOCATION, OCCUPATION (off), EMPLOYER (off); no HEALTH_ID (stays ID); v2-to-v1 mapping; open questions for PKLI. DRAFT until PKLI sends its list. Owner decisions 2026-12-17: AGE, OCCUPATION, EMPLOYER off by default (visible); new type GROUP (religion, sect, caste/biradari, ethnicity) on. 19 types.
2. **Done.** Schema (`EntityType` + `V1_TYPES`, `OFF_BY_DEFAULT`, `report_types`): new types appended so v1 label ids (19) and model v1.2 are unchanged. Metrics and validation tables keep the v1 shape and add v2 types only when present. Generator split shares use the types the families produce (v1 data reproduces exactly). LLM system pinned to v1 types. Policy default = all types except AGE/OCCUPATION/EMPLOYER. Web: `ENTITY_ORDER`, colours, docs table (+ note that the current model detects only the first nine). Do not run `npm run build` in this worktree: `web/dist` is a junction to the main checkout's build.
3. **Done.** Generator v2 (`entities_v2.py`, `families_v2.py`: 16 families in 4 document types; v2 annotates ages and lone cities; v1 families keep their v1 split; v1 data byte-identical, tested). Data v2 (`configs/data_v2.yaml`, git-ignored `data/synthetic/v2/`): train 6000 docs / 71966 spans, dev 900 / 11404, held-out eval-v2 (`test_id.jsonl`) 1500 / 19836. **eval-v2 is frozen** by `data/manifests/v2.json` (commit of this step), before any v2 model or rule: do not open `test_id.jsonl` or print anything from it while developing; it is run once at the end of P3 (pre-registered in `docs/MODEL_BAKEOFF.md`). Validation: 0 errors; 2 warnings (AGE strings in dev/eval also occur in train: expected for small numbers). Not done: Urdu-script and Roman-Urdu name variants (left for launch plan 4.5). The web catalog (`web/src/static/catalog.json`) must be rebuilt in the main checkout at merge time (`privymed-catalog build`): in this worktree the junction-linked v1 data resolves outside `data/` and is sealed.
4. Rules for structured new types (cues from train/dev only). Not started.
5. RoBERTa baseline on v2 (GPU, mains power), dev results. Not started.

Then P3 (model bake-off), dev v2 only; eval-v2 run once at the end, pre-registered.
