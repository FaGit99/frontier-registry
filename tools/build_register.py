#!/usr/bin/env python3
"""Generate register.csv (one row per question, with linked answers/evidence counts) from records/.

The CSV is a generated view: never edit it by hand; edit the records instead.
"""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    recs = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((ROOT / "records").rglob("*.json"))]
    answers = {}
    for r in recs:
        if r["type"] == "answer":
            answers.setdefault(r["answers"], []).append(r)
    evidence = {}
    for r in recs:
        if r["type"] == "evidence":
            evidence.setdefault(r["supports"], []).append(r)

    out = ROOT / "register.csv"
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "legacy_id", "question", "domain", "tier", "status", "field", "subfield", "raised_in", "section", "answers", "answer_verdicts", "evidence_records", "contributor", "method"])
        for r in recs:
            if r["type"] != "question":
                continue
            ans = answers.get(r["id"], [])
            n_ev = len(evidence.get(r["id"], [])) + sum(len(evidence.get(a["id"], [])) for a in ans)
            w.writerow([
                r["id"], r.get("legacy_id", ""), r["question"], ";".join(r["domain"]), r["tier"], r["status"],
                r["context"]["area"]["field"], r["context"]["area"]["subfield"], r["context"]["document"]["identifier"],
                r["context"]["section"], len(ans), ";".join(a["verdict"] for a in ans), n_ev,
                r["provenance"]["contributor"], r["provenance"]["method"],
            ])
    print(f"wrote {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
