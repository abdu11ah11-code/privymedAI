# CLAUDE.md — PrivyMed project instructions

PrivyMed is a research prototype for de-identifying **synthetic** clinical-style text. It compares regex rules, Microsoft Presidio, a fine-tuned transformer, a local Qwen LLM and a hybrid system on a shared benchmark. The owner is building it as a portfolio project and must be able to explain every decision — explain concepts, don't just emit code.

## Non-negotiable rules

1. **Never invent results.** No metric, timing, size or dataset statistic appears in docs unless produced by a committed script; label anything else NOT MEASURED / NOT IMPLEMENTED / NOT VERIFIED.
2. **Synthetic data only.** Never add real patient data or real people's PII.
3. **The test sets are frozen.** Tune thresholds, prompts, fusion rules and checkpoints on `dev` only. Test is run once, at Milestone 8, by the final-evaluation script, after `verify_manifest()` passes. Regex/Presidio rules and LLM prompts come from `docs/ANNOTATION_GUIDE.md` + train/dev observations only; never inspect test-ID outputs while developing them. **Every rule cue lives in `detectors/cues.py` and must occur in train/dev text (`tests/test_cues.py`)** — the generator's author also writes the rules, so test-template wording leaks in otherwise (it did: M3 review). Prompts and few-shot examples for the LLM must likewise be drawn from train/dev only. Test-ID is an *in-format* benchmark (ADR-003); unseen formats are tested on test-OOD.
4. **Never log raw document text or span surface strings** at INFO or above; log ids, counts, offsets.
5. **No compliance claims** (HIPAA, GDPR, clinical certification).
6. Never commit secrets, generated datasets, or model weights (see `.gitignore`).

## Binding plan: plans/LAUNCH_PLAN.md

All work follows `plans/LAUNCH_PLAN.md`. Read it at session start.

- **Phase order and gates.** Only tasks in the current phase; a later phase starts only after the owner marks its gate passed. Out-of-phase requests: name the phase and ask the owner.
- **Test sets are spent.** Milestone 8 (E-012) has run; never run test-ID or test-OOD again. Any change to detectors, rules, prompts or checkpoints is a new versioned release, developed and evaluated on dev only. An accuracy claim for a new release needs a new evaluation set (task 3.8).
- **No features outside the plan.** New ideas go to `plans/IDEAS.md`, not into code.
- **OWNER tasks** are the owner's: prepare material when asked, never mark them done.
- **Claims.** Never claim compliance, certification, anonymisation or perfect accuracy ("HIPAA compliant", "GDPR compliant", "anonymised data", "certified", "100% accurate") in code, docs, UI or the website. Disclaimers that deny these claims stay ("not a certified de-identification tool", "no compliance claim", "de-identification is not anonymisation"). Allowed positive wording is listed in the plan's rule 5.
- **Each task:** tests pass, docs updated, show the diff, wait for approval, then commit and tick the box in the plan in the same commit.

## Architecture invariants

- Character-offset `Span`s (`src/privymed/schema.py`) are the single source of truth for gold and predictions. BIO tags are derived only for transformer training.
- Every detection system subclasses `privymed.detectors.base.Detector` and implements `_detect(text) -> list[Span]`.
- Gold `Document`s: spans in bounds, non-overlapping, no leading/trailing whitespace or zero-width chars.
- Offsets are Python `str` indices (Unicode code points) into the **original** text — never into a normalised copy. The frontend converts to UTF-16.
- Compare spans with `span.key` (start, end, label) or `span.range`, **never `==`** (equality includes score/source).
- Modify documents with `Document.with_spans(...)`, never `model_copy(update=...)` / `model_construct` (they skip validation).
- `Detector.detect` stamps `source = Detector.name`; every concrete detector must define `name`.
- Generation code must not depend on `set` iteration order (PYTHONHASHSEED can't be fixed at runtime); iterate sorted lists. Seed Faker explicitly.
- `write_documents` is atomic and rejects duplicate `doc_id`s.
- Data splits are by **template family**, not by random document, to prevent leakage.

## Environment (Windows 11, PowerShell 5.1)

- Python 3.12 managed by **uv**. Run everything via `uv run ...`.
- GPU: RTX 4050 Laptop, 6 GB VRAM. Keep training configs within that budget (fp16, base-size models).
- In a fresh shell, refresh PATH if tools aren't found:
  `$env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')`

- Commit messages: write them to a file and use `git commit -F <file>`. PowerShell 5.1 mangles
  double quotes inside native-command arguments (an inline here-string with `"` fails).

## Verification before every commit

```powershell
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
```

## Workflow per milestone

PLAN → IMPLEMENT (small steps) → TEST → REVIEW (separate reviewer agent) → DOCUMENT (update `docs/PROJECT_STATUS.md`, `docs/ROADMAP.md`, `CHANGELOG.md`, `docs/EXPERIMENTS.md` when relevant) → COMMIT → PUSH to `origin main`.

## Layout

- `src/privymed/` — package (schema, io, config, detectors/, later: data_generation/, evaluation/, training/, hybrid/, redaction/, api/)
- `configs/` — YAML configs
- `tests/` — pytest
- `docs/` — architecture, roadmap, experiments, status
- `data/`, `models/`, `reports/` — generated artifacts (mostly git-ignored)

---

<!-- Appended 2026-11-29 from https://raw.githubusercontent.com/forrestchang/andrej-karpathy-skills/main/CLAUDE.md (verbatim). The project rules above take precedence where they are more specific. -->

# CLAUDE.md

Behavioral guidelines to reduce common LLM coding mistakes. Merge with project-specific instructions as needed.

**Tradeoff:** These guidelines bias toward caution over speed. For trivial tasks, use judgment.

## 1. Think Before Coding

**Don't assume. Don't hide confusion. Surface tradeoffs.**

Before implementing:
- State your assumptions explicitly. If uncertain, ask.
- If multiple interpretations exist, present them - don't pick silently.
- If a simpler approach exists, say so. Push back when warranted.
- If something is unclear, stop. Name what's confusing. Ask.

## 2. Simplicity First

**Minimum code that solves the problem. Nothing speculative.**

- No features beyond what was asked.
- No abstractions for single-use code.
- No "flexibility" or "configurability" that wasn't requested.
- No error handling for impossible scenarios.
- If you write 200 lines and it could be 50, rewrite it.

Ask yourself: "Would a senior engineer say this is overcomplicated?" If yes, simplify.

## 3. Surgical Changes

**Touch only what you must. Clean up only your own mess.**

When editing existing code:
- Don't "improve" adjacent code, comments, or formatting.
- Don't refactor things that aren't broken.
- Match existing style, even if you'd do it differently.
- If you notice unrelated dead code, mention it - don't delete it.

When your changes create orphans:
- Remove imports/variables/functions that YOUR changes made unused.
- Don't remove pre-existing dead code unless asked.

The test: Every changed line should trace directly to the user's request.

## 4. Goal-Driven Execution

**Define success criteria. Loop until verified.**

Transform tasks into verifiable goals:
- "Add validation" → "Write tests for invalid inputs, then make them pass"
- "Fix the bug" → "Write a test that reproduces it, then make it pass"
- "Refactor X" → "Ensure tests pass before and after"

For multi-step tasks, state a brief plan:
```
1. [Step] → verify: [check]
2. [Step] → verify: [check]
3. [Step] → verify: [check]
```

Strong success criteria let you loop independently. Weak criteria ("make it work") require constant clarification.

---

**These guidelines are working if:** fewer unnecessary changes in diffs, fewer rewrites due to overcomplication, and clarifying questions come before implementation rather than after mistakes.
