#!/usr/bin/env python3
"""Helper for .github/workflows/ai-submission.yml (the "Submit a paper" issue form).

  check    Read the issue from the GitHub event file, validate the form, apply the daily limits,
           and write identifier/domain/max/author to $GITHUB_OUTPUT. Comments on the issue and
           sets ok=false if the request cannot run.
  publish  After tools/ai_extract.py run: commit the new records on a branch, open a pull request,
           and report back on the issue.

All values from the issue are untrusted. They are validated here and passed to git, gh and
ai_extract.py as separate arguments, never through a shell.
"""
import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ai_extract import MAX_QUESTIONS_CAP, ExtractError, normalise_identifier, slug  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LABEL = "ai-submission"
FIELDS = {"Paper identifier": "identifier", "Domain short code": "domain", "Maximum number of questions": "max",
          "Terms": "terms"}


def parse_form(body: str) -> dict:
    """Split a GitHub issue-form body ('### Label' headings) into {field: value}."""
    out = {}
    for block in re.split(r"^###\s+", body or "", flags=re.M)[1:]:
        heading, _, value = block.partition("\n")
        key = FIELDS.get(heading.strip())
        if key:
            out[key] = value.strip()
    return out


def validate_form(form: dict) -> tuple[dict, list]:
    problems, clean = [], {}
    try:
        clean["identifier"] = normalise_identifier(form.get("identifier", ""))
    except ExtractError as exc:
        problems.append(str(exc))
    domain = form.get("domain", "").strip().lower()
    if re.fullmatch(r"[a-z0-9]{2,20}(-[a-z0-9]+)*", domain):
        clean["domain"] = domain
    else:
        problems.append("Domain short code must be lower-case letters/digits, e.g. anaes, derm, phys.")
    try:
        clean["max"] = max(1, min(int(form.get("max", "5")), MAX_QUESTIONS_CAP))
    except ValueError:
        clean["max"] = 5
    if form.get("terms", "").count("[X]") + form.get("terms", "").count("[x]") < 2:
        problems.append("Both terms must be ticked.")
    return clean, problems


def already_in_registry(identifier: str, base: Path = ROOT) -> list:
    hits = []
    for p in (base / "records" / "questions").glob("*.json"):
        rec = json.loads(p.read_text(encoding="utf-8"))
        if rec.get("context", {}).get("document", {}).get("identifier") == identifier:
            hits.append(rec["id"])
    return hits


def gh(*args: str, check: bool = True) -> str:
    return subprocess.run(["gh", *args], check=check, capture_output=True, text=True).stdout


def comment(issue: str, text: str) -> None:
    gh("issue", "comment", issue, "--body", text, check=False)


def submissions_since(since: str, author: str | None = None) -> int:
    args = ["issue", "list", "--state", "all", "--label", LABEL, "--limit", "200",
            "--search", f"created:>={since}", "--json", "number"]
    if author:
        args += ["--author", author]
    return len(json.loads(gh(*args) or "[]"))


def cmd_check(args) -> int:
    event = json.loads(Path(args.event).read_text(encoding="utf-8"))
    issue = event["issue"]
    number, author = str(issue["number"]), issue["user"]["login"]
    outputs = {"ok": "false"}

    def finish():
        with open(args.out, "a", encoding="utf-8") as f:
            for k, v in outputs.items():
                f.write(f"{k}={v}\n")
        return 0

    form = parse_form(issue.get("body") or "")
    if "identifier" not in form:
        return finish()  # not a submission form
    gh("label", "create", LABEL, "--color", "5319e7", "--description", "Paper submitted for AI extraction",
       check=False)
    gh("issue", "edit", number, "--add-label", LABEL, check=False)
    if os.environ.get("HAS_KEY") != "true":
        comment(number, "AI extraction is not switched on in this repository yet (no API key configured). "
                        "A maintainer has been notified through this issue. Meanwhile you can use your own AI agent: "
                        "see AGENTS.md.")
        return finish()
    clean, problems = validate_form(form)
    if problems:
        comment(number, "I could not start the extraction:\n\n" + "\n".join(f"- {p}" for p in problems) +
                "\n\nPlease open a new submission with the corrections.")
        return finish()
    hits = already_in_registry(clean["identifier"])
    if hits:
        comment(number, f"This paper already has questions in the registry ({', '.join(hits)}). Not run again. "
                        "If you think it raises more open questions, say so here and a maintainer can re-run it.")
        return finish()
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    user_limit = int(os.environ.get("USER_DAILY") or 3)
    total_limit = int(os.environ.get("TOTAL_DAILY") or 20)
    mine, total = submissions_since(since, author), submissions_since(since)
    if mine > user_limit or total > total_limit:
        comment(number, f"Daily limit reached ({user_limit} per person, {total_limit} in total per 24 hours), to keep "
                        "AI costs under control. Please try again tomorrow, or use your own AI agent (AGENTS.md).")
        return finish()
    outputs.update(ok="true", identifier=clean["identifier"], domain=clean["domain"], max=str(clean["max"]),
                   author=author, branch=f"ai/issue-{number}-{slug(clean['identifier'])}")
    comment(number, f"Thanks! Extracting open questions from `{clean['identifier']}` now. "
                    f"[Follow the run]({args.run_url}).")
    return finish()


