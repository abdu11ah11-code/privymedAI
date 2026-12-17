# PKLI upgrade P2 (more categories): handoff

Worktree `C:\PrivMed AI\.worktrees\p2`, branch `pkli-p2-categories` from `main` at `96fadd5`. Not pushed (the owner has approved pushes only for earlier branches); not merged. Rules: `CLAUDE.md`; launch plan section "PKLI upgrade", item P2.

## Steps

1. **Taxonomy draft** `docs/CATEGORIES_V2.md`: 9 v1 types unchanged plus AGE, GOV_ID, FINANCIAL, VEHICLE, WEB, DEVICE_ID, LOCATION, OCCUPATION (off), EMPLOYER (off); no HEALTH_ID (stays ID); v2-to-v1 mapping; open questions for PKLI. DRAFT until PKLI sends its list.
2. Schema, evaluator, redaction labels, API/web type lists, institute policy. Not started.
3. Generator v2 and a new held-out eval-v2 set frozen with a manifest before any v2 model is trained. Not started.
4. Rules for structured new types (cues from train/dev only). Not started.
5. RoBERTa baseline on v2 (GPU, mains power), dev results. Not started.

Then P3 (model bake-off), dev v2 only; eval-v2 run once at the end, pre-registered.
