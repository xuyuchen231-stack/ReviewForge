"""Check known PDF and quantitative-claim regressions without a provider."""
import argparse
from collections import Counter
from decimal import Decimal, InvalidOperation
import json
import math
from pathlib import Path
import re


def inspect_pdf(pdf, figures, heading, max_heading_top, allowed_fonts):
    """Check a specified title-page profile and fonts in standalone figure PDFs."""
    import fitz

    if not heading.strip() or not math.isfinite(max_heading_top) or max_heading_top <= 0:
        raise ValueError("A heading and a positive finite page-position limit are required.")
    if not figures or not allowed_fonts:
        raise ValueError("Supply figure PDFs and the font names for this edition.")
    normalize = lambda value: "".join(value.split())
    issues = []
    with fitz.open(pdf) as document:
        lines = [line for block in document[0].get_text("dict", flags=fitz.TEXTFLAGS_TEXT)["blocks"]
                 for line in block.get("lines", [])] if document.page_count else []
        tops = [line["bbox"][1] for line in lines
                if normalize("".join(span["text"] for span in line["spans"])) == normalize(heading)]
    if len(tops) != 1:
        issues.append(f"{pdf}: expected one {heading!r} heading on page 1.")
    elif tops[0] > max_heading_top:
        issues.append(f"{pdf}: {heading!r} starts at {tops[0]:.1f} pt; limit {max_heading_top:g} pt.")

    for figure in figures:
        with fitz.open(figure) as document:
            fonts = {re.sub(r"^[A-Z]{6}\+", "", entry[3])
                     for page in document for entry in page.get_fonts()}
        if not fonts:
            issues.append(f"{figure}: no PDF font resources; inspect raster or outlined labels.")
        elif unexpected := fonts.difference(allowed_fonts):
            issues.append(f"{figure}: unexpected fonts: {', '.join(sorted(unexpected))}.")
    return issues


def compare_scores(expected, reported):
    """Compare verified source rows with manuscript rows keyed by their context."""
    fields = ("source", "state", "metric", "unit", "window")

    def rows(records):
        for row in records:
            context = tuple(row[field].strip() for field in fields)
            value = Decimal(str(row["value"]))
            if not all(context) or not value.is_finite():
                raise ValueError("Score rows require complete context and a finite value.")
            yield context, value

    reference, candidate = Counter(rows(expected)), Counter(rows(reported))
    reference_contexts = Counter(context for context, _ in reference.elements())
    if not reference or any(count > 1 for count in reference_contexts.values()):
        raise ValueError("Reference scores must contain unique, nonempty contexts.")
    conflicts = {context for context, _ in (reference - candidate) | (candidate - reference)}
    return ["Score mismatch: " + " | ".join(context) for context in sorted(conflicts)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="check", required=True)
    pdf = commands.add_parser("pdf", help="Check first-page positioning and standalone figure fonts.")
    pdf.add_argument("manuscript", type=Path)
    pdf.add_argument("--figure", type=Path, action="append", required=True)
    pdf.add_argument("--heading", required=True)
    pdf.add_argument("--max-heading-top", type=float, required=True, help="Points from top of page.")
    pdf.add_argument("--font", action="append", required=True, help="Exact PDF font name; repeat for variants.")
    scores = commands.add_parser("scores", help="Compare structured source and manuscript score rows.")
    scores.add_argument("expected", type=Path)
    scores.add_argument("reported", type=Path)
    args = parser.parse_args()
    try:
        if args.check == "pdf":
            issues = inspect_pdf(args.manuscript, args.figure, args.heading, args.max_heading_top, args.font)
        else:
            issues = compare_scores(*(json.loads(path.read_text(encoding="utf-8-sig"), parse_float=Decimal)
                                      for path in (args.expected, args.reported)))
    except (ImportError, InvalidOperation, OSError, ValueError, KeyError, AttributeError, TypeError) as exc:
        parser.error(str(exc))
    print(json.dumps({"status": "FAIL" if issues else "PASS", "issues": issues}, ensure_ascii=False))
    return int(bool(issues))


if __name__ == "__main__":
    raise SystemExit(main())
