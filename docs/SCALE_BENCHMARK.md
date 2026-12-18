# Scale benchmark: the current hybrid on CPU and GPU (PKLI plan, Phase 0)

Script: `scripts/benchmark_scale.py`. Raw numbers: `reports/eval/scale/phase0_benchmark.json`. Run 2026-12-17 on the owner's laptop (AMD 8-core / 16-thread CPU, 16.5 GB RAM, RTX 4050 Laptop GPU 6 GB, on mains power). **A laptop, not a server**: the pilot server is measured in Phase 3 (task 3.1).

**What ran:** the shipped hybrid (release 1.2.5, model v1.2: RoBERTa `roberta_s7` ONNX fp32 + rules). No retraining, no detection change, no accuracy measured.

**Data (synthetic only):** new notes from the v1 generator, **dev template families only**, seed 2027 (not the dev or test sets). Short = one note (mean 464 characters, 66 words); long = five notes joined (2,397 characters, 340 words), closer to a discharge summary. CSV = a synthetic 100,000-row x 50-column file (102.6 MB; reading all rows took 2.65 s); per row the hybrid reads the 3 free-text cells (770 characters per row on average). PrivyMed has **no CSV input yet** (launch plan 3.5): structured columns are not handled and not timed. Data files are in `data/scale/` (git-ignored); `--make-data` rebuilds them.

**Method:** 3 rounds, each configuration in a fresh process, order shuffled per round. Per round: 1,000 short notes, 200 long notes, 300 CSV rows. Median of the 3 rounds, [min, max] in brackets. Memory = peak host RAM of the process (Windows peak working set); GPU memory was **not reported** by `nvidia-smi` on this Windows driver (NOT MEASURED).

## Results

| Configuration | Short notes / hour | Long notes / hour | CSV rows / hour | Peak RAM |
|---|---|---|---|---|
| CPU, 1 note per call, 8 threads | 27,000 [26,200 - 28,800] | 4,000 [3,900 - 4,400] | 14,200 [14,000 - 18,000] | 773 MB |
| CPU, 32 per call, 8 threads | 9,300 [8,100 - 9,800] | 3,000 [2,600 - 3,400] | 3,800 [3,100 - 4,100] | 3,178 MB |
| GPU (CUDA), 1 note per call | 345,500 [241,400 - 357,700] | 92,900 [80,400 - 98,800] | 151,400 [105,400 - 158,600] | 1,115 MB |
| GPU (CUDA), 32 per call | 197,300 [182,500 - 205,800] | 60,600 [56,100 - 63,600] | 83,000 [77,100 - 83,500] | 1,115 MB |

Latency per item, one per call (median p50 / p95): CPU short 104 / 316 ms, long 864 / 1,344 ms; GPU short 9.2 / 16.9 ms, long 35.8 / 58.6 ms. Model load 1.5 to 2.8 s in every configuration (warm disk cache).

## 1 million items: EXTRAPOLATION, not measured

Hours = 1,000,000 / measured rate (median [range]). Assumes the rate holds for the whole run: no thermal throttling, no file I/O, one process.

| Configuration | 1M short notes | 1M long notes | 1M CSV rows |
|---|---|---|---|
| CPU, 1 per call | 37.0 h [34.7 - 38.2] | 251.7 h [227.8 - 259.1] | 70.5 h [55.7 - 71.5] |
| CPU, 32 per call | 107.1 h [102.2 - 123.5] | 329.9 h [292.1 - 379.7] | 263.1 h [245.3 - 322.1] |
| GPU, 1 per call | 2.9 h [2.8 - 4.1] | 10.8 h [10.1 - 12.4] | 6.6 h [6.3 - 9.5] |
| GPU, 32 per call | 5.1 h [4.9 - 5.5] | 16.5 h [15.7 - 17.8] | 12.0 h [12.0 - 13.0] |

## What this says

- **The GPU is the big lever:** about 13x (short) to 23x (long) the best CPU rate on this laptop, at the same model and the same results path (fp32 is batch-invariant, `docs/ONNX.md`; GPU output parity with CPU was **NOT VERIFIED** in this run).
- **Batching made it slower on both devices** here, and much slower on CPU with 4x the RAM. Likely cause (NOT VERIFIED): a batch is padded to its longest window, and the notes vary a lot in length. A batch job should call one note at a time, or sort by length first, until this is measured.
- **CPU only:** a million long notes is roughly 10 days on this laptop (extrapolated). For large back-catalogues a GPU, or several CPU processes, is needed.
- **GPU setup:** `onnxruntime-gpu` 1.32.0 needs the CUDA 13 runtime; it worked from a separate environment with `onnxruntime-gpu[cuda,cudnn]` (a large download of NVIDIA runtime wheels; it took over 10 minutes here). It cannot go in the project's `api` group next to `onnxruntime` (same Python module), and the web app asks ONNX Runtime for the CPU provider only; using the GPU in the product is not built.

