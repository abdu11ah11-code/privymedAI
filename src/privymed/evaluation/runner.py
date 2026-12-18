"""Run a detection system on a dataset split and write a reproducible evaluation report.

Usage::

    uv run privymed-eval --system regex --split dev

Test splits are refused unless ``--final`` is given (Milestone 8 only; CLAUDE.md
rule 3), and even then the dataset manifest is verified first.
"""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
import time
from collections.abc import Callable, Sequence
from pathlib import Path

import numpy as np

from privymed.config import find_repo_root
from privymed.data_generation.dataset import verify_manifest
from privymed.detectors.base import Detector
from privymed.evaluation.metrics import MODES, evaluate
from privymed.evaluation.predictions import PREDS_DIR, run_name, write_predictions
from privymed.io import read_documents
from privymed.logging_utils import get_logger, setup_logging
from privymed.schema import Document, Span

log = get_logger(__name__)
RAW_DIR = "reports/eval/raw"  # git-ignored raw model outputs
LATENCY_SAMPLE = 100  # documents timed one at a time for batch-capable systems
DEV_SPLITS = frozenset({"train", "dev"})  # allowlist: anything else needs --final
MANIFEST_DIR = "data/manifests"  # every frozen manifest here has its test files guarded


Params = dict[str, float | str]


def _regex(**params: float | str) -> Detector:
    from privymed.detectors.regex import RegexDetector

    if params:
        raise ValueError("regex takes no parameters")
    return RegexDetector()


def _presidio(**params: float | str) -> Detector:
    from privymed.detectors.presidio import PresidioDetector

    return PresidioDetector(**params)  # type: ignore[arg-type]


def _transformer(**params: float | str) -> Detector:
    from privymed.detectors.transformer import TransformerDetector

    if set(params) - {"checkpoint"}:
        raise ValueError(f"unknown transformer params: {sorted(set(params) - {'checkpoint'})}")
    ckpt = params.get("checkpoint")
    return TransformerDetector(checkpoint=str(ckpt) if ckpt is not None else None)


# System name -> factory(**params). Imports are lazy so heavy systems load only when asked for.
def _llm(**params: float | str) -> Detector:
    from privymed.detectors.llm import DEFAULT_MODEL, LLMDetector

    unknown = set(params) - {"model", "n_examples", "num_ctx", "seed"}
    if unknown:  # review M5-8: unknown keys used to be silently ignored
        raise ValueError(f"unknown llm params: {sorted(unknown)}")
    return LLMDetector(
        model=str(params.get("model", DEFAULT_MODEL)),
        n_examples=int(params.get("n_examples", 3)),
        num_ctx=int(params.get("num_ctx", 8192)),
        seed=int(params.get("seed", 0)),
    )


def _hybrid(**params: float | str) -> Detector:
    from privymed.hybrid.fusion import HybridDetector

    rules = ("name_filter", "regex_snap", "regex_add", "word_snap", "code_filter", "punct_merge")
    unknown = set(params) - {"checkpoint", "backend", "v2", *rules}
    if unknown:
        raise ValueError(f"unknown hybrid params: {sorted(unknown)}")
    ckpt = params.get("checkpoint")
    return HybridDetector(
        checkpoint=str(ckpt) if ckpt is not None else None,
        name_filter=_flag(params.get("name_filter", 1)),
        regex_snap=_flag(params.get("regex_snap", 1)),
        regex_add=_flag(params.get("regex_add", 1)),
        word_snap=_flag(params.get("word_snap", 1)),
        code_filter=_flag(params.get("code_filter", 1)),
        punct_merge=_flag(params.get("punct_merge", 1)),
        backend=str(params.get("backend", "torch")),
        v2=_flag(params.get("v2", 0)),
    )


def _onnx(**params: float | str) -> Detector:
    from privymed.onnx.runtime import OnnxDetector

    unknown = set(params) - {"model_dir", "variant", "threads", "batch_size"}
    if unknown:
        raise ValueError(f"unknown onnx params: {sorted(unknown)}")
    threads, batch = params.get("threads"), params.get("batch_size")
    model_dir = params.get("model_dir")
    return OnnxDetector(
        model_dir=str(model_dir) if model_dir is not None else None,
        variant=str(params.get("variant", "fp32")),
        threads=int(threads) if threads is not None else None,
        batch_size=int(batch) if batch is not None else None,
    )


