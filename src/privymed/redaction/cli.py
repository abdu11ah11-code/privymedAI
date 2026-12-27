"""``privymed-redact``: detect with any PrivyMed system, then redact (Milestone 7).

Usage::

    uv run privymed-redact --system regex --mode label --input note.txt
    uv run privymed-redact --system hybrid --mode surrogate --input note.txt --output out.txt
    uv run privymed-redact --system regex < note.txt                 # stdin -> stdout

Input must be UTF-8 (a BOM is kept as a character). Line endings are preserved exactly.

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
    """Run ``privymed-redact``: detect with ``--system``, redact, write ``--output``."""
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

    # Bytes in, bytes out, decoded as UTF-8 with no newline translation: text-mode reads
    # turn CRLF into LF (breaking byte-for-byte output) and Windows stdin defaults to
    # cp1252, which garbles non-ASCII names (review M7-C2, C3).
    raw = sys.stdin.buffer.read() if args.input == "-" else Path(args.input).read_bytes()
    text = raw.decode("utf-8")
    detector = SYSTEMS[args.system](**_parse_params(args.param))
    spans = detector.detect(text)
    result = Redactor(args.mode, indexed=args.indexed, seed=args.seed).redact(text, spans)
    log.info("redacted with %s: %s", args.system, result.summary())  # counts only

    if args.output == "-":
        sys.stdout.buffer.write(result.text.encode("utf-8"))  # mask "█" on any console code page
        sys.stdout.flush()
    else:
        Path(args.output).write_bytes(result.text.encode("utf-8"))


if __name__ == "__main__":
    main()
