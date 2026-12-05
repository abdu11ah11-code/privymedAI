"""Synthetic dataset catalog (plan 003, Part B).

The catalog is built only from frozen manifests and the *open* splits (train, dev). Sealed
splits (test-ID, test-OOD drafts) contribute their manifest totals and hash and nothing else:
their files are never opened and their family names never appear (CLAUDE.md rule 3).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from privymed import catalog
from privymed.data_generation.dataset import sha256_file
from privymed.io import write_documents
from privymed.schema import Document, EntityType, Span

REPO = Path(__file__).resolve().parents[1]


def _doc(
    doc_id: str,
    family: str,
    doc_type: str,
    text: str,
    spans: list[tuple[str, str]],
    noise: str = "clean",
) -> Document:
    out = []
    for surface, label in spans:
        start = text.index(surface)
        out.append(Span(start=start, end=start + len(surface), label=EntityType(label)))
    meta = {
        "family": family,
        "doc_type": doc_type,
        "index": 0,
        "global_seed": 42,
        "noise": noise,
        "split": "x",
    }
    return Document(doc_id=doc_id, text=text, spans=tuple(out), metadata=meta)


TRAIN = [
    _doc(
        "t1",
        "ref_letter",
        "referral",
        "Dear Dr. Ali Raza, please see Sana Khan.",
        [("Ali Raza", "STAFF"), ("Sana Khan", "PATIENT")],
        noise="light",
    ),
    _doc(
        "t2",
        "ref_letter",
        "referral",
        "Dear Dr. Omar Butt, please see Hina Ali.",
        [("Omar Butt", "STAFF"), ("Hina Ali", "PATIENT")],
    ),
    _doc("t3", "edu_leaflet", "non_phi", "Drink water and rest.", []),
    _doc(
        "t4",
        "ref_letter+edu_leaflet",
        "bundle",
        "Dear Dr. Zia Khan.\n\nRest well.",
        [("Zia Khan", "STAFF")],
    ),
]
DEV = [
    _doc(
        "d1",
        "appt_sms",
        "appointment",
        "Reminder: visit on 12/03/2026, call 0300-1234567.",
        [("12/03/2026", "DATE"), ("0300-1234567", "PHONE")],
    ),
]


def _write_fixture(root: Path, *, test_file_exists: bool = False) -> None:
    v1 = root / "data" / "synthetic" / "v1"
    v1.mkdir(parents=True)
    write_documents(v1 / "train.jsonl", TRAIN)
    write_documents(v1 / "dev.jsonl", DEV)
    if test_file_exists:
        (v1 / "test_id.jsonl").write_text("SEALED-CONTENT\n", encoding="utf-8")

    def info(split: str, docs: list[Document], families: list[str]) -> dict[str, object]:
        by_type: dict[str, int] = {}
        for d in docs:
            for s in d.spans:
                by_type[str(s.label)] = by_type.get(str(s.label), 0) + 1
        return {
            "path": f"data/synthetic/v1/{split}.jsonl",
            "sha256": sha256_file(v1 / f"{split}.jsonl"),
            "documents": len(docs),
            "spans": sum(len(d.spans) for d in docs),
            "spans_by_type": dict(sorted(by_type.items())),
            "families": families,
        }

    manifests = root / "data" / "manifests"
    manifests.mkdir(parents=True)
    manifest = {
        "version": "v1",
        "config": {"version": "v1", "seed": 42},
        "generator": {"commit": "abc1234", "dirty": False, "python": "3.12.10", "faker": "40.63.0"},
        "files": {
            "train": info("train", TRAIN, ["edu_leaflet", "ref_letter"]),
            "dev": info("dev", DEV, ["appt_sms"]),
            "test_id": {
                "path": "data/synthetic/v1/test_id.jsonl",
                "sha256": "f" * 64,
                "documents": 7,
                "spans": 70,
                "spans_by_type": {"DATE": 70},
                "families": ["secret_test_family"],
            },
        },
    }
    (manifests / "v1.json").write_text(json.dumps(manifest), encoding="utf-8")
    ood = {
        "version": "ood_v1_draft",
        "files": {"ood_draft": {"path": "data/synthetic/ood_v1/draft.jsonl", "sha256": "e" * 64}},
    }
    (manifests / "ood_v1_draft.json").write_text(json.dumps(ood), encoding="utf-8")
    (root / "configs").mkdir()
    (root / "configs" / "data_v1.yaml").write_text("version: v1\n", encoding="utf-8")


@pytest.fixture
def root(tmp_path: Path) -> Path:
    _write_fixture(tmp_path)
    return tmp_path


def _dataset(cat: dict[str, Any], dataset_id: str) -> dict[str, Any]:
    return next(d for d in cat["datasets"] if d["id"] == dataset_id)


def test_open_split_totals_come_from_the_documents(root: Path) -> None:
    cat = catalog.build_catalog(root)
    train = _dataset(cat, "v1-train")
    assert train["access"] == "open"
    assert train["documents"] == 4
    assert train["spans"] == 5
    assert train["spans_by_type"] == {"PATIENT": 2, "STAFF": 3}
    assert train["families"] == 2
    assert train["bundles"] == 1
    assert train["noise"] == {"clean": 3, "light": 1}
    assert train["sha256"] == sha256_file(root / "data/synthetic/v1/train.jsonl")
    assert train["bytes"] == (root / "data/synthetic/v1/train.jsonl").stat().st_size
    assert train["regenerate"] == "uv run privymed-generate --config configs/data_v1.yaml"
    assert train["generator"]["commit"] == "abc1234"


def test_sealed_splits_expose_only_manifest_totals_and_hash(root: Path) -> None:
    cat = catalog.build_catalog(root)
    test_id = _dataset(cat, "v1-test_id")
    assert test_id["access"] == "sealed"
    assert test_id["documents"] == 7 and test_id["spans"] == 70 and test_id["families"] == 1
    assert test_id["sha256"] == "f" * 64
    for absent in ("bytes", "spans_by_type", "noise", "path", "bundles"):
        assert absent not in test_id
    ood = _dataset(cat, "ood_v1_draft-ood_draft")
    assert ood["access"] == "in_review"
    assert ood["documents"] is None
    assert "secret_test_family" not in json.dumps(cat)
    assert {f["split"] for f in cat["families"]} == {"train", "dev"}


def test_sealed_files_are_never_opened(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write_fixture(tmp_path, test_file_exists=True)
    opened: list[str] = []
    real_open = Path.open

    def spy(self: Path, *args: Any, **kwargs: Any) -> Any:
        opened.append(self.name)
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", spy)
    cat = catalog.build_catalog(tmp_path)
    assert "SEALED-CONTENT" not in json.dumps(cat)
    assert "test_id.jsonl" not in opened
    assert "draft.jsonl" not in opened


def test_family_rows_describe_single_family_documents(root: Path) -> None:
    fams = {f["id"]: f for f in catalog.build_catalog(root)["families"]}
    assert sorted(fams) == ["appt_sms", "edu_leaflet", "ref_letter"]
    ref = fams["ref_letter"]
    assert ref["dataset"] == "v1-train" and ref["doc_type"] == "referral"
    assert ref["documents"] == 2 and ref["in_bundles"] == 1
    assert ref["spans_by_type"] == {"PATIENT": 2, "STAFF": 2}
    assert ref["entity_free"] is False
    assert fams["edu_leaflet"]["entity_free"] is True
    assert fams["edu_leaflet"]["spans_by_type"] == {}
    # The example is the first clean single-family document, with code-point spans.
    example = ref["example"]
    assert example["doc_id"] == "t2"
    for start, end, label in example["spans"]:
        assert example["text"][start:end] in {"Omar Butt", "Hina Ali"}
        assert label in {"STAFF", "PATIENT"}


def test_hash_mismatch_is_refused(root: Path) -> None:
    with (root / "data/synthetic/v1/dev.jsonl").open("a", encoding="utf-8") as fh:
        fh.write("\n")
    with pytest.raises(ValueError, match="hash mismatch"):
        catalog.build_catalog(root)


def test_manifest_totals_must_agree_with_documents(root: Path) -> None:
    path = root / "data/manifests/v1.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["files"]["dev"]["spans"] = 999
    path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="dev: manifest says 999 spans"):
        catalog.build_catalog(root)


def test_build_is_deterministic_and_written_atomically(root: Path) -> None:
    out = root / "catalog.json"
    catalog.main(["build", "--root", str(root), "--out", str(out)])
    first = out.read_bytes()
    catalog.main(["build", "--root", str(root), "--out", str(out)])
    assert out.read_bytes() == first
    assert first.endswith(b"\n")
    assert not list(root.glob("catalog.json.*"))  # no temporary file left behind


def test_downloadable_file_only_resolves_open_splits(root: Path) -> None:
    assert catalog.downloadable_file(root, "v1-dev") == root / "data/synthetic/v1/dev.jsonl"
    for blocked in ("v1-test_id", "ood_v1_draft-ood_draft", "../v1-dev", "v1-nope", "v9-dev"):
        assert catalog.downloadable_file(root, blocked) is None


def test_a_sealed_file_is_refused_even_when_present_and_intact(tmp_path: Path) -> None:
    _write_fixture(tmp_path, test_file_exists=True)
    path = tmp_path / "data/manifests/v1.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["files"]["test_id"]["sha256"] = sha256_file(
        tmp_path / "data/synthetic/v1/test_id.jsonl"
    )
    path.write_text(json.dumps(manifest), encoding="utf-8")
    assert catalog.downloadable_file(tmp_path, "v1-test_id") is None
    assert "v1-test_id" not in catalog.available_downloads(tmp_path)


def test_downloadable_file_refuses_a_changed_file(root: Path) -> None:
    (root / "data/synthetic/v1/dev.jsonl").write_text("changed\n", encoding="utf-8")
    assert catalog.downloadable_file(root, "v1-dev") is None


@pytest.fixture
def client(root: Path, monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    from fastapi.testclient import TestClient

    from privymed.api import app as api
    from privymed.api import catalog_routes

    monkeypatch.setenv("PRIVYMED_WARMUP", "0")
    monkeypatch.setattr(catalog_routes, "data_root", lambda: root)
    with TestClient(api.app, raise_server_exceptions=False) as c:
        yield c


def test_download_serves_open_splits_byte_for_byte(client, root: Path) -> None:  # type: ignore[no-untyped-def]
    r = client.get("/api/datasets/v1-dev/download")
    assert r.status_code == 200
    assert r.content == (root / "data/synthetic/v1/dev.jsonl").read_bytes()
    assert 'filename="privymed-v1-dev.jsonl"' in r.headers["content-disposition"]
    assert r.headers["x-content-type-options"] == "nosniff"  # PrivacyGuard still applies


@pytest.mark.parametrize(
    ("dataset_id", "status"),
    [
        ("v1-test_id", 404),
        ("ood_v1_draft-ood_draft", 404),
        ("v1-unknown", 404),
        ("v1-dev.jsonl", 422),
    ],
)
def test_download_refuses_sealed_and_unknown_ids(client, dataset_id: str, status: int) -> None:  # type: ignore[no-untyped-def]
    r = client.get(f"/api/datasets/{dataset_id}/download")
    assert r.status_code == status
    assert "SEALED" not in r.text


def test_availability_lists_only_intact_open_splits(client, root: Path) -> None:  # type: ignore[no-untyped-def]
    assert client.get("/api/datasets/available").json() == {"downloadable": ["v1-dev", "v1-train"]}
    (root / "data/synthetic/v1/train.jsonl").unlink()
    assert client.get("/api/datasets/available").json() == {"downloadable": ["v1-dev"]}


def test_download_refuses_a_file_that_no_longer_matches_the_manifest(client, root: Path) -> None:  # type: ignore[no-untyped-def]
    (root / "data/synthetic/v1/train.jsonl").write_text("tampered\n", encoding="utf-8")
    assert client.get("/api/datasets/v1-train/download").status_code == 404


def _edit_manifest(root: Path, name: str, change: Any) -> None:
    path = root / "data/manifests" / name
    manifest = json.loads(path.read_text(encoding="utf-8"))
    change(manifest)
    path.write_text(json.dumps(manifest), encoding="utf-8")


def test_a_non_release_manifest_is_never_opened_even_for_train(root: Path) -> None:
    """Review P003B-H2: openness is an allowlist (v + digits), not a 'draft' substring."""
    review = {
        "version": "ood_v1_review",
        "files": {
            "train": {
                "path": "data/synthetic/v1/train.jsonl",
                "sha256": sha256_file(root / "data/synthetic/v1/train.jsonl"),
            }
        },
    }
    (root / "data/manifests/zz_review.json").write_text(json.dumps(review), encoding="utf-8")
    cat = catalog.build_catalog(root)
    entry = _dataset(cat, "ood_v1_review-train")
    assert entry["access"] == "in_review" and "bytes" not in entry
    assert catalog.downloadable_file(root, "ood_v1_review-train") is None


def test_an_open_entry_pointing_at_a_sealed_file_is_sealed(tmp_path: Path) -> None:
    """Review P003B-H2: a manifest cannot route train/dev to the test file."""
    _write_fixture(tmp_path, test_file_exists=True)
    test_file = tmp_path / "data/synthetic/v1/test_id.jsonl"

    def point_dev_at_test(m: dict[str, Any]) -> None:
        m["files"]["dev"]["path"] = "data/synthetic/v1/x/../test_id.jsonl"
        m["files"]["dev"]["sha256"] = m["files"]["test_id"]["sha256"] = sha256_file(test_file)

    _edit_manifest(tmp_path, "v1.json", point_dev_at_test)
    cat = catalog.build_catalog(tmp_path)
    assert _dataset(cat, "v1-dev")["access"] == "sealed"
    assert "SEALED-CONTENT" not in json.dumps(cat)
    assert catalog.downloadable_file(tmp_path, "v1-dev") is None


def test_an_open_path_outside_data_is_never_opened(root: Path) -> None:
    outside = root / "dev.jsonl"
    outside.write_bytes((root / "data/synthetic/v1/dev.jsonl").read_bytes())
    _edit_manifest(root, "v1.json", lambda m: m["files"]["dev"].update(path="data/../dev.jsonl"))
    assert _dataset(catalog.build_catalog(root), "v1-dev")["access"] == "sealed"
    assert catalog.downloadable_file(root, "v1-dev") is None


def test_examples_come_from_open_documents(root: Path) -> None:
    open_ids = {d.doc_id for d in TRAIN + DEV}
    for fam in catalog.build_catalog(root)["families"]:
        assert fam["example"] is None or fam["example"]["doc_id"] in open_ids


def test_a_malformed_manifest_fails_closed(client, root: Path) -> None:  # type: ignore[no-untyped-def]
    """Review P003B-M2: the API serves nothing rather than answering 500."""
    (root / "data/manifests/broken.json").write_text("{not json", encoding="utf-8")
    assert client.get("/api/datasets/available").json() == {"downloadable": []}
    assert client.get("/api/datasets/v1-dev/download").status_code == 404
    (root / "data/manifests/broken.json").write_text('{"note": "not a manifest"}', encoding="utf-8")
    with pytest.raises(ValueError, match="not a dataset manifest"):
        catalog.build_catalog(root)


def test_the_hash_cache_rehashes_a_changed_file_and_does_not_grow(root: Path) -> None:
    catalog._hash_cache.clear()
    assert catalog.downloadable_file(root, "v1-dev") is not None
    dev = root / "data/synthetic/v1/dev.jsonl"
    dev.write_text(dev.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    assert catalog.downloadable_file(root, "v1-dev") is None
    assert len([p for p in catalog._hash_cache if p.name == "dev.jsonl"]) == 1


def test_downloads_need_a_session_when_login_is_required(
    client: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PRIVYMED_REQUIRE_LOGIN", "1")
    assert client.get("/api/datasets/available").json() == {"downloadable": []}
    assert client.get("/api/datasets/v1-dev/download").status_code == 401


def test_a_deployment_without_a_repository_serves_nothing(
    client: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review P003B-H1: no repo root (installed wheel) must not break the API."""
    from privymed.api import catalog_routes

    monkeypatch.setattr(catalog_routes, "data_root", lambda: None)
    assert client.get("/api/datasets/available").json() == {"downloadable": []}
    assert client.get("/api/datasets/v1-dev/download").status_code == 404


