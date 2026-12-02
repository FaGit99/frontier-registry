#!/usr/bin/env python3
"""Generate two views of the records. Both are generated: never edit them by hand.

  register.csv        one row per question (overview); "verified" is "no" for AI-generated (automated)
                      questions that no person has yet confirmed against the source; answer_ids and answer_verdicts are
                      ';'-separated in the same order, so position i of one belongs to position i of the other
  register_links.csv  one row per question-answer-evidence link (lossless); evidence that bears
                      directly on a question has an empty answer_id
"""
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from validate import is_verified  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def load(base: Path) -> list:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted((base / "records").rglob("*.json"))]


def build(base: Path = ROOT) -> tuple[Path, Path]:
    recs = load(base)
    by_id = {r["id"]: r for r in recs}
    answers = {}
    for r in recs:
        if r["type"] == "answer":
            answers.setdefault(r["answers"], []).append(r)
    evidence = {}
    for r in recs:
        if r["type"] == "evidence":
            evidence.setdefault(r["supports"], []).append(r)

    overview = base / "register.csv"
    with overview.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "legacy_id", "question", "domain", "tier", "status", "field", "subfield", "raised_in", "section",
                    "answer_ids", "answer_verdicts", "evidence_records", "contributor", "method", "verified"])
        for r in recs:
            if r["type"] != "question":
                continue
            ans = answers.get(r["id"], [])
            n_ev = len(evidence.get(r["id"], [])) + sum(len(evidence.get(a["id"], [])) for a in ans)
            w.writerow([
                r["id"], r.get("legacy_id", ""), r["question"], ";".join(r["domain"]), r["tier"], r["status"],
                r["context"]["area"]["field"], r["context"]["area"]["subfield"], r["context"]["document"]["identifier"],
                r["context"]["section"], ";".join(a["id"] for a in ans), ";".join(a["verdict"] for a in ans), n_ev,
                r["provenance"]["contributor"], r["provenance"]["method"],
                "yes" if is_verified(r) else "no",
            ])

    links = base / "register_links.csv"
    with links.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["question_id", "answer_id", "verdict", "evidence_id", "evidence_kind", "direction", "evidence_source"])
        for r in recs:
            if r["type"] != "question":
                continue
            rows = []
            for e in evidence.get(r["id"], []):
                rows.append([r["id"], "", "", e["id"], e["kind"], e["direction"], e["source"]["identifier"]])
            for a in answers.get(r["id"], []):
                evs = [by_id[eid] for eid in a.get("evidence_ids", []) if eid in by_id]
                if not evs:
                    rows.append([r["id"], a["id"], a["verdict"], "", "", "", ""])
                for e in evs:
                    rows.append([r["id"], a["id"], a["verdict"], e["id"], e["kind"], e["direction"], e["source"]["identifier"]])
            if not rows:
                rows.append([r["id"], "", "", "", "", "", ""])
            w.writerows(rows)
    return overview, links


if __name__ == "__main__":
    for p in build(ROOT):
        print(f"wrote {p.relative_to(ROOT)}")
