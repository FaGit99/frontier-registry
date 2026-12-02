#!/usr/bin/env python3
"""Validate all registry records.

Checks:
  1. every file matches schema/record.schema.json
  2. file name == <id>.json and the file sits in the folder for its type
  3. ids are unique
  4. references resolve to a record of the right type:
       answers      -> question
       supports     -> question or answer
       evidence_ids -> evidence
  5. evidence links are consistent. `supports` on the evidence record is the single
     source of truth; an answer's `evidence_ids` must list exactly the evidence records
     whose `supports` points to that answer.
  6. newly added question records start as "proposed" (only maintainers advance status)
  7. review history is consistent:
       - review dates are in order and not before the record was created
       - status changes form a chain starting at "proposed", and only questions have them
       - a question's current status equals the last status change ("proposed" if there is none)
       - a question that is closed, partially-closed or already-answered has at least one review
         by someone other than its contributor, and at least one answer with linked evidence
       - every reviewer is listed in the MAINTAINERS file
  8. verifications (schema 0.4) are consistent:
       - verification dates are in order and not before the record was created
       - an automated (AI-generated) question may leave status "proposed" only after a person
         has added a "confirmed" or "corrected" verification
       - a record whose latest verification is "rejected" is reported as a warning for maintainers
  9. warns on near-duplicate question texts (word overlap only; see CONTRIBUTING.md)

Usage:
  python tools/validate.py                        # check everything
  python tools/validate.py --added a.json b.json  # also enforce rule 6 on these files
Exit code 0 = OK, 1 = errors.
"""
import argparse
import json
import re
import sys
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parent.parent
FOLDER_FOR_TYPE = {"question": "questions", "answer": "answers", "evidence": "evidence"}
DUPLICATE_THRESHOLD = 0.85
STOPWORDS = {"the", "a", "an", "of", "in", "for", "and", "to", "or", "does", "do", "is", "are", "how",
             "can", "what", "which", "by", "on", "with", "at", "from", "be", "it", "its", "their"}


def tokens(text: str) -> set:
    return set(re.findall(r"[a-z0-9]+", text.lower())) - STOPWORDS


def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def load_records(records_dir: Path, base: Path, validator) -> tuple[dict, list]:
    """Return ({id: (relative_path, record)}, errors) for every JSON file under records_dir."""
    errors, records = [], {}
    for path in sorted(records_dir.rglob("*.json")):
        rel = path.relative_to(base)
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
    return records, errors


def check_references(records: dict) -> list:
    errors = []

    def type_of(rid):
        return records[rid][1].get("type") if rid in records else None

    for rid, (rel, rec) in records.items():
        target = rec.get("answers")
        if target is not None and type_of(target) != "question":
            errors.append(f"{rel}: 'answers' must point to an existing question, got {target}")
        target = rec.get("supports")
        if target is not None and type_of(target) not in ("question", "answer"):
            errors.append(f"{rel}: 'supports' must point to an existing question or answer, got {target}")
        for eid in rec.get("evidence_ids", []):
            if type_of(eid) != "evidence":
                errors.append(f"{rel}: evidence_ids contains {eid}, which is not an existing evidence record")

    # consistency: supports (truth) <-> evidence_ids (must mirror it)
    supporting = {}
    for rid, (_, rec) in records.items():
        if rec.get("type") == "evidence" and isinstance(rec.get("supports"), str):
            supporting.setdefault(rec["supports"], set()).add(rid)
    for rid, (rel, rec) in records.items():
        if rec.get("type") != "answer":
            continue
        listed = set(rec.get("evidence_ids", []))
        actual = supporting.get(rid, set())
        for eid in sorted(listed - actual):
            if type_of(eid) == "evidence":
                errors.append(f"{rel}: evidence_ids lists {eid}, but {eid} supports "
                              f"{records[eid][1].get('supports')}, not {rid}")
        for eid in sorted(actual - listed):
            errors.append(f"{rel}: {eid} supports {rid} but is missing from its evidence_ids")
    return errors


CLOSING_STATUSES = {"closed", "partially-closed", "already-answered"}


def load_maintainers(base: Path) -> set | None:
    """Usernames from base/MAINTAINERS, or None if the file does not exist."""
    path = base / "MAINTAINERS"
    if not path.exists():
        return None
    return {line.strip() for line in path.read_text().splitlines() if line.strip() and not line.startswith("#")}


