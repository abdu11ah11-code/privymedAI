"""Synthetic dataset catalog (plan 003, Part B).

``privymed-catalog build`` turns the frozen manifests in ``data/manifests`` into
``web/src/static/catalog.json``, which the web app displays as is. Every number in the
catalog therefore comes from this script (CLAUDE.md rule 1).

Only the *open* splits are read: a split is open only if its manifest version is a frozen
release (``v`` + digits), its name is ``train`` or ``dev``, its file is ``<split>.jsonl``
inside ``data/``, and that file is not also listed by any sealed entry. Everything else is
sealed (test-ID) or in review (test-OOD drafts) and contributes only the totals and hash
already in its manifest: its file is never opened and its family names are not copied
(CLAUDE.md rule 3).
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import threading
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from privymed.config import find_repo_root
from privymed.data_generation.dataset import sha256_file
from privymed.io import iter_documents
from privymed.logging_utils import setup_logging
from privymed.schema import Document

logger = logging.getLogger(__name__)

MANIFEST_DIR = Path("data") / "manifests"
DEFAULT_OUT = Path("web") / "src" / "static" / "catalog.json"
OPEN_SPLITS = frozenset({"train", "dev"})  # the only split files this module may open
_RELEASE = re.compile(r"(?:ood_)?v\d+")  # frozen releases; drafts and reviews stay in review
SCHEMA_VERSION = 1
_SPLIT_ORDER = {"train": 0, "dev": 1, "test_id": 2}


@dataclass(frozen=True)
class _Entry:
    manifest: dict[str, Any]
    split: str
    info: dict[str, Any]

    @property
    def version(self) -> str:
        """Dataset release this entry belongs to, e.g. ``v1``."""
        return str(self.manifest["version"])

    @property
    def id(self) -> str:
        """Stable catalog id: ``<version>-<split>``."""
        return f"{self.version}-{self.split}"


def _manifests(root: Path) -> list[dict[str, Any]]:
    directory = root / MANIFEST_DIR
    if not directory.is_dir():
        raise FileNotFoundError(f"{directory} missing (generate the data first)")
    manifests = []
    for path in sorted(directory.glob("*.json")):
        manifest = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(manifest.get("version"), str) or not isinstance(
            manifest.get("files"), dict
        ):
            raise ValueError(f"{path.name}: not a dataset manifest (needs 'version' and 'files')")
        manifests.append(manifest)
    return manifests


def _inside(root: Path, rel: str) -> Path | None:
    """``root/rel`` resolved, or None if it leaves ``root/data`` (absolute, ``..``, symlink)."""
    path = (root / rel).resolve()
    return path if path.is_relative_to((root / "data").resolve()) else None


def _split_entries(root: Path) -> tuple[list[_Entry], list[_Entry]]:
    """(open, sealed) entries of every manifest. Opens no data file."""
    entries = [
        _Entry(m, split, info)
        for m in _manifests(root)
        for split, info in sorted(m["files"].items())
    ]
    claimed_open = [
        e
        for e in entries
        if _RELEASE.fullmatch(e.version)
        and e.split in OPEN_SPLITS
        and Path(str(e.info.get("path", ""))).name == f"{e.split}.jsonl"
    ]
    sealed = [e for e in entries if e not in claimed_open]
    sealed_paths = {
        p for e in sealed if (p := _inside(root, str(e.info.get("path", "")))) is not None
    }
    opened = []
    for e in claimed_open:
        path = _inside(root, str(e.info["path"]))
        if path is None or path in sealed_paths:
            sealed.append(e)  # outside data/ or the same file as a sealed split: never opened
        else:
            opened.append(e)
    return opened, sealed


def _families_of(doc: Document) -> list[str]:
    family = str(doc.metadata.get("family", ""))
    if not family:
        raise ValueError(f"{doc.doc_id}: document has no family")
    return family.split("+")


def _sealed_entry(e: _Entry) -> dict[str, Any]:
    families = e.info.get("families")
    sha = e.info.get("sha256")
    if not isinstance(sha, str):
        raise ValueError(f"{e.id}: manifest entry has no sha256")
    return {
        "id": e.id,
        "version": e.version,
        "split": e.split,
        "access": "sealed" if _RELEASE.fullmatch(e.version) else "in_review",
        "documents": e.info.get("documents", e.info.get("docs")),  # ood manifests say "docs"
        "spans": e.info.get("spans"),
        "families": len(families) if isinstance(families, list) else None,
        "sha256": sha,
    }


def _check_totals(split: str, info: dict[str, Any], documents: int, spans: int) -> None:
    for key, actual in (("documents", documents), ("spans", spans)):
        expected = info.get(key)
        if expected is not None and expected != actual:
            raise ValueError(f"{split}: manifest says {expected} {key}, the file has {actual}")


def _open_split(root: Path, e: _Entry) -> tuple[dict[str, Any], list[Document]]:
    path = _inside(root, str(e.info["path"]))
    if path is None or not path.is_file():
        raise FileNotFoundError(
            f"{e.split}: {e.info['path']} missing (regenerate with the manifest config)"
        )
    if sha256_file(path) != e.info["sha256"]:
        raise ValueError(f"{e.split}: hash mismatch - data changed since the manifest was frozen")
    docs = list(iter_documents(path))
    by_type = Counter(str(s.label) for d in docs for s in d.spans)
    spans = sum(by_type.values())
    _check_totals(e.split, e.info, len(docs), spans)
    families = {f for d in docs for f in _families_of(d)}
    config = root / "configs" / f"data_{e.version}.yaml"
    generator = e.manifest.get("generator", {})
    entry = {
        "id": e.id,
        "version": e.version,
        "split": e.split,
        "access": "open",
        "documents": len(docs),
        "spans": spans,
        "spans_by_type": dict(sorted(by_type.items())),
        "families": len(families),
        "bundles": sum(1 for d in docs if len(_families_of(d)) > 1),
        "noise": dict(sorted(Counter(str(d.metadata.get("noise", "")) for d in docs).items())),
        "sha256": e.info["sha256"],
        "bytes": path.stat().st_size,
        "seed": e.manifest.get("config", {}).get("seed"),
        "generator": {
            k: generator[k] for k in ("commit", "dirty", "python", "faker") if k in generator
        },
        "regenerate": f"uv run privymed-generate --config configs/data_{e.version}.yaml"
        if config.is_file()
        else None,
    }
    return entry, docs


def _example(own: list[Document]) -> dict[str, Any] | None:
    example = next((d for d in own if d.metadata.get("noise") == "clean"), own[0] if own else None)
    if example is None:
        return None
    # Python str (code point) offsets; the frontend converts to UTF-16.
    spans = [[s.start, s.end, str(s.label)] for s in example.spans]
    return {"doc_id": example.doc_id, "text": example.text, "spans": spans}


def _family_rows(dataset: dict[str, Any], docs: list[Document]) -> list[dict[str, Any]]:
    single: dict[str, list[Document]] = defaultdict(list)
    in_bundles: Counter[str] = Counter()
    for doc in docs:
        fams = _families_of(doc)
        if len(fams) == 1:
            single[fams[0]].append(doc)
        else:
            in_bundles.update(set(fams))
    rows = []
    for family in sorted(set(single) | set(in_bundles)):
        own = sorted(single[family], key=lambda d: d.doc_id)
        doc_type = str(own[0].metadata.get("doc_type")) if own else None
        by_type = Counter(str(s.label) for d in own for s in d.spans)
        rows.append(
            {
                "id": family,
                "dataset": dataset["id"],
                "split": dataset["split"],
                "doc_type": doc_type,
                "entity_free": doc_type == "non_phi",
                "documents": len(own),
                "in_bundles": in_bundles[family],
                "spans_by_type": dict(sorted(by_type.items())),
                "example": _example(own),
            }
        )
    return rows


def build_catalog(root: Path) -> dict[str, Any]:
    """Build the catalog from the manifests under ``root``. Opens only open-split files."""
    opened, sealed = _split_entries(root)
    datasets = [_sealed_entry(e) for e in sealed]
    families: list[dict[str, Any]] = []
    for e in opened:
        entry, docs = _open_split(root, e)
        datasets.append(entry)
        families.extend(_family_rows(entry, docs))
    datasets.sort(key=lambda d: (_SPLIT_ORDER.get(d["split"], 9), d["id"]))
    families.sort(key=lambda f: (f["id"], f["dataset"]))
    return {"schema": SCHEMA_VERSION, "datasets": datasets, "families": families}


# ------------------------------------------------------------------ serving (API side)

_hash_lock = threading.Lock()
_hash_cache: dict[
    Path, tuple[int, int, str]
] = {}  # path -> (mtime_ns, size, sha256); one entry per file


def _current_sha(path: Path) -> str:
    stat = path.stat()
    with _hash_lock:
        cached = _hash_cache.get(path)
        if cached and cached[:2] == (stat.st_mtime_ns, stat.st_size):
            return cached[2]
        digest = sha256_file(path)
        _hash_cache[path] = (stat.st_mtime_ns, stat.st_size, digest)
        return digest


def _servable(root: Path) -> dict[str, Path]:
    """Open dataset ids whose file is present and still matches its manifest hash.

    Fails closed: unreadable or malformed manifests serve nothing. (A file swapped between
    this check and the response would be served unverified; the data directory is local.)
    """
    try:
        opened, _ = _split_entries(root)
    except (OSError, ValueError, KeyError) as exc:
        logger.warning("dataset downloads disabled: %s", type(exc).__name__)
        return {}
    out = {}
    for e in opened:
        path = _inside(root, str(e.info["path"]))
        if path is not None and path.is_file() and _current_sha(path) == e.info.get("sha256"):
            out[e.id] = path
    return out


def downloadable_file(root: Path, dataset_id: str) -> Path | None:
    """The file behind an open dataset id, or None if it is sealed, unknown, missing or changed."""
    return _servable(root).get(dataset_id)


def available_downloads(root: Path) -> list[str]:
    """Ids of open datasets whose file is present and still matches its manifest."""
    return sorted(_servable(root))


def write_catalog(catalog: dict[str, Any], out: Path) -> None:
    """Write ``catalog`` as JSON atomically: a temp file, then ``os.replace``."""
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f"{out.name}.tmp")
    try:
        tmp.write_text(
            json.dumps(catalog, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n"
        )
        os.replace(tmp, out)
    finally:
        tmp.unlink(missing_ok=True)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="privymed-catalog", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("build", help="write catalog.json from the frozen manifests")
    build.add_argument(
        "--root", type=Path, default=None, help="repository root (default: auto-detect)"
    )
    build.add_argument(
        "--out", type=Path, default=None, help=f"output file (default: {DEFAULT_OUT})"
    )
    args = parser.parse_args(argv)
    setup_logging("INFO")

    root = args.root or find_repo_root()
    catalog = build_catalog(root)
    out = args.out or root / DEFAULT_OUT
    write_catalog(catalog, out)
    counts = (len(catalog["datasets"]), len(catalog["families"]))
    logger.info("catalog: %d datasets, %d families -> %s", *counts, out)


if __name__ == "__main__":
    main()
