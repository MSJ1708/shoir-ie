"""Write docs/enterprise/ARABIC_REVIEW_TERMS.csv: the names a qualified Arabic reviewer is asked to translate.

One row for each row of MODULE_REGISTRY_AND_ENTITLEMENT_MATRIX.csv. The first four columns come from the registry and
are rewritten. The last three belong to the reviewer: ``--write`` keeps whatever is in them for an id that is still in
the registry, so a returned sheet is never overwritten.

    python scripts/build_arabic_review_terms.py --check   # exit 1 when the sheet and the registry disagree
    python scripts/build_arabic_review_terms.py --write
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "docs" / "enterprise" / "MODULE_REGISTRY_AND_ENTITLEMENT_MATRIX.csv"
SHEET = ROOT / "docs" / "enterprise" / "ARABIC_REVIEW_TERMS.csv"
FROM_REGISTRY = ("id", "kind", "english_name", "category")
FROM_REVIEWER = ("arabic_term", "reviewer_comment", "reviewer_decision")
COLUMNS = FROM_REGISTRY + FROM_REVIEWER


def read(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def expected(registry: list[dict[str, str]], sheet: list[dict[str, str]]) -> list[dict[str, str]]:
    """The sheet as it should be: the registry's columns, and the reviewer's own text where an id is already there."""
    kept = {row["id"]: row for row in sheet}
    rows = []
    for row in registry:
        own = kept.get(row["id"], {})
        rows.append({"id": row["id"], "kind": row["kind"], "english_name": row["name"], "category": row["category"],
                     **{column: own.get(column, "") for column in FROM_REVIEWER}})
    return rows


def problems(registry: list[dict[str, str]], sheet: list[dict[str, str]]) -> list[str]:
    found = []
    want = expected(registry, sheet)
    if [row["id"] for row in sheet] != [row["id"] for row in want]:
        found.append("the ids of the sheet are not the ids of the registry, in the same order")
    for have, wanted in zip(sheet, want):
        for column in FROM_REGISTRY:
            if have.get(column) != wanted[column]:
                found.append(f"{wanted['id']}: {column} is {have.get(column)!r}, the registry says {wanted[column]!r}")
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args(argv)
    registry = read(REGISTRY)
    sheet = read(SHEET) if SHEET.exists() else []
    if args.write:
        rows = expected(registry, sheet)
        with SHEET.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=COLUMNS, lineterminator="\r\n")
            writer.writeheader()
            writer.writerows(rows)
        print(f"{len(rows)} rows written to {SHEET.relative_to(ROOT)}")
        return 0
    found = problems(registry, sheet)
    print(f"{len(sheet)} rows; {len(found)} problem(s)")
    for line in found[:20]:
        print("  " + line)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
