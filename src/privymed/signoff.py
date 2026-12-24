"""``privymed-signoff``: a person checks a finished job, then signs for it (launch plan 3.3).

Usage::

    uv run --no-sync privymed-signoff review --output out.csv --reviewer "A. Reviewer"
    uv run --no-sync privymed-signoff verify --output out.csv --certificate out.csv.certificate.json

``--output`` is a file made by ``privymed-batch`` or a folder made by ``privymed-docs``.

1. ``review`` draws a random sample of the redacted records and opens a page on this computer.
   For each record the reviewer says whether anything identifying is still visible. The
   original text is not needed: what was missed is visible in the output.
2. The reviewer signs. The certificate names the output by its SHA-256, and holds the model
   version, settings, counts, sample, findings, reviewer and time.
3. The acceptance limit (``--accept``, default 0 records with a finding) is fixed when the review
   starts. Above it, the certificate says NOT APPROVED.
4. **Invented values and shifted dates cannot be checked by looking:** a missed name looks like an
   invented one. For those jobs run the same input once more in label mode and pass it as
   ``--check-copy``. The reviewer reads that copy; its settings and counts must match the job.
5. ``verify`` tells whether a file is exactly the one that was signed for.

Answers are saved after each record in ``<output>.review.json``, without any record text, so a
review can stop and continue. A sample cannot show that nothing was missed: the certificate gives
the share of records that could still hold something (95% upper limit). It is a record of a check,
not a digital signature and not a legal or regulatory certificate.

Research prototype for synthetic text.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import secrets
import threading
from collections import Counter
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

from privymed.documents import extract, kind_of
from privymed.release import RELEASE
from privymed.schema import EntityType

VERSION = 1
SAMPLE = 100
LABELS = [t.value for t in EntityType]
STATEMENT = (
    "I looked at every sampled record and marked each one in which something that could "
    "identify a person was still visible."
)
LIMITS = [
    "Only the sampled records were read by a person.",
    "This records a check. It is not a digital signature and not a legal or regulatory "
    "certificate, and it does not state that the data are anonymous.",
    "PrivyMed is a research prototype for synthetic text.",
]
Record = list[tuple[str, str]]  # (field name, value)


# ------------------------------------------------------------------ the output
def digest(output: Path) -> str:
    """SHA-256 of a file; of a folder, over the sorted names and SHA-256 of its documents."""
    if output.is_dir():
        lines = [f"{p.name} {digest(p)}\n" for p in _documents(output)]
        return hashlib.sha256("".join(lines).encode()).hexdigest()
    with output.open("rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def _documents(folder: Path) -> list[Path]:
    return sorted(p for p in folder.iterdir() if p.is_file() and kind_of(p.name))


def beside(output: Path, suffix: str) -> Path:
    """The file ``<output name>.<suffix>`` next to the output."""
    return output.with_name(f"{output.name}.{suffix}")


def job_report(output: Path) -> dict[str, Any]:
    """The job's ``report.json``; stops if the output is missing, unfinished or not PrivyMed's."""
    if not output.exists():
        raise SystemExit("--output does not exist")
    if beside(output, "checkpoint.json").exists():
        raise SystemExit("the job is not finished: run it again with --resume first")
    path = output / "report.json" if output.is_dir() else beside(output, "report.json")
    if not path.is_file():
        raise SystemExit("the job's report.json is missing: only finished PrivyMed jobs are signed")
    return dict(json.loads(path.read_text(encoding="utf-8")))


def records(output: Path) -> Iterator[Record]:
    """Every record of the output, in order, as (field, value) pairs without empty values."""
    if output.is_dir():
        for p in _documents(output):
            yield [(p.name, extract(p.read_bytes(), kind_of(p.name) or "").text)]
        return
    suffix = output.suffix.lower()
    if suffix == ".csv":
        with output.open(encoding="utf-8-sig", newline="") as fh:
            reader = csv.reader(fh)
            yield from _table(reader)
    elif suffix == ".xlsx":
        from privymed.batch import XlsxFormat

        yield from _table(XlsxFormat._rows(output))
    else:
        with output.open(encoding="utf-8-sig") as fh:
            for line in fh:
                if line.strip():
                    yield [(k, _text(v)) for k, v in json.loads(line).items() if _text(v).strip()]


def _table(rows: Iterator[list[Any]]) -> Iterator[Record]:
    names = [str(n) for n in next(rows, [])]
    for row in rows:
        named = [*names, *("(no column name)" for _ in range(len(row) - len(names)))]
        yield [(n, _text(v)) for n, v in zip(named, row, strict=False) if _text(v).strip()]


def _text(value: Any) -> str:
    if value is None:
        return ""
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def needs_copy(report: dict[str, Any]) -> bool:
    """True when the job invented values or shifted dates, so a labelled copy must be read."""
    return report.get("mode") == "surrogate" or bool(report.get("dates_shifted", "dates" in report))


def check_copy(report: dict[str, Any], copy: dict[str, Any]) -> None:
    """The copy must come from the same detection on the same input, with visible labels."""
    if needs_copy(copy):
        raise SystemExit("--check-copy must be a job without invented values or shifted dates")

    def same(r: dict[str, Any]) -> list[Any]:
        counts = {k: v for k, v in r.get("replacements_by_label", {}).items() if k != "ID"}
        keys = ("system", "model_version", "types_left_visible", "by_status")
        size = r.get("records", r.get("documents"))
        return [size, counts, *(r.get(k) for k in keys)]  # ID also counts the patient column

    if same(report) != same(copy):
        raise SystemExit(
            "--check-copy does not match the job: run the same input with the same system, "
            "column policy and --also-redact, in label mode"
        )


# ------------------------------------------------------------------ the review
class Review:
    """The sample and the answers. The file on disk holds record numbers and types, no text."""

    def __init__(
        self,
        output: Path,
        reviewer: str,
        sample: int = SAMPLE,
        accept: int = 0,
        copy: Path | None = None,
    ) -> None:
        self.output = output
        self.report = job_report(output)
        self.path = beside(output, "review.json")
        self.certificate = beside(output, "certificate.json")
        self.sha256 = digest(output)
        if copy is not None:
            check_copy(self.report, job_report(copy))
        elif needs_copy(self.report):
            raise SystemExit(
                "this job used invented values or shifted dates, and a missed value looks like an "
                "invented one: run the same input in label mode and pass it as --check-copy"
            )
        self.shown = copy or output
        self.copy_sha256 = digest(copy) if copy else None
        self._lock = threading.Lock()
        reviewer = " ".join(reviewer.split())
        if not 2 <= len(reviewer) <= 80:
            raise SystemExit("--reviewer needs the reviewer's name")
        if self.path.is_file():
            self.state = json.loads(self.path.read_text(encoding="utf-8"))
            if self.state["output_sha256"] != self.sha256:
                raise SystemExit(
                    f"the output changed since this review began: delete {self.path.name} "
                    "to start a new review"
                )
            if self.state["copy_sha256"] != self.copy_sha256:
                raise SystemExit("this review was started with another --check-copy")
            if self.state["reviewer"] != reviewer:
                raise SystemExit("this review was started by another reviewer")
            if self.state["accept"] != accept:
                raise SystemExit("--accept was fixed when the review began and cannot change")
        else:
            if sample < 1 or accept < 0:
                raise SystemExit("--sample must be at least 1 and --accept at least 0")
            total = sum(1 for _ in records(self.shown))
            if not total:
                raise SystemExit("the output has no records")
            chosen = secrets.SystemRandom().sample(range(total), min(sample, total))
            self.state = {
                "version": VERSION, "output_sha256": self.sha256, "copy_sha256": self.copy_sha256,
                "reviewer": reviewer, "records": total, "accept": accept,
                "sample": sorted(chosen), "answers": {},
                "started": _now(),
            }  # fmt: skip
            self._save(self.state)
        wanted = set(self.state["sample"])
        self.texts = {i: r for i, r in enumerate(records(self.shown)) if i in wanted}

    def _save(self, state: dict[str, Any]) -> None:
        _write(self.path, json.dumps(state, indent=1) + "\n")
        self.state = state

    @property
    def signed(self) -> bool:
        """Whether this output already has a certificate."""
        return self.certificate.exists()

    def answer(self, index: int, found: Sequence[str]) -> None:
        """``found``: the types still visible in this record; empty means nothing was."""
        if index not in self.texts:
            raise KeyError(index)
        if not all(f in LABELS for f in found):
            raise ValueError("unknown type")
        with self._lock:
            if self.signed:
                raise ValueError("already signed")
            answers = {**self.state["answers"], str(index): sorted(set(found))}
            self._save({**self.state, "answers": answers})

    def sign(self) -> dict[str, Any]:
        """Write the certificate (JSON and Markdown) once every sampled record is answered.

        Raises ValueError if it is already signed, answers are missing or the output changed.
        """
        with self._lock:
            if self.signed:
                raise ValueError("already signed")
            answers = self.state["answers"]
            if len(answers) < len(self.state["sample"]):
                raise ValueError("some records are not checked yet")
            if digest(self.output) != self.sha256 or (
                self.copy_sha256 and digest(self.shown) != self.copy_sha256
            ):
                raise ValueError("the output changed during the review")
            flagged = [a for a in answers.values() if a]
            cert = self._certificate(len(flagged), Counter(t for a in flagged for t in a))
            _write(self.certificate.with_suffix(".md"), to_markdown(cert))
            _write(self.certificate, json.dumps(cert, indent=2) + "\n")
            return cert

    def _certificate(self, flagged: int, types: Counter[str]) -> dict[str, Any]:
        job = self.report
        settings = (
            "system", "model_version", "mode", "types_left_visible", "column_policy",
            "patient_field", "records_without_patient", "dates", "date_order", "by_status",
            "images_not_read", "replacements_by_label",
        )  # fmt: skip
        checked, total = len(self.state["sample"]), self.state["records"]
        return {
            "certificate": secrets.token_hex(8),
            "decision": "APPROVED" if flagged <= self.state["accept"] else "NOT APPROVED",
            "signed": _now(),
            "reviewer": self.state["reviewer"],
            "statement": STATEMENT,
            "output": {
                "kind": "folder" if self.output.is_dir() else self.output.suffix.lstrip("."),
                "sha256": self.sha256,
                "records": total,
            },
            "check": {
                "labelled_copy_sha256": self.copy_sha256,
                "records_checked": checked,
                "records_with_something_visible": flagged,
                "accepted_at_most": self.state["accept"],
                "types_visible": dict(sorted(types.items())),
                "share_of_records_95_upper_limit": upper_limit(flagged, checked, total),
            },
            "privymed_release": RELEASE,
            "job": {k: job[k] for k in settings if k in job},
            "limits": LIMITS,
        }


def upper_limit(flagged: int, checked: int, total: int) -> float:
    """One-sided 95% upper limit for the share of records with something visible.

    Clopper-Pearson; exact when every record was checked. Slightly high for a sample that is a
    large part of the job, which is the careful direction."""
    if checked == total:
        return round(flagged / total, 4)
    if flagged == checked:
        return 1.0
    from scipy.stats import beta

    return round(float(beta.ppf(0.95, flagged + 1, checked - flagged)), 4)


def to_markdown(cert: dict[str, Any]) -> str:
    """The certificate as a Markdown page: a facts table, the statement and the limits."""
    out, check, job = cert["output"], cert["check"], cert["job"]
    visible = ", ".join(job.get("types_left_visible", [])) or "none"
    found = ", ".join(f"{k} in {v}" for k, v in check["types_visible"].items()) or "nothing"
    replaced = ", ".join(f"{k} {v:,}" for k, v in job.get("replacements_by_label", {}).items())
    rows = [
        ("Decision", f"**{cert['decision']}**"),
        ("Reviewer", cert["reviewer"].replace("|", "\\|")),
        ("Signed (UTC)", cert["signed"]),
        ("Output SHA-256", f"`{out['sha256']}`"),
        ("Records in the output", f"{out['records']:,}"),
        ("Records checked, drawn at random", f"{check['records_checked']:,}"),
        ("Checked on", f"a labelled copy, SHA-256 `{check['labelled_copy_sha256']}`"
         if check["labelled_copy_sha256"] else "the output itself"),
        ("Records with something still visible",
         f"{check['records_with_something_visible']} (limit set before the review: "
         f"{check['accepted_at_most']})"),
        ("What was visible (records)", found),
        ("Share of all records that may hold something",
         f"up to {100 * check['share_of_records_95_upper_limit']:.1f}% (95% upper limit)"),
        ("Detection", f"{job.get('system')}, model version {job.get('model_version')}, "
         f"PrivyMed {cert['privymed_release']}"),
        ("Mode", str(job.get("mode"))),
        ("Types left visible on purpose", visible),
        ("Replaced", replaced or "nothing"),
    ]  # fmt: skip
    table = "\n".join(f"| {k} | {v} |" for k, v in rows)
    limits = "\n".join(f"- {line}" for line in cert["limits"])
    return (
        f"# Release certificate {cert['certificate']}\n\n| | |\n|---|---|\n{table}\n\n"
        f'The reviewer stated: "{cert["statement"]}"\n\n## Limits\n\n{limits}\n'
    )


def verify(output: Path, certificate: Path) -> bool:
    """True if ``output`` has exactly the SHA-256 named in the certificate."""
    cert = json.loads(certificate.read_text(encoding="utf-8"))
    return bool(cert["output"]["sha256"] == digest(output))


def _now() -> str:
    return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")


def _write(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


# ------------------------------------------------------------------ the page
def create_app(review: Review) -> Any:
    """The local review page and its JSON API, answering only for 127.0.0.1 and localhost."""
    from fastapi import FastAPI, HTTPException
    from fastapi.responses import FileResponse, JSONResponse
    from starlette.middleware.trustedhost import TrustedHostMiddleware

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    # Another website must not be able to read the records through a rebound DNS name.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    no_store = {"Cache-Control": "no-store"}

    @app.get("/")
    def index() -> Any:
        page = Path(__file__).parent / "signoff_ui.html"
        return FileResponse(page, media_type="text/html", headers=no_store)

    @app.get("/api/state")
    def state() -> Any:
        s = review.state
        report = review.report
        body = {
            "reviewer": s["reviewer"], "records": s["records"], "sample": s["sample"],
            "accept": s["accept"], "answers": s["answers"], "labels": LABELS,
            "statement": STATEMENT, "signed": review.signed,
            "left_visible": report.get("types_left_visible", []),
        }  # fmt: skip
        return JSONResponse(body, headers=no_store)

    @app.get("/api/record/{index}")
    def record(index: int) -> Any:
        if index not in review.texts:
            raise HTTPException(404, "not in the sample")
        return JSONResponse(review.texts[index], headers=no_store)

    # JSON bodies only: a form on another website cannot send one without a CORS check.
    @app.post("/api/record/{index}")
    def answer(index: int, body: dict[str, list[str]]) -> dict[str, Any]:
        try:
            review.answer(index, body["found"])
        except (KeyError, ValueError):
            raise HTTPException(422, "not saved") from None
        return {"answers": review.state["answers"]}

    @app.post("/api/sign")
    def sign(body: dict[str, bool]) -> dict[str, Any]:
        if body.get("agree") is not True:
            raise HTTPException(422, "confirm the statement first")
        try:
            return review.sign()
        except ValueError as exc:  # fixed messages
            raise HTTPException(409, str(exc)) from None

    return app


def parser() -> argparse.ArgumentParser:
    """Command-line options of ``privymed-signoff review`` and ``verify``."""
    p = argparse.ArgumentParser(description="Check a sample of a finished job and sign for it.")
    sub = p.add_subparsers(dest="command", required=True)
    r = sub.add_parser("review", help="check a random sample, then sign")
    r.add_argument("--output", required=True, help="the job's output file or folder")
    r.add_argument("--reviewer", required=True, help="name written on the certificate")
    r.add_argument("--sample", type=int, default=SAMPLE, help=f"records to check ({SAMPLE})")
    r.add_argument(
        "--accept", type=int, default=0, help="most records with a finding you will accept (0)"
    )
    r.add_argument("--check-copy", help="the same job in label mode (invented values, dates)")
    r.add_argument("--port", type=int, default=8020)
    v = sub.add_parser("verify", help="is this exactly the output that was signed for?")
    v.add_argument("--output", required=True)
    v.add_argument("--certificate", required=True)
    return p


def main(argv: Sequence[str] | None = None) -> None:
    """Entry point: verify a signed output, or serve the review page on this computer."""
    args = parser().parse_args(argv)
    output = Path(args.output)
    if args.command == "verify":
        if not output.exists():
            raise SystemExit("--output does not exist")
        if not verify(output, Path(args.certificate)):
            raise SystemExit("NOT the output that was signed for: it differs from the certificate")
        cert = json.loads(Path(args.certificate).read_text(encoding="utf-8"))
        print(f"This is the output that was signed for. Decision then: {cert['decision']}.")
        return
    copy = Path(args.check_copy) if args.check_copy else None
    review = Review(output, args.reviewer, args.sample, args.accept, copy)
    if review.signed:
        raise SystemExit("this output already has a certificate")
    import uvicorn

    print(f"Open http://127.0.0.1:{args.port}/  (Ctrl+C to stop; every answer is saved)")
    uvicorn.run(create_app(review), host="127.0.0.1", port=args.port, access_log=False,
                log_level="warning")  # fmt: skip


if __name__ == "__main__":
    main()
