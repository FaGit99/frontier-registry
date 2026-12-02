#!/usr/bin/env python3
"""Validate all registry records.

Checks:
  1. every file matches schema/record.schema.json
  2. file name == <id>.json and the file sits in the folder for its type
  3. ids are unique
  4. references resolve (answers -> question, supports -> question/answer, evidence_ids -> evidence)
  5. newly added question records start as "proposed" (only maintainers advance status)
  6. warns on near-duplicate question texts

Usage:
  python tools/validate.py                      # check everything
  python tools/validate.py --added a.json b.json  # also enforce rule 5 on these files
Exit code 0 = OK, 1 = errors.
"""
import argparse
import json
import re
import sys
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = ROOT / "schema" / "record.schema.json"
RECORDS = ROOT / "records"
FOLDER_FOR_TYPE = {"question": "questions", "answer": "answers", "evidence": "evidence"}
DUPLICATE_THRESHOLD = 0.85


def tokens(text: str) -> set:
    return set(re.findall(r"[a-z0-9]+", text.lower())) - {"the", "a", "an", "of", "in", "for", "and", "to", "or", "does", "do", "is", "are", "how", "can", "what", "which"}


def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--added", nargs="*", default=[], help="files added in this pull request")
    args = ap.parse_args()

    validator = Draft202012Validator(json.loads(SCHEMA.read_text()), format_checker=FormatChecker())
    errors, warnings = [], []
    records = {}

    for path in sorted(RECORDS.rglob("*.json")):
        rel = path.relative_to(ROOT)
        try:
            rec = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"{rel}: invalid JSON ({exc})")
            continue
        for err in sorted(validator.iter_errors(rec), key=lambda e: list(e.path)):
            where = "/".join(str(p) for p in err.path) or "(record)"
            errors.append(f"{rel}: {where}: {err.message}")
        rid = rec.get("id")
        if not isinstance(rid, str):
            continue
        if path.stem != rid:
            errors.append(f"{rel}: file name must be {rid}.json")
        expected = FOLDER_FOR_TYPE.get(rec.get("type"))
        if expected and path.parent.name != expected:
            errors.append(f"{rel}: a {rec['type']} record belongs in records/{expected}/")
        if rid in records:
            errors.append(f"{rel}: duplicate id {rid} (also in {records[rid][0]})")
        else:
            records[rid] = (rel, rec)

    # references
    for rid, (rel, rec) in records.items():
        target = rec.get("answers")
        if target and (target not in records or records[target][1].get("type") != "question"):
            errors.append(f"{rel}: 'answers' points to unknown question {target}")
        target = rec.get("supports")
        if target and target not in records:
            errors.append(f"{rel}: 'supports' points to unknown record {target}")
        for eid in rec.get("evidence_ids", []):
            if eid not in records or records[eid][1].get("type") != "evidence":
                errors.append(f"{rel}: evidence_ids contains unknown evidence {eid}")

    # new questions must start as proposed
    added = {Path(p).resolve() for p in args.added}
    for rid, (rel, rec) in records.items():
        if (ROOT / rel).resolve() in added and rec.get("type") == "question" and rec.get("status") != "proposed":
            errors.append(f"{rel}: new questions must have status 'proposed'; maintainers change status after review")

    # near duplicates
    qs = [(rid, tokens(rec.get("question", ""))) for rid, (_, rec) in records.items() if rec.get("type") == "question"]
    for i in range(len(qs)):
        for j in range(i + 1, len(qs)):
            score = jaccard(qs[i][1], qs[j][1])
            if score >= DUPLICATE_THRESHOLD:
                warnings.append(f"possible duplicate questions: {qs[i][0]} and {qs[j][0]} (similarity {score:.2f})")

    for w in warnings:
        print(f"WARNING: {w}")
    for e in errors:
        print(f"ERROR: {e}")
    counts = {t: sum(1 for _, r in records.values() if r.get("type") == t) for t in FOLDER_FOR_TYPE}
    print(f"\n{len(records)} records checked ({counts['question']} questions, {counts['answer']} answers, "
          f"{counts['evidence']} evidence): {len(errors)} errors, {len(warnings)} warnings")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
