"""The single run of the held-out eval-v2 set (PKLI P3 model bake-off). Runs ONCE.

    uv run --no-sync python scripts/eval_v2_final.py

Reads the pre-registered systems from ``configs/bakeoff_v2.yaml`` (committed before this run;
see docs/MODEL_BAKEOFF.md), refuses to run with uncommitted code or if its report already
exists, checks ``data/manifests/v2.json`` and scores every system on ``test_id`` of dataset
v2 (eval-v2). Writes reports/eval/v2/final/eval_v2_final.json: metrics per system, the commit
and the pre-registration hash. Nothing may be tuned after this run.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
PREREG = ROOT / "configs/bakeoff_v2.yaml"
MANIFEST = ROOT / "data/manifests/v2.json"
OUT = ROOT / "reports/eval/v2/final/eval_v2_final.json"


def main() -> None:
    from privymed.evaluation.metrics import leak_chars
    from privymed.evaluation.predictions import PREDS_DIR, read_predictions, run_name
    from privymed.evaluation.runner import _git_state, evaluate_system
    from privymed.io import read_documents
    from privymed.schema import OFF_BY_DEFAULT

    if OUT.exists():
        raise SystemExit(f"{OUT.relative_to(ROOT)} exists: eval-v2 runs once")
    git = _git_state(ROOT)
    if git["dirty"]:
        raise SystemExit("uncommitted changes in result-producing code: commit first")
    prereg_bytes = PREREG.read_bytes()
    systems = yaml.safe_load(prereg_bytes)["systems"]
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    results = {}
    for key, spec in systems.items():
        params = {k: v for k, v in (spec.get("params") or {}).items()}
        res = evaluate_system(spec["system"], "test_id", MANIFEST, ROOT, final=True, params=params)
        results[key] = {k: res[k] for k in ("system", "params", "metrics", "latency_ms_per_doc")}
        # Decision metric (pre-registered): gold characters left visible, over the types a
        # new policy redacts (AGE, OCCUPATION, EMPLOYER are off by default).
        docs = read_documents(ROOT / manifest["files"]["test_id"]["path"])
        name = run_name(spec["system"], manifest["version"], "test_id", params)
        preds = read_predictions(ROOT / PREDS_DIR / f"{name}.jsonl")
        missed = total = 0
        for d in docs:
            gold = [g for g in d.spans if g.label not in OFF_BY_DEFAULT]
            m, t = leak_chars(gold, preds.get(d.doc_id, []))
            missed, total = missed + m, total + t
        results[key]["missed_chars_default_types"] = {"missed": missed, "gold": total}
        print(key, res["metrics"]["strict"]["micro"], res["metrics"]["leaked_chars"], flush=True)  # type: ignore[index]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    report = {
        "what": "single pre-registered run of eval-v2 (data/manifests/v2.json, test_id)",
        "git": git,
        "preregistration_sha256": hashlib.sha256(prereg_bytes).hexdigest(),
        "results": results,
    }
    OUT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"report: {OUT.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main()