def test_a_failed_write_leaves_no_temporary_file(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = root / "catalog.json"

    def boom(*_args: Any) -> None:
        raise OSError("disk full")

    monkeypatch.setattr("privymed.catalog.os.replace", boom)
    with pytest.raises(OSError):
        catalog.write_catalog({"schema": 1}, out)
    assert not out.exists() and not list(root.glob("catalog.json.*"))


def test_catalog_pages_contain_no_hard_coded_numbers() -> None:
    """Every number on the catalog pages must come from catalog.json (CLAUDE.md rule 1)."""
    import re

    source = (REPO / "web" / "src" / "Datasets.tsx").read_text(encoding="utf-8")
    code = "\n".join(
        line for line in source.splitlines() if not line.lstrip().startswith(("//", "import"))
    )
    # Icon sizes such as size={16} are presentation, not data.
    code = re.sub(r"size=\{\d+\}", "", code)
    assert re.findall(r"(?<![\w.#-])\d{2,}(?![\w])", code) == []


CATALOG_JSON = REPO / "web" / "src" / "static" / "catalog.json"


@pytest.mark.skipif(
    not (REPO / "data/manifests/v1.json").is_file()
    or not (REPO / "data/synthetic/v1/train.jsonl").is_file(),
    reason="generated data not present (git-ignored); regenerate with privymed-generate",
)
def test_committed_catalog_matches_the_data() -> None:
    assert json.loads(CATALOG_JSON.read_text(encoding="utf-8")) == catalog.build_catalog(REPO)


def test_frozen_ood_release_is_sealed_not_in_review(root: Path) -> None:
    frozen = {
        "version": "ood_v1",
        "files": {"test_ood": {"path": "data/synthetic/ood_v1/test_ood.jsonl",
                               "sha256": "e" * 64, "docs": 3}},
    }  # fmt: skip
    (root / "data/manifests/ood_v1.json").write_text(json.dumps(frozen), encoding="utf-8")
    entry = _dataset(catalog.build_catalog(root), "ood_v1-test_ood")
    assert entry["access"] == "sealed" and entry["documents"] == 3
    assert catalog.downloadable_file(root, "ood_v1-test_ood") is None
