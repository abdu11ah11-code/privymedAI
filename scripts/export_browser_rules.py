"""Write the v2 regex rules as JavaScript patterns for the in-browser demo.

Usage: uv run python scripts/export_browser_rules.py   (writes web/src/infer/rules_v2.json)

``detectors/regex_v2.py`` stays the only place where the rules are written. Python and
JavaScript differ in what ``\\d``, ``\\w``, ``\\s``, ``\\b``, ``$`` and case-insensitive matching
mean, so each pattern is parsed with Python's own parser and written out with those spelled
out. ``tests/test_browser_rules.py`` fails if the JSON is out of date.
"""

from __future__ import annotations

import json
import re
from functools import cache
from pathlib import Path
from typing import Any

from privymed.detectors.regex import Rule
from privymed.detectors.regex_v2 import RegexV2Detector

OUT = Path(__file__).resolve().parents[1] / "web/src/infer/rules_v2.json"

# Bodies of character classes with Python's str meaning (JavaScript "u" flag).
_CLASS = {
    "CATEGORY_DIGIT": r"\p{Nd}",
    "CATEGORY_WORD": r"\p{L}\p{N}_",
    "CATEGORY_SPACE": r"\t-\r\x1c-\x20\x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000",
}
_W = f"[{_CLASS['CATEGORY_WORD']}]"
_AT = {
    "AT_BOUNDARY": f"(?:(?<={_W})(?!{_W})|(?<!{_W})(?={_W}))",
    "AT_END": r"(?=\n?(?![\s\S]))",
    "AT_BEGINNING": r"(?<![\s\S])",
}


def _char(code: int) -> str:
    c = chr(code)
    if c.isascii() and c.isalnum():
        return c
    return rf"\u{{{code:x}}}"


@cache
def _same_ignoring_case(code: int) -> tuple[int, ...]:
    """Every character Python's re.IGNORECASE treats as equal to this one."""
    if not chr(code).isalpha():
        return (code,)
    pattern = re.compile(re.escape(chr(code)), re.IGNORECASE)
    return tuple(c for c in range(0x10000) if pattern.fullmatch(chr(c)))


def _codes(lo: int, hi: int, flags: int) -> str:
    body = _char(lo) if lo == hi else f"{_char(lo)}-{_char(hi)}"
    if flags & re.IGNORECASE:
        extra = {e for c in range(lo, hi + 1) for e in _same_ignoring_case(c)}
        body += "".join(_char(e) for e in sorted(extra) if not lo <= e <= hi)
    return body


def _set(items: Any, flags: int) -> str:
    negate, body = "", ""
    for op, arg in items:
        name = str(op)
        if name == "NEGATE":
            negate = "^"
        elif name == "LITERAL":
            body += _codes(arg, arg, flags)
        elif name == "RANGE":
            body += _codes(arg[0], arg[1], flags)
        elif name == "CATEGORY":
            body += _CLASS[str(arg)]
        else:
            raise ValueError(f"unsupported in a class: {name}")
    return f"[{negate}{body}]"


def _js(tree: Any, flags: int) -> str:
    out = []
    for op, arg in tree:
        name = str(op)
        if name == "LITERAL":
            body = _codes(arg, arg, flags)
            single = not flags & re.IGNORECASE or len(_same_ignoring_case(arg)) == 1
            out.append(body if single else f"[{body}]")
        elif name == "NOT_LITERAL":
            out.append(f"[^{_codes(arg, arg, flags)}]")
        elif name == "IN":
            out.append(_set(arg, flags))
        elif name == "AT":
            out.append(_AT[str(arg)])
        elif name == "BRANCH":
            out.append("(?:" + "|".join(_js(b, flags) for b in arg[1]) + ")")
        elif name == "SUBPATTERN":
            group, add, remove, body = arg
            inner = _js(body, (flags | add) & ~remove)
            out.append(f"({inner})" if group is not None else f"(?:{inner})")
        elif name in ("MAX_REPEAT", "MIN_REPEAT"):
            lo, hi, body = arg
            top = "" if str(hi) == "MAXREPEAT" else str(hi)
            lazy = "?" if name == "MIN_REPEAT" else ""
            out.append(f"(?:{_js(body, flags)}){{{lo},{top}}}{lazy}")
        elif name in ("ASSERT", "ASSERT_NOT"):
            direction, body = arg
            sign = "=" if name == "ASSERT" else "!"
            out.append(f"(?{'<' if direction < 0 else ''}{sign}{_js(body, flags)})")
        elif name == "GROUPREF":
            out.append(rf"(?:\{arg})")
        else:
            raise ValueError(f"unsupported: {name}")
    return "".join(out)


def to_js(rule: Rule) -> dict[str, Any]:
    pattern = rule.pattern
    tree = re._parser.parse(pattern.pattern, pattern.flags)  # type: ignore[attr-defined]
    group = pattern.groupindex[rule.group] if isinstance(rule.group, str) else rule.group
    source = _js(tree, tree.state.flags)
    return {"label": rule.label.value, "group": group, "pattern": source}


def render() -> str:
    data = {
        "generated_by": "scripts/export_browser_rules.py from detectors/regex_v2.py; do not edit",
        "priority": {t.value: p for t, p in RegexV2Detector.priority.items()},
        "rules": [to_js(r) for r in RegexV2Detector.rules],
    }
    return json.dumps(data, indent=1) + "\n"


if __name__ == "__main__":
    OUT.write_text(render(), encoding="utf-8", newline="\n")
    print(f"{len(RegexV2Detector.rules)} rules, {OUT.stat().st_size} bytes")
