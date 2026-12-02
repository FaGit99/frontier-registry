"""Shared fixtures: a minimal, valid registry in a temporary folder."""
import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

DATE = "2026-12-02"
PROV = {"method": "human", "contributor": "tester"}
SOURCE = {"identifier": "PMID:12345678", "licence": "pointer-only", "location": "Abstract", "retrieved": DATE}


def question(rid="q-test-01", text="Does treatment X reduce outcome Y in adults after surgery?", status="proposed"):
    return {
        "schema_version": "0.4", "id": rid, "type": "question", "domain": ["testing"], "question": text,
        "tier": 0, "status": status,
        "context": {
            "area": {"domain": "Health Sciences", "field": "Medicine", "subfield": "Dermatology", "assigned_by": "contributor"},
            "related_areas": ["Test topic"],
            "document": {"identifier": "PMID:12345678", "title": "A test paper", "year": 2025,
                         "licence": "pointer-only", "retrieved": DATE},
            "section": "Discussion",
            "abstract": "A" * 160,
        },
        "statement": "The raising paper says this has not been studied yet.",
        "provenance": PROV, "created": DATE,
    }


def answer(rid="a-test-01-1", qid="q-test-01", evidence_ids=("e-test-01",), verdict="partially-answers"):
    return {
        "schema_version": "0.4", "id": rid, "type": "answer", "domain": ["testing"], "answers": qid,
        "verdict": verdict, "scope": "One trial only.", "evidence_ids": list(evidence_ids),
        "statement": "One trial found a small effect in one population.", "source": SOURCE,
        "provenance": PROV, "created": DATE,
    }


def evidence(rid="e-test-01", supports="a-test-01-1"):
    return {
        "schema_version": "0.4", "id": rid, "type": "evidence", "domain": ["testing"], "supports": supports,
        "kind": "rct", "direction": "supports", "statement": "Randomised trial, 200 patients, small effect on Y.",
        "source": SOURCE, "provenance": PROV, "created": DATE,
    }


FOLDERS = {"question": "questions", "answer": "answers", "evidence": "evidence"}


def write(base: Path, rec: dict) -> Path:
    path = base / "records" / FOLDERS[rec["type"]] / f"{rec['id']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rec, indent=2))
    return path


@pytest.fixture
def registry(tmp_path):
    """A temporary registry with one question, one answer and one evidence record, all consistent."""
    (tmp_path / "schema").mkdir()
    shutil.copy(ROOT / "schema" / "record.schema.json", tmp_path / "schema")
    for folder in FOLDERS.values():
        (tmp_path / "records" / folder).mkdir(parents=True)
    (tmp_path / "MAINTAINERS").write_text("# test\nmaintainer\ntester\n")
    write(tmp_path, question())
    write(tmp_path, answer())
    write(tmp_path, evidence())
    return tmp_path
