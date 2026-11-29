"""Redaction sanity check on dev gold spans (Milestone 7). No model needed.

Usage: uv run python scripts/redaction_check.py

For every dev document and every mode, redact with the *gold* spans and check:
* the engine contract (text outside spans unchanged, spans replaced) — same check as the
  property tests, on realistic documents;
* residual values: any gold value of >= 4 characters still found anywhere in the output
  as a whole word (case-insensitive). With gold spans this should be 0 in every mode; a
  non-zero count means a surrogate re-created a real value or a value also occurs
  unannotated;
* residual words: a distinctive word (3+ letters, not a title or generic place word) of a
  real name, hospital or address inside any replacement text (month and label names
  excluded);
* surrogate fallbacks (spans where no safe surrogate existed and a label was used).

Isolates the redaction step from detection errors: end-to-end leak with a detector is
detection leak (docs/EVALUATION.md) plus whatever this check finds. Writes counts only
(no text) to reports/analysis/redaction_dev.json. Dev only.
"""

from __future__ import annotations

import json
import re
import time
from collections import Counter

from privymed.config import find_repo_root
from privymed.io import read_documents
from privymed.redaction import Mode, Redactor
from privymed.redaction.surrogates import GENERIC_PLACE_WORDS, MONTHS, TITLES
from privymed.schema import EntityType

MIN_VALUE_LEN = 4
WORD = re.compile(r"[^\W\d_]{3,}")
WORD_LABELS = {"PATIENT", "STAFF", "HOSPITAL", "ADDRESS"}
# Month names and label names are excluded: word-names such as "May", "June" or "Date"
# (ambiguous-name hard cases) legitimately reappear as a shifted month or in "[DATE_1]".
GENERIC = (
    GENERIC_PLACE_WORDS
    | TITLES
    | {m.casefold() for m in MONTHS}
    | {m[:3].casefold() for m in MONTHS}
    | {t.value.casefold() for t in EntityType}
)


def main() -> None:
    root = find_repo_root()
    docs = read_documents(root / "data/synthetic/v1/dev.jsonl")
    report: dict[str, object] = {"split": "dev", "documents": len(docs)}
    for mode, options in (
        (Mode.MASK, {}),
        (Mode.LABEL, {"indexed": True}),
        (Mode.SURROGATE, {}),
    ):
        methods: Counter[str] = Counter()
        fallbacks: Counter[str] = Counter()
        residual: Counter[str] = Counter()
        residual_words: Counter[str] = Counter()
        contract_failures = 0
        elapsed = 0.0
        for i, doc in enumerate(docs):
            seed = i if mode is Mode.SURROGATE else None  # reproducible report
            t0 = time.perf_counter()
            result = Redactor(mode, seed=seed, **options).redact(doc.text, doc.spans)  # type: ignore[arg-type]
            elapsed += time.perf_counter() - t0
            methods.update(r.method for r in result.replacements)
            fallbacks.update(
                r.label.value for r in result.replacements if r.method == "label_fallback"
            )
            if not _contract_holds(doc.text, result):
                contract_failures += 1
            low = result.text.casefold()
            for s in doc.spans:
                value = doc.text[s.start : s.end]
                if len(value) >= MIN_VALUE_LEN and re.search(
                    rf"(?<!\w){re.escape(value.casefold())}(?!\w)", low
                ):
                    residual[s.label.value] += 1
            # Word level (review M7-I2): a distinctive word of a real name/hospital/address
            # inside any *replacement* text (gaps may legitimately repeat words).
            new_words = {
                w.casefold()
                for r in result.replacements
                for w in WORD.findall(result.text[r.new_start : r.new_end])
            }
            for s in doc.spans:
                if s.label.value in WORD_LABELS:
                    for w in WORD.findall(doc.text[s.start : s.end]):
                        if w.casefold() in new_words and w.casefold() not in GENERIC:
                            residual_words[s.label.value] += 1
        ms = elapsed * 1000 / len(docs)  # redaction only (single run, order of magnitude)
        report[mode.value] = {
            "replacements": sum(methods.values()),
            "by_method": dict(methods),
            "fallbacks_by_label": dict(fallbacks),
            "residual_values_by_label": dict(residual),
            "residual_words_by_label": dict(residual_words),
            "contract_failures": contract_failures,
            "ms_per_doc": round(ms, 3),
        }
        print(
            f"{mode.value:<10} replaced {sum(methods.values()):>5}  fallbacks {dict(fallbacks)}  "
            f"residual {dict(residual)} words {dict(residual_words)}  "
            f"failures {contract_failures}  {ms:.2f} ms/doc"
        )
    out = root / "reports/analysis/redaction_dev.json"
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"report: {out.relative_to(root).as_posix()}")


def _contract_holds(text: str, result) -> bool:  # type: ignore[no-untyped-def]
    prev = prev_new = 0
    for r in result.replacements:
        if result.text[prev_new : r.new_start] != text[prev : r.start]:
            return False
        if (
            result.mode is not Mode.MASK
            and result.text[r.new_start : r.new_end] == text[r.start : r.end]
        ):
            return False
        prev, prev_new = r.end, r.new_end
    return bool(result.text[prev_new:] == text[prev:])


if __name__ == "__main__":
    main()
