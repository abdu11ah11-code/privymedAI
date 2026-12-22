"""Column actions given on the batch command line."""

from __future__ import annotations

import pytest

from privymed.batch_columns import parse_action


@pytest.mark.parametrize("action", ["text", "keep", "cell:PATIENT", "cell:PHONE"])
def test_valid_actions_pass_through(action: str) -> None:
    assert parse_action(action) == action


@pytest.mark.parametrize("action", ["drop", "cell:", "cell:patient", "cell:NOT_A_TYPE", ""])
def test_invalid_actions_exit_with_a_hint(action: str) -> None:
    with pytest.raises(SystemExit, match="unknown column action"):
        parse_action(action)
