from conftest import ROOT, answer, evidence, question, write

from validate import validate


def errors_of(base, added=None):
    errors, _, _ = validate(base, added)
    return errors


def test_fixture_is_valid(registry):
    assert errors_of(registry) == []


def test_repository_records_are_valid():
    errors, _, records = validate(ROOT)
    assert errors == []
    assert len(records) > 0


def test_evidence_ids_listing_evidence_that_supports_another_record(registry):
    write(registry, question("q-test-02", "Is outcome Z changed by drug W in children?"))
    write(registry, evidence("e-test-02", supports="q-test-02"))
    write(registry, answer(evidence_ids=["e-test-01", "e-test-02"]))
    errs = errors_of(registry)
    assert any("evidence_ids lists e-test-02" in e and "supports q-test-02" in e for e in errs)


def test_evidence_supporting_answer_but_missing_from_evidence_ids(registry):
    write(registry, evidence("e-test-02", supports="a-test-01-1"))
    errs = errors_of(registry)
    assert any("e-test-02 supports a-test-01-1 but is missing from its evidence_ids" in e for e in errs)


def test_evidence_ids_pointing_to_nonexistent_record(registry):
    write(registry, answer(evidence_ids=["e-test-01", "e-test-99"]))
    assert any("e-test-99" in e and "not an existing evidence record" in e for e in errors_of(registry))


def test_answers_must_point_to_a_question(registry):
    write(registry, answer(qid="q-test-99"))
    assert any("'answers' must point to an existing question" in e for e in errors_of(registry))


def test_supports_cannot_point_to_evidence(registry):
    write(registry, evidence("e-test-02", supports="e-test-01"))
    errs = errors_of(registry)
    # rejected by the schema pattern and by the explicit type check
    assert any("supports" in e for e in errs)


def test_new_question_must_be_proposed(registry):
    path = write(registry, question("q-test-03", "Does exposure V alter marker U in older adults?", status="closed"))
    assert any("must have status 'proposed'" in e for e in errors_of(registry, [str(path)]))
    assert not any("must have status 'proposed'" in e for e in errors_of(registry))


def test_question_needs_context_and_no_source(registry):
    rec = question("q-test-04", "Does factor T predict event S after discharge?")
    rec.pop("context")
    write(registry, rec)
    assert any("'context' is a required property" in e for e in errors_of(registry))


def test_file_name_must_match_id(registry):
    rec = question("q-test-05", "Does dose R change response Q in women?")
    path = registry / "records" / "questions" / "wrong-name.json"
    path.write_text(__import__("json").dumps(rec))
    assert any("file name must be q-test-05.json" in e for e in errors_of(registry))


def test_duplicate_warning(registry):
    write(registry, question("q-test-06", "Does treatment X reduce outcome Y in adults after surgery?"))
    _, warnings, _ = validate(registry)
    assert any("q-test-01 and q-test-06" in w for w in warnings)
