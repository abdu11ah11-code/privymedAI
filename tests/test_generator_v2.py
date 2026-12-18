"""Generator v2 (PKLI P2): v1 data unchanged, v2 families and slots, split hygiene."""

from __future__ import annotations

import json
import tempfile
from collections import Counter
from pathlib import Path

import pytest

from privymed.config import find_repo_root
from privymed.data_generation.dataset import (
    SPLITS,
    assign_splits,
    families_for,
    generate_split,
    load_data_config,
    sha256_file,
    split_v2_pools,
)
from privymed.data_generation.engine import generate_document
from privymed.data_generation.entities import EntityFactory
from privymed.data_generation.entities_v2 import POOL_NAMES, V2Pools
from privymed.data_generation.families import FAMILIES
from privymed.data_generation.families_v2 import FAMILIES_V2
from privymed.data_generation.noise import CLEAN
from privymed.io import write_documents
from privymed.schema import EntityType

ROOT = find_repo_root()


def test_v1_dev_split_is_byte_identical_to_its_manifest() -> None:
    """The v2 changes must not move a single v1 byte (v1 results stay reproducible)."""
    cfg = load_data_config(ROOT / "configs/data_v1.yaml")
    manifest = json.loads((ROOT / "data/manifests/v1.json").read_text(encoding="utf-8"))
    assignment, _ = assign_splits(FAMILIES, cfg.split_seed)
    members = [f for f in FAMILIES if assignment[f.family_id] == "dev"]
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "dev.jsonl"
        write_documents(path, list(generate_split("dev", members, cfg.sizes.dev, cfg)))
        assert sha256_file(path) == manifest["files"]["dev"]["sha256"]


@pytest.fixture(scope="module")
def v2_renders() -> dict[str, list[object]]:
    factory = EntityFactory(0, v2=V2Pools.full())
    return {
        f.family_id: [generate_document(f, factory, 0, i, noise=CLEAN) for i in range(20)]
        for f in FAMILIES_V2
    }


def test_every_v2_family_has_three_types_and_a_v2_type(v2_renders: dict) -> None:  # type: ignore[type-arg]
    v1 = set(list(EntityType)[:9])
    for fid, docs in v2_renders.items():
        labels = {s.label for d in docs for s in d.spans}
        assert len(labels) >= 3 and labels - v1, fid


def test_v2_covers_every_new_type(v2_renders: dict) -> None:  # type: ignore[type-arg]
    labels = {s.label for docs in v2_renders.values() for d in docs for s in d.spans}
    assert labels == set(EntityType)


def test_ages_and_lone_cities_are_entities_only_in_v2() -> None:
    family = next(f for f in FAMILIES if f.family_id == "opd_prose")
    v1 = [generate_document(family, EntityFactory(0), 0, i, noise=CLEAN) for i in range(30)]
    v2 = [
        generate_document(family, EntityFactory(0, v2=V2Pools.full()), 0, i, noise=CLEAN)
        for i in range(30)
    ]
    assert not {s.label for d in v1 for s in d.spans} & {EntityType.AGE, EntityType.LOCATION}
    labels = Counter(s.label for d in v2 for s in d.spans)
    assert labels[EntityType.AGE] and labels[EntityType.LOCATION]
    for d in v2:  # an AGE span is the number only
        assert all(d.span_text(s).isdigit() for s in d.spans if s.label is EntityType.AGE)
    assert [d.text for d in v1] == [d.text for d in v2]  # same text, more annotation


def test_v2_split_keeps_v1_family_splits_and_holds_out_v2_families() -> None:
    v1, _ = assign_splits(FAMILIES, 7)
    v2, _ = assign_splits(families_for("v2"), 7, "v2", 0.004)
    assert all(v2[f] == s for f, s in v1.items())
    by_type: dict[str, Counter[str]] = {}
    for f in FAMILIES_V2:
        by_type.setdefault(f.doc_type, Counter())[v2[f.family_id]] += 1
    for counts in by_type.values():
        assert counts["dev"] >= 1 and counts["test_id"] >= 1 and counts["train"] >= 1


def test_v2_pools_are_disjoint_across_splits() -> None:
    parts = split_v2_pools(7)
    for name in POOL_NAMES:
        seen: set[str] = set()
        for split in SPLITS:
            values = set(parts[split].lists[name])
            assert values and not values & seen, name
            seen |= values


def test_v2_slot_needs_the_v2_schema() -> None:
    with pytest.raises(ValueError, match="v2 schema"):
        generate_document(FAMILIES_V2[0], EntityFactory(0), 0, 0, noise=CLEAN)


def test_glued_ages_cover_the_whole_token() -> None:
    family = next(f for f in FAMILIES if f.family_id == "dis_terse")  # "{age}{sex_short}"
    factory = EntityFactory(0, v2=V2Pools.full())
    docs = [generate_document(family, factory, 0, i, noise=CLEAN) for i in range(20)]
    ages = [d.span_text(s) for d in docs for s in d.spans if s.label is EntityType.AGE]
    assert ages and all(a[-1] in "MF" and a[:-1].isdigit() for a in ages)
