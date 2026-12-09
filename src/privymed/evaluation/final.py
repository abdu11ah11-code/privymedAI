"""Milestone 8: the one-time final evaluation on test-ID and test-OOD (docs/EVALUATION.md).

Usage:
    uv run privymed-final --dry-run --systems regex,hybrid   # rehearsal on dev
    uv run privymed-final                                     # the one real run

The real run refuses unless the code tree is clean and the systems fingerprint equals the
one frozen in ``data/manifests/ood_v1.json``. Each system predicts each test text once;
test-OOD predictions are scored against all three pre-registered golds (sensitivity
analysis). Writes ``reports/eval/final/m8_final.json`` (counts and metrics only).
"""

from __future__ import annotations

import argparse
import json
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import yaml
from scipy.stats import kendalltau, rankdata

from privymed.config import find_repo_root
from privymed.data_generation.ood_review import systems_fingerprint
from privymed.evaluation.metrics import EvalResult, evaluate
from privymed.evaluation.predictions import PREDS_DIR, read_predictions, run_name
from privymed.evaluation.runner import SYSTEMS, _git_state, evaluate_system
from privymed.io import read_documents
from privymed.logging_utils import get_logger, setup_logging
from privymed.schema import Document, Span

log = get_logger(__name__)

ID_MANIFEST = Path("data/manifests/v1.json")
OOD_MANIFEST = Path("data/manifests/ood_v1.json")
REVIEW = Path("data/synthetic/ood_v1/review.jsonl")
OUT_DIR = Path("reports/eval/final")
GOLDS = ("test_ood_planted", "test_ood_planted_adds", "test_ood")  # last = headline gold
THREADS = 8  # fixed CPU thread count for torch (latency protocol)
LATENCY_REPEATS = 3
LATENCY_DOCS = {"llm": 20}  # per-document timing sample; default below
LATENCY_DOCS_DEFAULT = 100
N_BOOT, SEED = 1000, 0
# Systems that never use the torch device; the LLM runs on the GPU through Ollama.
FIXED_DEVICE = {"regex": "cpu", "presidio": "cpu (spaCy)", "llm": "Ollama (GPU, local server)"}


def preregistered(root: Path) -> dict[str, tuple[str, dict[str, float | str]]]:
    """The six pre-registered configurations, checkpoints read from selected_models.yaml."""
    sel = yaml.safe_load((root / "configs/selected_models.yaml").read_text(encoding="utf-8"))
    rules = {k: str(int(v)) for k, v in sel["hybrid"]["rules"].items()}
    # Model v1.1 (D, E) and v1.2 (F) rules: not in v1.0 (M8).
    rules |= {"word_snap": "0", "code_filter": "0", "punct_merge": "0"}
    return {
        "regex": ("regex", {}),
        "presidio": ("presidio", {}),
        "roberta": ("transformer", {"checkpoint": sel["primary"]["checkpoint"]}),
        "deberta": ("transformer", {"checkpoint": sel["variants"][0]["checkpoint"]}),
        "llm": ("llm", {}),
        "hybrid": ("hybrid", {"checkpoint": sel["hybrid"]["checkpoint"], **rules}),
    }


def _strict(r: EvalResult) -> dict[str, Any]:
    m = r.micro("strict").as_dict()
    return {**m, "ci95": r.bootstrap("strict", N_BOOT, SEED)["f1"], "chars_missed": r.leaked_chars}


def _paired_diff_ci(a: EvalResult, b: EvalResult) -> tuple[float, float]:
    """Paired bootstrap 95% CI of strict micro F1(a) - F1(b), same document resamples."""
    rng = np.random.default_rng(SEED)
    idx = rng.integers(0, a.n_docs, size=(N_BOOT, a.n_docs))

    def f1(counts: np.ndarray) -> np.ndarray:
        s = counts[idx].sum(axis=1)
        tp, fp, fn = s[:, 0], s[:, 1], s[:, 2]
        denom = 2 * tp + fp + fn
        return np.where(denom > 0, 2 * tp / np.maximum(denom, 1), 0.0)

    d = f1(a.doc_counts["strict"]) - f1(b.doc_counts["strict"])
    return (round(float(np.percentile(d, 2.5)), 4), round(float(np.percentile(d, 97.5)), 4))