## Phase 1: one million rows, measured (not extrapolated)

Script: `privymed-batch` (Phase 1 bulk tool), recorded by `scripts/record_1m_run.py` in `reports/eval/scale/phase1_1m_run.json`. Run 2026-12-17 on the same laptop, on CUDA (GPU environment from `scripts/setup_gpu_env.ps1`), one run (no rounds).

- **Input:** synthetic CSV, 1,000,000 rows x 50 columns (1,028 MB), made by `scripts/benchmark_scale.py --make-csv-rows 1000000`. The hybrid read the 3 free-text columns of every row (3,000,000 cells); the 47 structured columns were copied unchanged.
- **Command:** `python -m privymed.batch --input data/scale/wide_1000000.csv --output data/scale/wide_1000000.redacted.csv --columns clinical_note,nurse_comment,discharge_advice --device cuda --batch 64 --chunk 2048`
- **Result:** 1,000,000 rows out of 1,000,000 in, in **3 h 03 min** (10,975 s from the first to the last log line, including model load, reading and writing the files and a checkpoint every 2,048 rows): **328,000 rows per hour**. Output 898 MB.
- **Replacements made** (counts only; this is not an accuracy measure, the synthetic rows were not scored against gold): PATIENT 3,551,313; DATE 3,730,759; HOSPITAL 2,952,842; PHONE 2,590,472; STAFF 1,900,194; CNIC 1,419,674; ADDRESS 937,915; ID 639,843; EMAIL 360,488.

Compared with Phase 0: the Phase 0 GPU benchmark measured 151,400 rows per hour without file handling (one note per call); the 1-million extrapolation there was 6.6 h. The measured Phase 1 run took 3.1 h, with file handling. The difference comes from length-bucketed batching (step 1); the two runs used different settings, so this is not a controlled comparison. The CPU numbers after Phase 1 are re-measured with `scripts/benchmark_scale.py` (`reports/eval/scale/phase1_benchmark.json`) once that run is done.

### Re-benchmark after Phase 1 (3 rounds)

Same script, data, sizes and method as above (`reports/eval/scale/phase1_benchmark.json`, 2026-12-17, on mains power). Batched configurations now pass 512 notes per call: the windows are sorted by length and run 8 (CPU) or 32 (GPU) at a time. Median [min - max] of 3 rounds.

| Configuration | Short notes / hour | Long notes / hour | CSV rows / hour | Peak RAM |
|---|---|---|---|---|
| CPU, 1 note per call, 8 threads | 36,800 [36,600 - 36,800] | 5,300 [5,000 - 5,300] | 20,800 [20,700 - 20,800] | 774 MB |
| CPU, 512 per call, batch 8, 8 threads | 36,700 [36,300 - 36,800] | 5,000 [5,000 - 5,000] | 22,600 [22,400 - 22,700] | 1,355 MB |
| GPU, 1 note per call | 478,100 [477,400 - 484,900] | 109,800 [109,200 - 110,100] | 188,800 [185,900 - 191,200] | 1,116 MB |
| GPU, 512 per call, batch 32 | 571,700 [571,700 - 572,900] | 87,400 [87,300 - 87,400] | 339,800 [339,400 - 340,200] | 1,116 MB |

1 million items, EXTRAPOLATED (1e6 / median rate): GPU batched 1.7 h short, 11.4 h long, 2.9 h CSV rows; GPU one per call 2.1 h short, 9.1 h long, 5.3 h CSV rows; CPU one per call 27.2 h short, 187.9 h long, 48.1 h CSV rows.

What changed and what did not:
- **The batching penalty is gone.** On CPU, batched calls now run at the one-per-call rate (Phase 0: 3x slower with 4x the RAM). Batching still does not make the CPU faster.
- **GPU batched** is now the fastest setting for short notes (571,700 vs 197,300 per hour in Phase 0) and CSV rows (339,800 vs 83,000). For long notes, one note per call is still faster (109,800 vs 87,400): NOT VERIFIED why; long notes have several windows each, and the batch size of 32 was not tuned for them.
- **The CPU one-per-call rate rose** from 27,000 to 36,800 short notes per hour although that code path did not change. This is machine-state variance between the two sessions (other programs, temperature), not an improvement: compare configurations within one run, not across runs.

