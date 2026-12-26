"""``privymed-docs``: redact a folder of Word, PDF and text files (launch plan 3.5).

Usage::

    uv run --no-sync privymed-docs --input notes/ --output redacted/ --index private/index.csv

* Each input becomes a **new** text or Word file (``--to``) built from the redacted text;
  layout, images and file properties are not carried over (``privymed.documents``).
* **File names are treated as identifiers** ("Ayesha Khan discharge.pdf"): outputs are called
  ``0001.txt``, ``0002.txt`` and so on, in random order. ``--index`` writes the list that links
  numbers to the original names; it holds real names, so it must be outside the output folder.
* A file that cannot be read is reported and skipped; a scanned page is reported, not read.
* ``--patients list.csv`` (columns ``file,patient``) keeps a patient's files consistent, with
  ``--mode surrogate`` or ``--shift-dates``, as ``privymed-batch --patient-field`` does.
* ``report.json`` holds counts and output numbers only: no names, no text.

Research prototype for synthetic text; not a certified de-identification tool.
"""

from __future__ import annotations

import argparse
import csv
import json
import secrets
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from privymed import batch
from privymed.documents import MAX_FILE_BYTES, DocumentError, extract, kind_of, write_docx
from privymed.logging_utils import get_logger, setup_logging
from privymed.redaction.patient import patient_number, patient_secret
from privymed.redaction.pseudonym import KEY_ENV, load_key

log = get_logger(__name__)


def find_files(source: Path) -> tuple[list[Path], int]:
    """(readable files, how many files of other types were left out)."""
    if source.is_file():
        files = [source]
    elif source.is_dir():
        files = [p for p in sorted(source.rglob("*")) if p.is_file() and not p.is_symlink()]
    else:
        raise SystemExit("--input is not a file or a folder")
    files = [p for p in files if not p.name.startswith(("~$", "."))]  # Word's lock files
    usable = [p for p in files if kind_of(p.name)]
    return usable, len(files) - len(usable)


def read_patients(path: Path) -> dict[str, str]:
    """File name (or path inside the input folder) -> patient number."""
    with path.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        if not {"file", "patient"} <= set(reader.fieldnames or ()):
            raise SystemExit("--patients needs a CSV with the columns file and patient")
        out: dict[str, str] = {}
        for row in reader:
            name, number = (row["file"] or "").replace("\\", "/"), patient_number(row["patient"])
            if out.setdefault(name, number) != number:
                raise SystemExit("--patients gives one file two different patients")
    return out


