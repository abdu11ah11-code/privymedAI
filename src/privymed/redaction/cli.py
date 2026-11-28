"""``privymed-redact``: detect with any PrivyMed system, then redact (Milestone 7).

Usage::

    uv run privymed-redact --system regex --mode label --input note.txt
    uv run privymed-redact --system hybrid --mode surrogate --input note.txt --output out.txt
    Get-Content note.txt | uv run privymed-redact --system regex      # stdin -> stdout

Only counts are logged (stderr); the input text and detected values are never logged.
For synthetic or demo text only: this is a research prototype, not a certified tool.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from privymed.evaluation.runner import SYSTEMS, _parse_params
from privymed.logging_utils import get_logger, setup_logging
from privymed.redaction.engine import Mode, Redactor

log = get_logger(__name__)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Detect and redact PII in a text file.")
    parser.add_argument("--system", default="regex", choices=sorted(SYSTEMS))
    parser.add_argument("--mode", default=Mode.LABEL.value, choices=[m.value for m in Mode])
    parser.add_argument("--indexed", action="store_true", help="label mode: [PATIENT_1] ...")
    parser.add_argument("--seed", type=int, help="surrogate mode: fixed seed (default: random)")
    parser.add_argument("--input", default="-", help="UTF-8 text file, or - for stdin")
    parser.add_argument("--output", default="-", help="output file, or - for stdout")
    parser.add_argument("--param", action="append", default=[], help="detector param key=value")
    args = parser.parse_args(argv)
    setup_logging("INFO")

    text = sys.stdin.read() if args.input == "-" else Path(args.input).read_text(encoding="utf-8")
    detector = SYSTEMS[args.system](**_parse_params(args.param))
    spans = detector.detect(text)
    result = Redactor(args.mode, indexed=args.indexed, seed=args.seed).redact(text, spans)
    log.info("redacted with %s: %s", args.system, result.summary())  # counts only

    if args.output == "-":
        sys.stdout.buffer.write(result.text.encode("utf-8"))  # mask "█" on any console code page
        sys.stdout.flush()
    else:
        Path(args.output).write_text(result.text, encoding="utf-8", newline="")


if __name__ == "__main__":
    main()
