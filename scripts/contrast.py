"""WCAG 2.x contrast ratios for the design-system colour pairs (docs/DESIGN.md, plan 003).

Usage: uv run python scripts/contrast.py

Prints each foreground/background pair used for text and exits with status 1 if any pair is
below 4.5:1 (WCAG AA for normal-size text). Keep PAIRS in sync with web/src/styles.css.
"""

from __future__ import annotations

import sys

AA_NORMAL_TEXT = 4.5

PAIRS: list[tuple[str, str, str]] = [
    ("light: sidebar text", "#c7d2e3", "#0f2744"),
    ("light: sidebar active text", "#ffffff", "#1c3d6b"),
    ("light: sidebar group label", "#8fa3c0", "#0f2744"),
    ("light: accent on surface", "#1d4f91", "#ffffff"),
    ("light: text on accent (primary button)", "#ffffff", "#1d4f91"),
    ("light: accent on background", "#1d4f91", "#f4f6fa"),
    ("light: accent on accent-soft", "#1d4f91", "#e8eef8"),
    ("light: text-2 on surface", "#44516a", "#ffffff"),
    ("light: text-3 on surface", "#5d6b82", "#ffffff"),
    ("light: text-3 on background", "#5d6b82", "#f4f6fa"),
    ("light: warning badge", "#93370d", "#fef4e6"),
    ("light: success badge", "#067647", "#e7f6ee"),
    ("light: danger badge", "#b42318", "#fdecea"),
    ("light: info badge", "#1d4ed8", "#e8efff"),
    ("light: text-3 on table header (surface-3)", "#5d6b82", "#f7f9fc"),
    ("light: disabled button text", "#4d5a70", "#e4e9f0"),
    ("light: sidebar text on active item", "#c7d2e3", "#1c3d6b"),
    ("light: notice bar text", "#c7d2e3", "#0f2744"),
    ("dark: accent on surface", "#8ab4f8", "#141a22"),
    ("dark: accent on accent-soft (selected choice)", "#8ab4f8", "#172a45"),
    ("dark: text on selected choice", "#e6eaf0", "#172a45"),
    ("dark: sidebar group label", "#8b96a5", "#0b1220"),
    ("dark: disabled button text", "#8b96a5", "#222b37"),
    ("dark: text-3 on surface", "#8b96a5", "#141a22"),
    ("dark: text on accent (primary button)", "#0b1a33", "#8ab4f8"),
    ("dark: sidebar text", "#b4bdc9", "#0b1220"),
]


def _channel(value: float) -> float:
    return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4


def luminance(hex_colour: str) -> float:
    h = hex_colour.lstrip("#")
    r, g, b = (_channel(int(h[i : i + 2], 16) / 255) for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(fg: str, bg: str) -> float:
    a, b = luminance(fg), luminance(bg)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def main() -> int:
    failing = 0
    for name, fg, bg in PAIRS:
        ratio = contrast(fg, bg)
        ok = ratio >= AA_NORMAL_TEXT
        failing += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {ratio:5.2f}  {fg} on {bg}  {name}")
    return 1 if failing else 0


if __name__ == "__main__":
    sys.exit(main())
