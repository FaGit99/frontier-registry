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


# --- schema 0.3: extensions and reviews -------------------------------------------------

def review(date="2026-12-03", reviewer="maintainer", action="approved", **extra):
    return {"date": date, "reviewer": reviewer, "action": action, **extra}


def change(frm, to, date="2026-12-03", reviewer="maintainer"):
    return review(date, reviewer, "status-change", from_status=frm, to_status=to)


def test_extensions_accept_free_form_values(registry):
    rec = question()
    rec["extensions"] = {"study-design": "cohort", "sample-size": 412, "tags": ["a", "b"]}
    write(registry, rec)
    assert errors_of(registry) == []


def test_extension_keys_must_be_kebab_case(registry):
    rec = question()
    rec["extensions"] = {"Study Design": "cohort"}
    write(registry, rec)
    assert any("extensions" in e for e in errors_of(registry))


def test_status_change_without_review_history_is_rejected(registry):
    write(registry, question(status="confirmed-open"))
    assert any("review history ends at 'proposed'" in e for e in errors_of(registry))


def test_status_matches_last_status_change(registry):
    rec = question(status="confirmed-open")
    rec["reviews"] = [change("proposed", "confirmed-open")]
    write(registry, rec)
    assert errors_of(registry) == []


def test_status_change_chain_must_connect(registry):
    rec = question(status="claimed")
    rec["reviews"] = [change("proposed", "confirmed-open"), change("reviewed", "claimed", date="2026-12-04")]
    write(registry, rec)
    assert any("starts from 'reviewed', expected 'confirmed-open'" in e for e in errors_of(registry))


def test_status_change_needs_from_and_to(registry):
    rec = question()
    rec["reviews"] = [review(action="status-change")]
    write(registry, rec)
    assert any("from_status" in e for e in errors_of(registry))


def test_from_to_only_on_status_changes(registry):
    rec = question()
    rec["reviews"] = [review(action="comment", to_status="closed")]
    write(registry, rec)
    assert any("reviews/0" in e for e in errors_of(registry))


def test_closing_needs_independent_reviewer(registry):
    rec = question(status="partially-closed")
    rec["reviews"] = [change("proposed", "partially-closed", reviewer="tester")]  # tester = contributor
    write(registry, rec)
    assert any("reviewer other than the contributor" in e for e in errors_of(registry))


def test_closing_with_independent_reviewer_and_evidence_passes(registry):
    rec = question(status="partially-closed")
    rec["reviews"] = [review(action="approved", reviewer="maintainer"),
                      change("proposed", "partially-closed", date="2026-12-04", reviewer="maintainer")]
    write(registry, rec)
    assert errors_of(registry) == []


def test_closing_needs_answer_with_evidence(registry):
    rec = question("q-test-07", "Does policy P lower rate M in clinics?", status="closed")
    rec["reviews"] = [change("proposed", "closed", reviewer="maintainer")]
    write(registry, rec)
    assert any("needs at least one answer with linked evidence" in e for e in errors_of(registry))


def test_reviews_in_date_order_and_after_creation(registry):
    rec = question()
    rec["reviews"] = [review(date="2026-12-05"), review(date="2026-12-04", action="comment")]
    write(registry, rec)
    assert any("date order" in e for e in errors_of(registry))
    rec["reviews"] = [review(date="2026-11-01")]
    write(registry, rec)
    assert any("before the record was created" in e for e in errors_of(registry))


def test_status_changes_only_on_questions(registry):
    rec = evidence()
    rec["reviews"] = [change("proposed", "closed")]
    write(registry, rec)
    assert any("only questions have a status" in e for e in errors_of(registry))


def test_pull_request_link_format(registry):
    rec = question()
    rec["reviews"] = [review(pull_request="https://github.com/FaGit99/frontier-registry/pull/12")]
    write(registry, rec)
    assert errors_of(registry) == []
    rec["reviews"] = [review(pull_request="PR 12")]
    write(registry, rec)
    assert any("pull_request" in e for e in errors_of(registry))


def test_reviewer_must_be_a_maintainer(registry):
    rec = question()
    rec["reviews"] = [review(reviewer="stranger")]
    write(registry, rec)
    assert any("'stranger' is not listed in MAINTAINERS" in e for e in errors_of(registry))


# --- schema 0.4: verifications --------------------------------------------------------------

AUTO = {"method": "automated", "contributor": "tester", "tool": "frontier-ai-extract 0.1", "model": "test-model"}


def test_automated_question_without_verification_is_valid_while_proposed(registry):
    rec = question("q-test-20", "Does sleep loss change wound healing after surgery?")
    rec["provenance"] = AUTO
    write(registry, rec)
    assert errors_of(registry) == []


def test_automated_question_cannot_leave_proposed_unverified(registry):
    rec = question("q-test-21", "Does sleep loss change wound healing after surgery?", status="confirmed-open")
    rec["provenance"] = AUTO
    rec["reviews"] = [{"date": "2026-12-02", "reviewer": "maintainer", "action": "status-change",
                       "from_status": "proposed", "to_status": "confirmed-open"}]
    write(registry, rec)
    assert any("no person has verified it" in e for e in errors_of(registry))
    rec["verifications"] = [{"date": "2026-12-02", "by": "someone", "result": "confirmed"}]
    write(registry, rec)
    assert errors_of(registry) == []


def test_rejected_verification_warns(registry):
    rec = question("q-test-22", "Does sleep loss change wound healing after surgery?")
    rec["provenance"] = AUTO
    rec["verifications"] = [{"date": "2026-12-02", "by": "someone", "result": "rejected", "note": "not in paper"}]
    write(registry, rec)
    errors, warnings, _ = validate(registry)
    assert errors == []
    assert any("rejected" in w for w in warnings)


def test_verifications_out_of_order(registry):
    rec = question("q-test-23", "Does sleep loss change wound healing after surgery?")
    rec["provenance"] = AUTO
    rec["verifications"] = [{"date": "2026-12-05", "by": "a", "result": "confirmed"},
                            {"date": "2026-12-03", "by": "b", "result": "confirmed"}]
    write(registry, rec)
    assert any("date order" in e for e in errors_of(registry))


def test_is_verified():
    from validate import is_verified
    assert is_verified({"provenance": {"method": "human"}})
    assert not is_verified({"provenance": {"method": "automated"}})
    assert is_verified({"provenance": {"method": "automated"},
                        "verifications": [{"result": "corrected"}]})
    assert not is_verified({"provenance": {"method": "automated"},
                            "verifications": [{"result": "confirmed"}, {"result": "rejected"}]})
