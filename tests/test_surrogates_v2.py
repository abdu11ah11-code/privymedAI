"""Surrogates for the v2 types: right kind of value or a label, never a street address."""

from __future__ import annotations

import re

import pytest

from privymed.data_generation import pools
from privymed.redaction import Redactor, SurrogateGenerator
from privymed.schema import EntityType, Span

E = EntityType


@pytest.mark.parametrize("seed", range(20))
@pytest.mark.parametrize(
    ("label", "value"),
    [
        (E.GOV_ID, "AB1234567"),
        (E.FINANCIAL, "PK36 SCBL 0000 0011 2345 6702"),
        (E.VEHICLE, "LEA-19-4821"),
        (E.DEVICE_ID, "SN-88231-X"),
    ],
)
def test_number_types_keep_their_layout(label: EntityType, value: str, seed: int) -> None:
    out = SurrogateGenerator(seed, avoid=[(label, value)]).surrogate(label, value)
    assert out is not None and out != value

    def shape(s: str) -> str:
        return re.sub(r"[a-z]", "a", re.sub(r"[A-Z]", "A", re.sub(r"\d", "9", s)))

    assert shape(out) == shape(value)


@pytest.mark.parametrize("seed", range(20))
def test_place_becomes_another_city(seed: int) -> None:
    out = SurrogateGenerator(seed, avoid=[(E.LOCATION, "Lahore")]).surrogate(E.LOCATION, "Lahore")
    assert out in {c[0] for c in pools.PK_CITIES} - {"Lahore"}


@pytest.mark.parametrize("label", [E.AGE, E.WEB, E.OCCUPATION, E.EMPLOYER, E.GROUP])
def test_other_v2_types_become_a_label(label: EntityType) -> None:
    text = "value"
    result = Redactor("surrogate", seed=1).redact(text, [Span(start=0, end=5, label=label)])
    assert result.text == f"[{label.value}]"