### Long notes on the GPU: a token cap per call (3 rounds)

`reports/eval/scale/phase1_gpu_long_tuning.json`, 2026-12-17, on mains power. `--max-batch-tokens N` cuts a batch when its padded size (windows x longest window) would pass N tokens, so long windows go in smaller batches. Outputs do not change: all 600 dev notes give the same spans batched with a cap of 1024 as one per call, on CUDA and on CPU (`scripts/parity_dev.py --max-batch-tokens 1024`, `reports/eval/scale/parity_dev_{cuda,cpu}_tok1024.json`).

| GPU configuration | Short notes / hour | Long notes / hour | CSV rows / hour |
|---|---|---|---|
| 1 note per call | 336,200 [292,300 - 393,100] | 81,900 [78,800 - 99,100] | 123,500 [118,500 - 146,600] |
| 512 per call, batch 32 | 513,000 [384,100 - 525,000] | 79,400 [59,800 - 80,100] | 296,900 [254,400 - 309,600] |
| 512 per call, batch 32, cap 1024 tokens | 561,700 [551,300 - 657,200] | 87,500 [80,800 - 92,300] | 374,000 [371,300 - 395,500] |
| 512 per call, batch 32, cap 4096 tokens | 546,400 [452,900 - 568,300] | 83,800 [71,800 - 85,200] | 343,800 [298,800 - 350,100] |

In this run the 1024-token cap was the fastest setting for all three sets, and for long notes it matched or beat one note per call (87,500 vs 81,900, overlapping ranges). **This run is noisier than the earlier ones** (spreads up to about 30%): code checks were running on the laptop during part of it, and all its rates are lower than the earlier re-benchmark. Treat the ranking as indicative, not as a measured gain. The GPU is close to saturated by one 512-token window, so long notes gain little from batching on this card.

### CPU worker processes (3 rounds)

`scripts/benchmark_workers.py`, `reports/eval/scale/phase1_workers.json`, 2026-12-17, on mains power: `privymed-batch` (hybrid, CPU) on the first 1,000 rows of the synthetic 100k CSV, the 8 physical cores shared out between the workers. The rate includes starting the workers and loading one model per worker.

| Workers (ONNX threads each) | CSV rows / hour |
|---|---|
| 1 (8) | 19,300 [18,800 - 20,000] |
| 2 (4) | 20,900 [20,100 - 21,000] |
| 4 (2) | 19,100 [18,700 - 19,800] |
| 8 (1) | 17,300 [17,300 - 18,000] |

More processes do not make the CPU faster on this laptop: one process already keeps all 8 cores busy, and each extra worker loads another copy of the model. Two workers were slightly faster (about 8%) at a higher memory cost (peak memory NOT MEASURED here). Large jobs need a GPU or more machines, not more workers on one CPU.

## Model v2.0 vs v1.2, same session (2026-12-18, 3 rounds, mains power)

`scripts/benchmark_scale.py --model openmed_small_v2_s42 --v2` and `--model roberta_s7`, commit `1b7a641`; reports `reports/eval/scale/model_v20_benchmark.json` and `model_v12_same_session_benchmark.json`. Median per hour.

| Configuration | v2.0 short / long / CSV rows | v1.2 short / long / CSV rows | Peak RAM v2.0 / v1.2 |
|---|---|---|---|
| CPU, 1 per call, 8 threads | 53,700 / 7,600 / 28,800 | 27,100 / 4,000 / 15,200 | 1,085 / 774 MB |
| CPU, 512 per call, batch 8 | 57,000 / 7,400 / 32,300 | 29,400 / 4,100 / 17,900 | 1,589 / 1,361 MB |
| GPU, 1 per call | 384,600 / 103,100 / 143,300 | 376,500 / 92,600 / 136,800 | 1,427 / 1,115 MB |
| GPU, 512 per call, cap 1024 tokens | 771,000 / 99,300 / 460,100 | 579,800 / 83,900 / 350,800 | 1,427 / 1,116 MB |

Model v2.0 (DeBERTa-v3-small base, 6 layers) is about 2x faster than v1.2 on the CPU and 1.0 to 1.3x on the GPU, with about 300 MB more RAM. One laptop, not a server.