def _flag(value: float | str) -> bool:
    """Strict boolean parameter (review M6-2: bool("false") is True)."""
    if value in (1, 1.0, "1", "true", "True"):
        return True
    if value in (0, 0.0, "0", "false", "False"):
        return False
    raise ValueError(f"expected a 0/1/true/false flag, got {value!r}")


def _regex_v2(**params: float | str) -> Detector:
    from privymed.detectors.regex_v2 import RegexV2Detector

    if params:
        raise ValueError("regex_v2 takes no params")
    return RegexV2Detector()


SYSTEMS: dict[str, Callable[..., Detector]] = {
    "hybrid": _hybrid,
    "regex": _regex,
    "regex_v2": _regex_v2,
    "presidio": _presidio,
    "transformer": _transformer,
    "llm": _llm,
    "onnx": _onnx,
}


def register(name: str, factory: Callable[..., Detector]) -> None:
    """Make a detector factory available to the runner under ``name``."""
    SYSTEMS[name] = factory


def _parse_params(items: Sequence[str]) -> Params:
    out: Params = {}
    for item in items:
        key, _, value = item.partition("=")
        try:
            out[key.strip()] = float(value)
        except ValueError:
            out[key.strip()] = value  # e.g. checkpoint=models/distilbert_s13
    return out


DIRTY_PATHS = ("src", "configs", "scripts", "tools", "pyproject.toml", "uv.lock")


def _git_state(root: Path) -> dict[str, object]:
    """HEAD commit and whether code that produces results had uncommitted changes.

    Review M3-6 added src/configs; review M9-I5 added scripts/ and tools/ (benchmark and
    browser-probe reports are produced there)."""
    try:

        def git(*args: str) -> str:
            return subprocess.run(
                ["git", *args], cwd=root, capture_output=True, text=True, check=True
            ).stdout.strip()

        commit = git("rev-parse", "--short", "HEAD")
        dirty = bool(git("status", "--porcelain", "--", *DIRTY_PATHS))
    except (OSError, subprocess.CalledProcessError):
        return {"commit": "unknown", "dirty": True}
    return {"commit": commit, "dirty": dirty}


def _package_versions() -> dict[str, str]:
    from importlib.metadata import PackageNotFoundError, version

    out = {}
    for pkg in (
        "privymed", "numpy", "scipy", "presidio-analyzer", "spacy", "en-core-web-lg",
        "torch", "transformers", "tokenizers", "safetensors",
    ):  # fmt: skip
        try:
            out[pkg] = version(pkg)
        except PackageNotFoundError:
            continue
    return out


def _protected_test_hashes(root: Path) -> set[str]:
    """SHA-256 of every non-train/dev file listed in any manifest under data/manifests/."""
    hashes: set[str] = set()
    for path in sorted((root / MANIFEST_DIR).glob("*.json")):
        files = json.loads(path.read_text(encoding="utf-8")).get("files", {})
        hashes |= {info["sha256"] for name, info in files.items() if name not in DEV_SPLITS}
    return hashes


def _guard_split(split: str, file_info: dict[str, str], root: Path, final: bool) -> None:
    """Refuse test data outside the Milestone 8 final evaluation.

    Allowlist by name (only train/dev), and by content: a file whose hash equals a
    frozen test file is refused under any split name (review M3-5: a manifest aliasing
    test_id as "holdout" passed the old name-only blacklist).
    """
    if final:
        return
    if split not in DEV_SPLITS:
        raise PermissionError(
            f"split {split!r} is not a development split: only the Milestone 8 final "
            "evaluation may use it (pass --final). Develop and tune on 'dev'."
        )
    if file_info["sha256"] in _protected_test_hashes(root):
        raise PermissionError(f"split {split!r} contains a frozen test file (hash match)")


