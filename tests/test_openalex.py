import openalex


class FakeResponse:
    def raise_for_status(self):
        pass

    def json(self):
        return {"id": "https://openalex.org/W1", "title": "T", "publication_year": 2025,
                "primary_location": {"license": "cc-by"},
                "primary_topic": {"display_name": "Topic", "domain": {"display_name": "Health Sciences"},
                                  "field": {"display_name": "Medicine"}, "subfield": {"display_name": "Dermatology"}},
                "topics": [{"display_name": "Topic"}]}


def test_mailto_reaches_the_request_and_licence_maps(monkeypatch):
    calls = []
    monkeypatch.setattr(openalex.requests, "get", lambda url, params, timeout: calls.append((url, params)) or FakeResponse())
    monkeypatch.setattr(openalex, "_wait", lambda: None)
    ctx = openalex.context_from_openalex("PMID:1", "2026-12-02", mailto="me@example.org")
    assert calls[0][1]["mailto"] == "me@example.org"
    assert calls[0][0].endswith("pmid:1")
    assert ctx["document"]["licence"] == "CC-BY"
    assert ctx["area"]["subfield"] == "Dermatology"


def test_arxiv_identifier_maps_to_datacite_doi():
    assert openalex.openalex_key("arXiv:2512.23455v1") == "doi:10.48550/arXiv.2512.23455"


def test_shared_limiter_waits_between_calls(monkeypatch):
    clock = {"t": 100.0}
    sleeps = []
    monkeypatch.setattr(openalex.time, "monotonic", lambda: clock["t"])
    monkeypatch.setattr(openalex.time, "sleep", lambda s: sleeps.append(s))
    monkeypatch.setattr(openalex, "_last_call", 0.0)
    openalex._wait()
    openalex._wait()  # same instant: must wait MIN_INTERVAL
    assert sleeps and abs(sleeps[-1] - openalex.MIN_INTERVAL) < 1e-9