def _ranks(values: dict[str, float], higher_better: bool) -> dict[str, int]:
    names = sorted(values)
    v = np.array([values[n] for n in names], dtype=float)
    r = rankdata(-v if higher_better else v, method="min")
    return {n: int(x) for n, x in zip(names, r, strict=True)}


def sensitivity(results: dict[str, dict[str, EvalResult]]) -> dict[str, Any]:
    """results[gold][system] -> rankings, Kendall tau vs the final gold, flipped pairs."""
    final = results[GOLDS[-1]]
    names = sorted(final)
    f1 = {g: {s: r.micro("strict").f1 for s, r in res.items()} for g, res in results.items()}
    miss = {g: {s: float(r.leaked_chars) for s, r in res.items()} for g, res in results.items()}
    out: dict[str, Any] = {}
    for g, res in results.items():
        rank_f1, rank_miss = _ranks(f1[g], True), _ranks(miss[g], False)
        ref_f1, ref_miss = _ranks(f1[GOLDS[-1]], True), _ranks(miss[GOLDS[-1]], False)
        flipped = []
        for i, a in enumerate(names):
            for b in names[i + 1 :]:
                here = np.sign(f1[g][a] - f1[g][b])
                there = np.sign(f1[GOLDS[-1]][a] - f1[GOLDS[-1]][b])
                if here != there:
                    flipped.append(
                        {"a": a, "b": b, "f1_diff": round(f1[g][a] - f1[g][b], 4),
                         "paired_ci95": _paired_diff_ci(res[a], res[b])}
                    )  # fmt: skip
        out[g] = {
            "table": {s: _strict(res[s]) for s in names},
            "rank_strict_f1": rank_f1,
            "rank_chars_missed": rank_miss,
            "kendall_tau_strict_f1": _tau(rank_f1, ref_f1, names),
            "kendall_tau_chars_missed": _tau(rank_miss, ref_miss, names),
            "pairs_ordered_differently": flipped,
        }
    return out


def _tau(r1: dict[str, int], r2: dict[str, int], names: list[str]) -> float | None:
    tau = kendalltau([r1[n] for n in names], [r2[n] for n in names]).statistic
    return None if np.isnan(tau) else round(float(tau), 4)


def _overlaps(a: Span, others: Sequence[Span]) -> bool:
    return any(a.start < o.end and o.start < a.end for o in others)


def flag_credit(root: Path, planted: list[Document], final: list[Document]) -> dict[str, Any]:
    """How many review-added final spans each flag source had proposed (descriptive)."""
    sources: dict[str, dict[str, list[str]]] = {}
    for line in (root / REVIEW).read_text(encoding="utf-8").splitlines():
        if line.strip():
            rec = json.loads(line)
            sources[rec["doc_id"]] = rec.get("flag_sources", {})
    planted_by_id = {d.doc_id: d.spans for d in planted}
    counts: dict[str, int] = {}
    added = 0
    for doc in final:
        flags = sources.get(doc.doc_id, {})
        by_key: dict[tuple[int, int, str], set[str]] = {}
        for fid, reasons in flags.items():
            s, e, label = fid.split(":")[:3]
            by_key.setdefault((int(s), int(e), label), set()).update(reasons)
        for sp in doc.spans:
            if _overlaps(sp, planted_by_id[doc.doc_id]):
                continue
            added += 1
            for reason in by_key.get((sp.start, sp.end, sp.label.value), set()):
                counts[reason] = counts.get(reason, 0) + 1
    return {"review_added_spans": added, "proposed_exactly_by": dict(sorted(counts.items()))}


