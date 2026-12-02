import csv

from conftest import answer, evidence, question, write

from build_register import build


def read(path):
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_links_are_lossless_with_two_answers(registry):
    write(registry, answer("a-test-01-2", evidence_ids=["e-test-02"], verdict="contradicts-premise"))
    write(registry, evidence("e-test-02", supports="a-test-01-2"))
    write(registry, evidence("e-test-03", supports="q-test-01"))
    overview, links = build(registry)

    row = read(overview)[0]
    ids, verdicts = row["answer_ids"].split(";"), row["answer_verdicts"].split(";")
    assert dict(zip(ids, verdicts)) == {"a-test-01-1": "partially-answers", "a-test-01-2": "contradicts-premise"}
    assert row["evidence_records"] == "3"

    rows = {(r["answer_id"], r["evidence_id"]) for r in read(links)}
    assert rows == {("a-test-01-1", "e-test-01"), ("a-test-01-2", "e-test-02"), ("", "e-test-03")}


def test_question_without_links_still_listed(registry):
    write(registry, question("q-test-02", "Is outcome Z changed by drug W in children?"))
    _, links = build(registry)
    assert {"question_id": "q-test-02", "answer_id": "", "verdict": "", "evidence_id": "", "evidence_kind": "",
            "direction": "", "evidence_source": ""} in read(links)