def run(args: argparse.Namespace) -> dict[str, Any]:
    """Redact every readable file into a numbered new file and return the report.

    The report holds counts, statuses and output numbers only: no names, no text.
    """
    batch.check_patient_options(args)
    src, dst = Path(args.input).resolve(), Path(args.output).resolve()
    root = src if src.is_dir() else src.parent
    if dst == src or (src.is_dir() and dst.is_relative_to(src)):
        raise SystemExit("--output must be outside the input folder")
    if dst.exists() and (not dst.is_dir() or any(dst.iterdir())):
        raise SystemExit("--output must be a new or empty folder")
    index = Path(args.index).resolve() if args.index else None
    if index and index.is_relative_to(dst):
        raise SystemExit("--index holds the original file names: put it outside the output folder")
    if index and index.exists():
        raise SystemExit("--index exists already: choose another file")
    files, other = find_files(src)
    if not files:
        raise SystemExit("no .docx, .pdf or .txt files found")
    batch.check_model(args.system)
    visible = batch.visible_types(args.also_redact)
    key = load_key(args.key_file) if args.mode == "pseudonym" or args.patients else None
    patients = read_patients(Path(args.patients)) if args.patients else {}
    names = [p.relative_to(root).as_posix() for p in files]
    if patients and not any(n in patients or Path(n).name in patients for n in names):
        raise SystemExit("--patients names none of the input files")

    # Numbers in name order would tell something about the names.
    order = list(range(len(files)))
    secrets.SystemRandom().shuffle(order)
    batch.init_worker(
        batch.WorkerConfig(
            args.system,
            args.mode,
            args.indexed,
            None,
            args.threads,
            args.batch,
            args.device,
            key,
            None,
            visible,
            args.shift_dates,
            {"auto": None, "dmy": True, "mdy": False}[args.date_order],
        )
    )
    dst.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = []
    totals: Counter[str] = Counter()
    links: list[tuple[str, str]] = []
    for n, i in enumerate(order, 1):
        path, name, number = files[i], names[i], f"{n:04d}"
        links.append((number, name))
        row: dict[str, Any] = {"document": number, "kind": kind_of(name)}
        rows.append(row)
        try:
            if path.stat().st_size > MAX_FILE_BYTES:  # before reading it into memory
                raise DocumentError(f"the file is larger than {MAX_FILE_BYTES // 1024**2} MB")
            doc = extract(path.read_bytes(), kind_of(name) or "")
        except (DocumentError, OSError) as exc:
            reason = str(exc) if isinstance(exc, DocumentError) else "the file cannot be opened"
            row |= {"status": "not read", "reason": reason}
            continue
        row |= {"characters": len(doc.text), "images_not_read": doc.images}
        if doc.kind == "pdf":
            row |= {"pages": doc.pages, "pages_without_text": doc.pages_without_text}
        if not doc.text.strip():
            row["status"] = "no text found (a scan?)"
            continue
        secret = None
        if patients:
            assert key is not None
            who = patients.get(name, patients.get(Path(name).name, ""))
            secret = patient_secret(key, who)
            row["patient_known"] = secret is not None
        done = batch.redact_texts([(doc.text, secret)])[0]
        out = dst / f"{number}.{args.to}"
        out.write_bytes(write_docx(done.text) if args.to == "docx" else done.text.encode("utf-8"))
        totals.update(done.counts)
        row |= {
            "status": "partly read" if doc.pages_without_text else "redacted",
            "replacements": sum(done.counts.values()),
        }
        log.info("document %s of %d done", number, len(files))

    if index:
        index.parent.mkdir(parents=True, exist_ok=True)
        with index.open("x", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["document", "file"])
            w.writerows(links)
    report = {
        "documents": len(rows),
        "by_status": dict(Counter(r["status"] for r in rows)),
        "files_of_other_types_skipped": other,
        "images_not_read": sum(r.get("images_not_read", 0) for r in rows),
        "replacements_by_label": dict(sorted(totals.items())),
        "system": args.system,
        "model_version": batch.SYSTEMS[args.system][1],
        "types_left_visible": sorted(t.value for t in visible),
        "mode": args.mode,
        "dates_shifted": bool(args.patients) or args.mode == "surrogate",
        "output": args.to,
        "per_document": rows,
    }
    (dst / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def parser() -> argparse.ArgumentParser:
    """Command-line options of ``privymed-docs``."""
    p = argparse.ArgumentParser(description="Redact a folder of Word, PDF and text files.")
    p.add_argument("--input", required=True, help="a folder (with its subfolders) or one file")
    p.add_argument("--output", required=True, help="a new folder")
    p.add_argument("--to", default="txt", choices=["txt", "docx"], help="type of the new files")
    p.add_argument("--index", help="write the list of original names here (keep it private)")
    p.add_argument("--system", default="hybrid", choices=sorted(batch.SYSTEMS))
    p.add_argument("--mode", default="label", choices=["label", "mask", "surrogate", "pseudonym"])
    p.add_argument("--also-redact", help="AGE, OCCUPATION, EMPLOYER: left visible by default")
    p.add_argument("--indexed", action="store_true", help="[PATIENT_1], [PATIENT_2] per document")
    p.add_argument("--key-file", help=f"key file (default: ${KEY_ENV})")
    p.add_argument("--patients", help="CSV with the columns file,patient")
    p.add_argument("--shift-dates", action="store_true", help="needs --patients")
    p.add_argument("--date-order", default="auto", choices=["auto", "dmy", "mdy"])
    p.add_argument("--device", default="cpu", choices=["cpu", "cuda"])
    p.add_argument("--threads", type=int)
    p.add_argument("--batch", type=int, default=8)
    return p


def main(argv: Sequence[str] | None = None) -> None:
    """Entry point for ``privymed-docs``: run the job and print its summary."""
    args = parser().parse_args(argv)
    args.patient_field, args.seed = args.patients, None  # names used by the shared checks
    setup_logging("INFO")
    report = run(args)
    print(json.dumps({k: v for k, v in report.items() if k != "per_document"}, indent=2))
    if report["by_status"].keys() - {"redacted"} or report["images_not_read"]:
        print("Some content was not read: see report.json before you use these files.")


if __name__ == "__main__":
    main()
