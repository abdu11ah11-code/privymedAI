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

Later commits: `1b4ab09` (long cells are text whatever the header; this handoff), then the LAUNCH_PLAN PKLI phase.

## Running now / next

1. **1M-row proof run (step 6), started 2026-12-17 02:26** on CUDA, detached (PID 39628):
   `gpuvenv python -m privymed.batch --input data/scale/wide_1000000.csv --output data/scale/wide_1000000.redacted.csv --columns clinical_note,nurse_comment,discharge_advice --device cuda --batch 64 --chunk 2048`
   Log: `data\scale\phase1_1m_run.log` (counts only). Report on success: `data\scale\wide_1000000.redacted.csv.report.json`. If it stopped, rerun the same command with `--resume`.
   When it finishes: copy the report's numbers into `reports/eval/scale/phase1_1m_run.json` (with file sizes, device, start/end from the log) and a "Phase 1" section in `docs/SCALE_BENCHMARK.md`.
2. **Re-measure with `scripts/benchmark_scale.py`** (configs now `cpu_batch8_chunk512_t8`, `gpu_batch32_chunk512`) after the 1M run, so the two don't compete for the GPU and CPU:
   `uv run --no-sync python scripts/benchmark_scale.py --rounds 3 --sizes 1000 200 300 --gpu-python <gpu venv python> --out phase1_benchmark.json`
3. Measure CPU workers (`privymed-batch --workers 2/4`) on the 100k CSV, 3 rounds.
4. Docs: a short `docs/BATCH.md` (usage, column policy, pseudonym key handling), README link, `docs/PROJECT_STATUS.md`.
5. Separate reviewer pass (CLAUDE.md workflow), then the owner decides on merging.

## Tests and checks

```powershell
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
uv run --no-sync mypy
uv run --no-sync pytest
```

At `2b900f2`: ruff, format and mypy clean; pytest 1024 passed, 3 skipped, 1 failed. The failure, `test_catalog.py::test_committed_catalog_matches_the_data`, happens only in worktrees: the catalog resolves the junction-linked data files to paths outside this checkout's `data/` and seals them. It passes in the main checkout.

## Open problems

- Auto column policy is a heuristic. A first version sent `nurse_comment` (free text) to whole-cell STAFF redaction because of the header word "nurse"; fixed so long cells are text whatever the header. On the benchmark CSV, auto now picks the same 3 text columns as `--columns`. The 1M run names its columns with `--columns` so it matches the Phase 0 benchmark exactly. Check `column_policy` in each job report.
- GPU memory use is not reported by `nvidia-smi` on this Windows driver (NOT MEASURED).
- Excel input: NOT IMPLEMENTED (would need an optional dependency).
- Surrogate mode across workers is deterministic only for the same `--seed`, `--workers` and `--chunk`; use `--mode pseudonym` for codes that are consistent across files.