def pr_body(summary: dict, issue: str) -> str:
    lines = [f"Open questions extracted by AI from **{summary['title'] or summary['identifier']}** "
             f"(`{summary['identifier']}`), requested in #{issue}.", "",
             f"- Text used: `{summary['source_text']}`", f"- Model: `{summary['model']}`",
             "- Status: every record is `proposed` and **unverified** (provenance `automated`).", "",
             "## Questions added", ""]
    for rid in summary["written"]:
        rec = json.loads((ROOT / "records" / "questions" / f"{rid}.json").read_text(encoding="utf-8"))
        lines.append(f"- `{rid}` (tier {rec['tier']}): {rec['question']}")
    if summary["rejected"]:
        lines += ["", "## Rejected by the automatic checks", ""]
        lines += [f"- {r['question'] or '(no text)'}: {r['reason']}" for r in summary["rejected"]]
    lines += ["", "## For the reviewer", "",
              "The automatic checks confirmed that each question is anchored in the paper's text, uses its own words, "
              "follows the schema and is not a duplicate. They cannot confirm that the question is correctly "
              "understood. Merging is allowed without a full check (records stay flagged unverified); anyone can "
              "verify them later.", "", f"Closes #{issue}"]
    return "\n".join(lines)


def cmd_publish(args) -> int:
    summary = json.loads(Path(args.summary).read_text(encoding="utf-8"))
    issue = args.issue
    if not summary["written"]:
        reasons = "\n".join(f"- {r['question'] or '(no text)'}: {r['reason']}" for r in summary["rejected"]) or \
                  "- The AI found no specific open question in the available text."
        comment(issue, "No records were created.\n\n" + reasons +
                f"\n\nText used: `{summary['source_text']}`. If only the abstract was available, the full paper may "
                "contain more; a contributor with access can use AGENTS.md with `--text-file`.")
        gh("issue", "close", issue, "--reason", "not planned", check=False)
        return 0
    run = lambda *a: subprocess.run(list(a), check=True, cwd=ROOT)  # noqa: E731
    run("git", "config", "user.name", "github-actions[bot]")
    run("git", "config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com")
    run("git", "checkout", "-b", args.branch)
    run("git", "add", *[f"records/questions/{rid}.json" for rid in summary["written"]])
    run("git", "commit", "-m", f"Add {len(summary['written'])} AI-extracted open question(s) from "
                               f"{summary['identifier']} (#{issue})\n\nRequested by @{args.author}. Unverified.")
    run("git", "push", "-u", "origin", args.branch)
    body = Path("pr_body.md")
    body.write_text(pr_body(summary, issue), encoding="utf-8")
    url = gh("pr", "create", "--head", args.branch, "--title",
             f"[AI] Open questions from {summary['identifier']}", "--body-file", str(body)).strip()
    comment(issue, f"Done: {len(summary['written'])} question(s) proposed in {url}. A maintainer will review it. "
                   "You can help by checking the questions against the paper (CONTRIBUTING.md, \"Verify a record\").")
    return 0


def cmd_failure(args) -> int:
    detail = ""
    try:
        detail = json.loads(Path(args.summary).read_text(encoding="utf-8")).get("error", "")
    except (OSError, ValueError):
        pass
    text = "The extraction failed"
    text += f":\n\n> {detail[:1500]}" if detail else "."
    comment(args.issue, text + f"\n\nRun log: {args.run_url}. A maintainer can re-run it from there.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--event", required=True)
    c.add_argument("--out", required=True)
    c.add_argument("--run-url", default="")
    c.set_defaults(func=cmd_check)
    p = sub.add_parser("publish")
    p.add_argument("--summary", required=True)
    p.add_argument("--issue", required=True)
    p.add_argument("--branch", required=True)
    p.add_argument("--author", required=True)
    p.set_defaults(func=cmd_publish)
    f = sub.add_parser("failure")
    f.add_argument("--summary", required=True)
    f.add_argument("--issue", required=True)
    f.add_argument("--run-url", default="")
    f.set_defaults(func=cmd_failure)
    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
