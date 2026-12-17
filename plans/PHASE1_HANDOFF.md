# PKLI plan, Phase 1: handoff (for Claude Code in VS Code)

Plan approved by the owner: https://claude.ai/artifact/YZeKVCjEQzejSwSm6PmPXR. Rules: `CLAUDE.md` (never invent numbers, synthetic data only, never run test-ID or test-OOD, no document text in logs, no compliance claims).

**Place in the launch plan:** the owner chose (2026-12-16) to add the PKLI upgrade as its own phase in `plans/LAUNCH_PLAN.md` (section "PKLI upgrade", unlocked 2026-12-16). This work is its item P1; the overlapping parts of Phase 3 tasks 3.2, 3.4 and 3.5 are marked "covered by PKLI P1" there, not ticked. Tick P1 only when its open items are done and the owner approves.

## Where

- Worktree: `C:\PrivMed AI\.worktrees\phase1`, branch `phase1-scale`, created from `phase0-demo-reliability` (pushed). `main` is untouched.
- Junction links into the main checkout (git-ignored, no weights copied): `models\onnx`, `models\roberta_s7`, `data\synthetic\v1`, `data\synthetic\ood_v1`, `data\synthetic\proto`, `web\dist`. `data\scale\notes_*.jsonl` and `wide_100k.csv` are hard links to the Phase 0 worktree's files; `data\scale\wide_1000000.csv` (1 GB) was generated here.
- Its own `.venv` (`uv sync --offline --frozen`). Always run with `uv run --no-sync ...` (a plain `uv run` contacts github.com).
- GPU environment used so far: `C:\Users\abdullah\AppData\Local\Temp\claude\s\460330613233\scratchpad\gpuvenv` (temporary; may be cleared). Make a lasting one with `scripts\setup_gpu_env.ps1` (creates `.venv-gpu`; onnxruntime-gpu 1.32.0 + CUDA 13 / cuDNN 9 wheels).

## Done

| Step | Commit | What |
|---|---|---|
| 1 | `9e6682e` | Length-bucketed batching in `WindowedTokenClassifier.predict`. Parity on all 600 dev notes (`scripts/parity_dev.py`): 0 differ on CPU and on CUDA, 6,853 spans (`reports/eval/scale/parity_dev_{cpu,cuda}.json`). |
| 2-5 | `2b900f2` | `privymed-batch` (`src/privymed/batch.py`): JSONL/CSV streaming, chunks, workers, checkpoint + `--resume`, counts-only report. `--device cuda` in `OnnxDetector` with CPU fallback. CSV column policy (`src/privymed/batch_columns.py`). `--mode pseudonym` (`src/privymed/redaction/pseudonym.py`). |

Findings behind step 1 (scratch measurements, not committed scripts, so not in docs as results): one ONNX call costs about the same per window at batch 1 to 32 on this CPU; the Phase 0 slowdown came from padding 32 notes of different length to the longest. With bucketing, a 512-note call ran at about the one-per-call rate on CPU. **Batching does not make the CPU faster; worker processes might** (not yet measured).

Later commits: `1b4ab09` (long cells are text whatever the header; this handoff), `7516b87` (LAUNCH_PLAN PKLI phase), `e4920b6` (1M run), `56b5886` (re-benchmark), then the finishing commit (token cap, Excel, workers, BATCH.md, review fixes).

## Finished on 2026-12-17

1. **1M-row proof run:** 1,000,000 rows in 3 h 03 min on CUDA, 328,000 rows/hour (`reports/eval/scale/phase1_1m_run.json`).
2. **Re-benchmark** (`phase1_benchmark.json`): CPU batched = one per call; GPU batched fastest for short notes and CSV rows.
3. **Long notes on GPU:** `--max-batch-tokens` (token cap per call). Cap 1024 was the fastest setting in `phase1_gpu_long_tuning.json` and matched one-per-call for long notes; that run was noisy (checks ran during it). Parity with the cap: 0 of 600 dev notes differ on CUDA and CPU.
4. **Excel** in and out (`openpyxl`, group `excel`, in the default groups; part file + finish step so resume works).
5. **CPU workers** (`scripts/benchmark_workers.py`, `phase1_workers.json`): 1 / 2 / 4 / 8 workers gave 19,300 / 20,900 / 19,100 / 17,300 CSV rows per hour. No real gain on this 8-core laptop.
6. **`docs/BATCH.md`** user guide.
7. **Independent review** (code-reviewer agent) of the branch: 2 HIGH, 6 MEDIUM, 2 LOW findings, all fixed with tests: fail-safe auto column policy; empty chunk with workers; resume checks settings and key (keyed hash, key never stored); 64-bit pseudonym codes and env key stripped; ragged CSV cells checked; JSONL non-text fields and non-objects refused; XLSX part file removed only after the checkpoint; surrogate repeatability with `--seed` tested across workers and resume; `text_cells_checked` (was `cells_redacted`); duplicate headers refused, long CSV cells allowed, "=" text stays text in Excel, control characters removed, empty Excel rows dropped.

## Next

- Owner: review the branch (compare link in the last report) and decide on merging into `main`. Do not merge without the owner.
- After a merge: README link to `docs/BATCH.md`, `docs/PROJECT_STATUS.md`, `docs/ROADMAP.md`; a release number for the batch tool.
- PKLI P2 (categories) and P3 (model bake-off) are the next phase items.

## Tests and checks

```powershell
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
uv run --no-sync mypy
uv run --no-sync pytest
```

At the finishing commit: ruff, format and mypy clean; pytest 1038 passed, 3 skipped, 1 failed. The failure, `test_catalog.py::test_committed_catalog_matches_the_data`, happens only in worktrees: the catalog resolves the junction-linked data files to paths outside this checkout's `data/` and seals them. It passes in the main checkout.

## Open problems

- Auto column policy is a heuristic, now fail-safe (unknown columns with words are checked by the detector). A column that is numeric in its first 200 rows and holds names later is still kept. Check `column_policy` in each job report; use a policy file for real work.
- GPU memory use is not reported by `nvidia-smi` on this Windows driver (NOT MEASURED). Peak memory with several CPU workers: NOT MEASURED.
- The long-note token-cap gain is within run-to-run noise on this laptop GPU.
- The GPU environment used here is still in a temporary folder; `scripts\setup_gpu_env.ps1` makes a lasting `.venv-gpu`.
- `test_catalog.py::test_committed_catalog_matches_the_data` fails only in worktrees (junction-linked data).