def check_reviews(records: dict, maintainers: set | None = None) -> list:
    errors = []
    answered_with_evidence = {rec["answers"] for _, rec in records.values()
                              if rec.get("type") == "answer" and rec.get("evidence_ids") and isinstance(rec.get("answers"), str)}
    for rid, (rel, rec) in records.items():
        reviews = rec.get("reviews", [])
        if not isinstance(reviews, list):
            continue
        if maintainers is not None:
            for r in reviews:
                if r.get("reviewer") not in maintainers:
                    errors.append(f"{rel}: reviewer '{r.get('reviewer')}' is not listed in MAINTAINERS")
        dates = [r.get("date", "") for r in reviews]
        if dates != sorted(dates):
            errors.append(f"{rel}: reviews must be in date order, oldest first")
        created = rec.get("created", "")
        if any(d and created and d < created for d in dates):
            errors.append(f"{rel}: a review is dated before the record was created ({created})")
        changes = [r for r in reviews if r.get("action") == "status-change"]
        if rec.get("type") != "question":
            if changes:
                errors.append(f"{rel}: only questions have a status; remove status-change reviews")
            continue
        expected_from = "proposed"
        for r in changes:
            if r.get("from_status") != expected_from:
                errors.append(f"{rel}: status change on {r.get('date')} starts from '{r.get('from_status')}', "
                              f"expected '{expected_from}'")
            expected_from = r.get("to_status")
        status = rec.get("status")
        current = changes[-1].get("to_status") if changes else "proposed"
        if status != current:
            errors.append(f"{rel}: status is '{status}' but the review history ends at '{current}'; "
                          "status changes must be recorded in reviews")
        if status in CLOSING_STATUSES:
            contributor = rec.get("provenance", {}).get("contributor")
            if not any(r.get("reviewer") != contributor and r.get("action") in ("approved", "status-change")
                       for r in reviews):
                errors.append(f"{rel}: status '{status}' needs an approval or status change by a reviewer "
                              f"other than the contributor ({contributor})")
            if rid not in answered_with_evidence:
                errors.append(f"{rel}: status '{status}' needs at least one answer with linked evidence")
    return errors


VERIFIED_RESULTS = {"confirmed", "corrected"}


def is_verified(rec: dict) -> bool:
    """True if a person has confirmed the record against its source.
    Records written by a person (human / ai-assisted) count as verified by their contributor."""
    if rec.get("provenance", {}).get("method") != "automated":
        return True
    checks = rec.get("verifications", [])
    return isinstance(checks, list) and bool(checks) and checks[-1].get("result") in VERIFIED_RESULTS


def check_verifications(records: dict) -> tuple[list, list]:
    errors, warnings = [], []
    for rid, (rel, rec) in records.items():
        checks = rec.get("verifications", [])
        if not isinstance(checks, list):
            continue
        dates = [c.get("date", "") for c in checks]
        if dates != sorted(dates):
            errors.append(f"{rel}: verifications must be in date order, oldest first")
        created = rec.get("created", "")
        if any(d and created and d < created for d in dates):
            errors.append(f"{rel}: a verification is dated before the record was created ({created})")
        if checks and checks[-1].get("result") == "rejected":
            warnings.append(f"{rid}: latest verification by {checks[-1].get('by')} is 'rejected'; "
                            "a maintainer should remove or fix the record")
        if rec.get("type") == "question" and rec.get("status") not in (None, "proposed") and not is_verified(rec):
            errors.append(f"{rel}: automated question has status '{rec.get('status')}' but no person has verified it; "
                          "add a 'confirmed' or 'corrected' verification first")
    return errors, warnings


def check_added(records: dict, base: Path, added: list) -> list:
    added = {Path(p).resolve() for p in added}
    return [f"{rel}: new questions must have status 'proposed'; maintainers change status after review"
            for rel, rec in records.values()
            if (base / rel).resolve() in added and rec.get("type") == "question" and rec.get("status") != "proposed"]


def find_duplicates(records: dict) -> list:
    qs = [(rid, tokens(rec.get("question", ""))) for rid, (_, rec) in records.items() if rec.get("type") == "question"]
    out = []
    for i in range(len(qs)):
        for j in range(i + 1, len(qs)):
            score = jaccard(qs[i][1], qs[j][1])
            if score >= DUPLICATE_THRESHOLD:
                out.append(f"possible duplicate questions: {qs[i][0]} and {qs[j][0]} (word overlap {score:.2f})")
    return out


def validate(base: Path = ROOT, added: list | None = None) -> tuple[list, list, dict]:
    """Validate the records under base/records. Returns (errors, warnings, records)."""
    schema = json.loads((base / "schema" / "record.schema.json").read_text())
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    records, errors = load_records(base / "records", base, validator)
    errors += check_references(records)
    errors += check_reviews(records, load_maintainers(base))
    errors += check_added(records, base, added or [])
    v_errors, v_warnings = check_verifications(records)
    errors += v_errors
    return errors, find_duplicates(records) + v_warnings, records


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--added", nargs="*", default=[], help="files added in this pull request")
    args = ap.parse_args()
    errors, warnings, records = validate(ROOT, args.added)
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