def run_detector(
    detector: Detector, docs: Sequence[Document], warmup: int = 5
) -> tuple[dict[str, list[Span]], np.ndarray]:
    """Predict every document; return predictions and per-document latency (ms).

    Detectors with ``prefers_batch = True`` (GPU models) run ``detect_batch`` in chunks
    of ``detector.batch_size``; each document is assigned chunk time / chunk size.
    Batching matters for correctness too, not just speed: under bf16, batch size and
    padding change a few borderline predictions (11/600 dev documents for DistilBERT),
    so evaluation must use the same batch configuration as training-time selection.
    """
    for doc in docs[:warmup]:  # warm caches / lazy model loading outside the timed loop
        detector.detect(doc.text)
    reset = getattr(detector, "reset_stats", None)
    if callable(reset):  # statistics must cover the evaluated documents only (606 -> 600)
        reset()
    preds: dict[str, list[Span]] = {}
    latency = np.zeros(len(docs))
    if getattr(detector, "prefers_batch", False):
        # One call over the whole split, exactly like training-time dev selection, so the
        # model packs *windows* into batches identically (chunking by documents changed
        # window batches and moved RoBERTa dev F1 0.9914 -> 0.9916). Latency = mean only.
        t0 = time.perf_counter()
        outs = detector.detect_batch([d.text for d in docs])
        latency[:] = (time.perf_counter() - t0) * 1000 / max(1, len(docs))
        for doc, spans in zip(docs, outs, strict=True):
            preds[doc.doc_id] = spans
        return preds, latency
    for i, doc in enumerate(docs):
        t0 = time.perf_counter()
        preds[doc.doc_id] = detector.detect(doc.text)
        latency[i] = (time.perf_counter() - t0) * 1000
    return preds, latency


def _write_raw_outputs(detector: Detector, docs: Sequence[Document], root: Path, name: str) -> None:
    """Save raw model responses (git-ignored) for error analysis without a re-run."""
    raw = getattr(detector, "raw_outputs", None)
    if not raw:
        return
    from privymed.detectors.llm import LLMDetector, text_key, write_prompt_preview

    out_dir = root / RAW_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    lines = []
    for doc in docs:
        entry = raw.get(text_key(doc.text))
        if entry is not None:
            lines.append(json.dumps({"doc_id": doc.doc_id, **entry}))
    (out_dir / f"{name}.jsonl").write_text(
        "".join(line + "\n" for line in lines), encoding="utf-8", newline="\n"
    )
    if isinstance(detector, LLMDetector):
        write_prompt_preview(out_dir / f"{name}_prompt.txt", detector)


def evaluate_system(
    system: str,
    split: str,
    manifest_path: Path,
    root: Path,
    final: bool = False,
    params: Params | None = None,
) -> dict[str, object]:
    """Run one system on one split of a verified manifest and return its report.

    Test splits are refused unless ``final`` is set (Milestone 8 only).
    """
    params = params or {}
    if split not in DEV_SPLITS and not final:  # fail fast, before reading anything
        _guard_split(split, {"sha256": ""}, root, final)
    verify_manifest(manifest_path, root=root)  # data must match the frozen manifest
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if split not in manifest["files"]:
        raise KeyError(f"split {split!r} not in manifest")
    _guard_split(split, manifest["files"][split], root, final)
    docs = read_documents(root / manifest["files"][split]["path"])

    detector = SYSTEMS[system](**params)
    load_t0 = time.perf_counter()
    detector.detect("warm-up")
    load_ms = (time.perf_counter() - load_t0) * 1000
    preds, latency = run_detector(detector, docs)
    result = evaluate(docs, preds)
    name = run_name(system, manifest["version"], split, params)
    _write_raw_outputs(detector, docs, root, name)
    write_predictions(root / PREDS_DIR / f"{name}.jsonl", preds)
    batched = getattr(detector, "prefers_batch", False)
    total_s = latency.sum() / 1000  # throughput comes from the scored run
    if batched:
        # Comparable latency (review M4-7): time single-document calls on a fixed sample, the
        # same way regex/Presidio are timed. Scores still come from the whole-split call.
        sample = docs[:LATENCY_SAMPLE]
        latency = np.zeros(len(sample))
        for i, doc in enumerate(sample):
            t0 = time.perf_counter()
            detector.detect(doc.text)
            latency[i] = (time.perf_counter() - t0) * 1000
    log.info("%s on %s: %d docs evaluated", system, split, len(docs))

    chars = sum(len(d.text) for d in docs)
    return {
        "system": system,
        "dataset_version": manifest["version"],
        "split": split,
        "params": params,
        "detector_config": detector.config() if hasattr(detector, "config") else {},
        "git": _git_state(root),
        "packages": _package_versions(),
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "processor": platform.processor(),
        },
        "latency_mode": f"per_document_sample_{LATENCY_SAMPLE}" if batched else "per_document",
        "latency_ms_per_doc": {
            "mean": round(float(latency.mean()), 3),
            "p50": round(float(np.percentile(latency, 50)), 3),
            "p95": round(float(np.percentile(latency, 95)), 3),
        },
        "throughput_mode": "whole_split_batched" if batched else "per_document",
        "throughput": {
            "docs_per_s": round(len(docs) / total_s, 1) if total_s else None,
            "chars_per_s": round(chars / total_s) if total_s else None,
        },
        "first_call_ms": round(load_ms, 1),
        "metrics": result.summary(bootstrap=True),
    }