def latency(system: str, params: dict[str, float | str], texts: list[str]) -> dict[str, Any]:
    """Repeated single-document timing on a fixed sample (scores never come from here)."""
    import torch

    det = SYSTEMS[system](**params)
    for t in texts[:5]:
        det.detect(t)
    runs = []
    for _ in range(LATENCY_REPEATS):
        ms = []
        for t in texts:
            t0 = time.perf_counter()
            det.detect(t)
            ms.append((time.perf_counter() - t0) * 1000)
        runs.append(round(float(np.percentile(ms, 50)), 3))
    return {
        "docs": len(texts),
        "repeats": LATENCY_REPEATS,
        "p50_ms_per_run": runs,
        "p50_ms_median": round(float(np.median(runs)), 3),
        "torch_threads": torch.get_num_threads(),
        "device": FIXED_DEVICE.get(system)
        or (torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu"),
    }


def _docs(root: Path, manifest: Path, split: str) -> list[Document]:
    info = json.loads((root / manifest).read_text(encoding="utf-8"))["files"][split]
    return read_documents(root / info["path"])


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true", help="rehearse on dev, not test")
    ap.add_argument("--systems", default="", help="comma list (dry run only); default all six")
    args = ap.parse_args(argv)
    setup_logging()
    import torch

    torch.set_num_threads(THREADS)
    root = find_repo_root()
    frozen = json.loads((root / OOD_MANIFEST).read_text(encoding="utf-8"))["systems_fingerprint"]
    fingerprint = systems_fingerprint(root)
    if fingerprint != frozen:
        raise SystemExit("systems changed since the test-OOD review started; refusing")
    git = _git_state(root)
    systems = preregistered(root)
    if args.systems:
        if not args.dry_run:
            raise SystemExit("--systems is for dry runs; the final run evaluates all six")
        systems = {k: v for k, v in systems.items() if k in args.systems.split(",")}
    if not args.dry_run and git["dirty"]:
        raise SystemExit("uncommitted changes in result-producing code; commit first")
    out_path = root / OUT_DIR / ("m8_dryrun_dev.json" if args.dry_run else "m8_final.json")
    if not args.dry_run and out_path.exists():
        raise SystemExit(f"{out_path} exists: the final evaluation runs once")

    # (report key, manifest, split, gold files scored with the same predictions)
    if args.dry_run:
        plan = [("id", ID_MANIFEST, "dev", ["dev"]), ("ood", ID_MANIFEST, "dev", ["dev"] * 3)]
    else:
        plan = [("id", ID_MANIFEST, "test_id", ["test_id"]),
                ("ood", OOD_MANIFEST, "test_ood", list(GOLDS))]  # fmt: skip
    final = not args.dry_run
    report: dict[str, Any] = {"git": git, "systems_fingerprint": fingerprint,
                              "dry_run": args.dry_run, "systems": {}}  # fmt: skip
    scored: dict[str, dict[str, EvalResult]] = {g: {} for g in GOLDS}
    for name, (system, params) in systems.items():
        log.info("M8: %s", name)
        entry: dict[str, Any] = {"system": system, "params": params}
        for key, manifest, split, golds in plan:
            res = evaluate_system(system, split, root / manifest, root, final=final, params=params)
            entry[key] = res
            if key == "ood":
                version = json.loads((root / manifest).read_text(encoding="utf-8"))["version"]
                preds = read_predictions(
                    root / PREDS_DIR / f"{run_name(system, version, split, params)}.jsonl"
                )
                texts = None
                for gold_name, gold_split in zip(GOLDS, golds, strict=True):
                    docs = _docs(root, manifest, gold_split)
                    same = [(d.doc_id, d.text) for d in docs]
                    if texts is not None and same != texts:
                        raise SystemExit("the test-OOD golds differ in notes or order")
                    texts = same
                    scored[gold_name][name] = evaluate(docs, preds)
        sample = _docs(root, ID_MANIFEST, plan[0][2])
        n = LATENCY_DOCS.get(name, LATENCY_DOCS_DEFAULT)
        entry["latency_repeated"] = latency(system, params, [d.text for d in sample[:n]])
        report["systems"][name] = entry

    if len(systems) > 1:
        report["sensitivity"] = sensitivity(scored)
    if not args.dry_run:
        report["flag_credit"] = flag_credit(
            root, _docs(root, OOD_MANIFEST, GOLDS[0]), _docs(root, OOD_MANIFEST, GOLDS[-1])
        )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    log.info("wrote %s", out_path.relative_to(root))
    for g, block in report.get("sensitivity", {}).items():
        print(g)
        for s, row in block["table"].items():
            print(f"  {s:9s} F1 {row['f1']:.4f} {row['ci95']}  missed {row['chars_missed']}")


if __name__ == "__main__":
    main()