def sweep(
    system: str,
    key: str,
    values: Sequence[float],
    manifest_path: Path,
    root: Path,
    split: str = "dev",
) -> dict[str, object]:
    """Evaluate one parameter grid on a *development* split and pick the best strict F1.

    Test splits are always refused: tuning on test is never legitimate.
    """
    if split not in DEV_SPLITS:
        raise PermissionError("parameter sweeps may only use development splits")
    rows = []
    for value in values:
        report = evaluate_system(system, split, manifest_path, root, params={key: value})
        metrics = report["metrics"]
        assert isinstance(metrics, dict)
        rows.append(
            {
                key: value,
                "strict": metrics["strict"]["micro"],
                "overlap_f1": metrics["overlap"]["micro"]["f1"],
                "leak_rate": metrics["leak_rate"],
            }
        )
    best = max(rows, key=lambda r: (r["strict"]["f1"], -r[key]))  # tie -> lower threshold
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    return {
        "system": system,
        "dataset_version": manifest["version"],
        "split": split,
        "param": key,
        "rows": rows,
        "best": best,
        "git": _git_state(root),
        "packages": _package_versions(),
        "environment": {"python": platform.python_version(), "platform": platform.platform()},
    }


def _print_summary(report: dict[str, object]) -> None:
    metrics = report["metrics"]
    assert isinstance(metrics, dict)
    print(f"{report['system']} on {report['dataset_version']}/{report['split']}")
    for mode in MODES:
        block = metrics[mode]
        m, ci = block["micro"], block["ci95"]["f1"]
        print(
            f"  {mode:<8} P={m['precision']:.3f} R={m['recall']:.3f} F1={m['f1']:.3f} "
            f"[{ci[0]:.3f}, {ci[1]:.3f}]  macroF1={block['macro_f1']:.3f}"
        )
    print(f"  leak rate {metrics['leak_rate']:.3%}   latency {report['latency_ms_per_doc']}")


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Evaluate a PrivyMed detection system.")
    parser.add_argument("--system", required=True, choices=sorted(SYSTEMS))
    parser.add_argument("--split", default="dev")
    parser.add_argument("--manifest", type=Path, default=Path("data/manifests/v1.json"))
    parser.add_argument("--report-dir", type=Path, default=Path("reports/eval"))
    parser.add_argument("--final", action="store_true", help="Milestone 8 only: allow test splits")
    parser.add_argument("--param", action="append", default=[], help="detector param key=value")
    parser.add_argument("--sweep", help="dev-only grid, e.g. score_threshold=0.3,0.4,0.5")
    args = parser.parse_args(argv)
    setup_logging("INFO")
    root = find_repo_root()
    if args.sweep:
        key, _, raw = args.sweep.partition("=")
        result = sweep(
            args.system,
            key,
            [float(v) for v in raw.split(",")],
            root / args.manifest,
            root,
            args.split,
        )
        out = root / args.report_dir / f"{args.system}_sweep_{key}_{args.split}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
        for row in result["rows"]:  # type: ignore[attr-defined]
            s = row["strict"]
            print(
                f"  {key}={row[key]:<5} strict P={s['precision']:.3f} R={s['recall']:.3f} "
                f"F1={s['f1']:.3f}  leak={row['leak_rate']:.3%}"
            )
        print(f"  best: {key}={result['best'][key]}  report: {out.as_posix()}")  # type: ignore[index]
        return
    params = _parse_params(args.param)
    report = evaluate_system(
        args.system, args.split, root / args.manifest, root, args.final, params
    )
    # Non-default params get their own file, so they never overwrite the canonical report.
    name = run_name(args.system, str(report["dataset_version"]), args.split, params) + ".json"
    out = (root / args.report_dir / name).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    _print_summary(report)
    print(f"  report: {out.as_posix()}")


if __name__ == "__main__":
    main()
