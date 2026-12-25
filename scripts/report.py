#!/usr/bin/env python3
"""Render the Quality report and publish it: the job summary and one sticky PR comment.

Reads what scripts/checks.sh left in EP_OUT, or in a job of its own the gate job's artifact in the
folder EP_ARTIFACT, measures proof weight with git and
test-job runtime with the GitHub Actions API. It never fails the job: a measure
it cannot compute says "not run" and why, never zero.

The job summary carries every table. The PR comment is short, because people read it on the
pull request: it leaves out checks that are not configured, puts a section that found nothing
on one line, and keeps every failure, finding and "not run" in full.
"""

import fnmatch
import json
import os
import re
import statistics
import subprocess
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

MARKER = "<!-- engineering-practices:quality-report -->"
AUTHOR = "github-actions[bot]"  # the GITHUB_TOKEN's identity, which owns the report comment
REGISTRY = "https://github.com/Artexis10/engineering-practices/blob/v1/PRACTICES.md"
GATE = [
    ("knip", "Unused files, exports and dependencies (knip)"),
    ("deadcode", "Unreachable Go functions (deadcode)"),
    ("ruff", "Unused imports and variables, undefined names, redefinitions (ruff F rules)"),
    ("eslint", "Lint errors (the repository's ESLint and config)"),
    ("staticcheck", "Go bugs, simplifications and style (staticcheck)"),
    ("shellcheck", "Shell script bugs (ShellCheck)"),
    ("semgrep", "Banned patterns: word lists and word regexes, regex over SQL or markup (semgrep)"),
]
MEASURES = [
    ("jscpd", "New duplicate code, exact token clones (jscpd)"),
    ("vulture", "Python definitions nothing references (vulture, confidence 60+)"),
]
NOT_PROOF = {"product", "docs", "generated"}  # every other path class counts as proof
# Lockfiles at any depth are always "generated", whatever configured class also matches them.
LOCKFILES = [
    "package-lock.json", "npm-shrinkwrap.json", "yarn.lock", "pnpm-lock.yaml", "bun.lock", "bun.lockb",
    "Cargo.lock", "go.sum", "uv.lock", "poetry.lock", "Pipfile.lock", "composer.lock", "Gemfile.lock",
]
SHOWN = 30  # findings listed per check
CLEAN = {"passed", "none on added lines"}  # the statuses checks.sh writes for a complete, clean run
SAMPLES, MINIMUM = 5, 3  # main runs in the runtime median; fewer than MINIMUM is not comparable

env = os.environ.get
OUT = Path(env("EP_OUT") or Path(os.environ["RUNNER_TEMP"]) / "engineering-practices" / "out")


def unpack(folder):
    """Fill OUT from the gate job's artifact: the one zip in `folder`.

    That job ran the pull request's code, which could forge the zip, and an entry's path can point
    outside any folder. So nothing is extracted: each file this report reads (action.yml uploads the same
    ones) is looked up by its exact name and written under that name.
    """
    wanted = ["budget", "config.json", "merge_base", "setup.reason"]
    wanted += [f"{check}.{kind}" for check, _ in GATE + MEASURES for kind in ("status", "findings")]
    try:
        OUT.mkdir(parents=True, exist_ok=True)
        # The time budget covers one job. This one starts its own: the gate job's start is long past.
        (OUT / "started").write_text(str(int(time.time())))
        [path] = folder.iterdir()
        with zipfile.ZipFile(path) as archive:
            for name in set(wanted).intersection(archive.namelist()):
                (OUT / name).write_bytes(archive.read(name))
    except Exception as error:  # noqa: BLE001 - a result that did not arrive is reported as "not run"
        print(f"::warning::The gate job's results could not be read: {error!r}")


if env("EP_ARTIFACT"):
    unpack(Path(env("EP_ARTIFACT")))

# The checks share one time budget from their first start, both recorded by checks.sh; the report may
# run RESERVE seconds past it to post, and the runtime measure stops POSTING seconds before that so
# posting keeps its time. Without the record the budget is unknown and the report has no deadline.
RESERVE, POSTING = 60, 20
_clock = [path.read_text().strip() if path.exists() else "" for path in (OUT / "started", OUT / "budget")]
DEADLINE = sum(map(int, _clock)) + RESERVE if all(re.fullmatch(r"[0-9]{1,12}", value) for value in _clock) else None


class BudgetSpent(Exception):
    def __str__(self):
        return "time budget used up"


def cell(value):
    """A value safe inside a Markdown table cell: one line, pipes escaped."""
    return " ".join(str(value).split()).replace("|", "\\|")


def read(name):
    path = OUT / name
    return path.read_text().strip() if path.exists() else None


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True, check=False)


def api(path, method="GET", body=None, keep=0):
    """Call the GitHub API, leaving `keep` seconds of the deadline for later work."""
    left = 30 if DEADLINE is None else min(30, DEADLINE - keep - time.time())
    if left <= 0:
        raise BudgetSpent
    request = urllib.request.Request(
        env("GITHUB_API_URL", "https://api.github.com") + path,
        method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {env('GITHUB_TOKEN')}", "Accept": "application/vnd.github+json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=left) as response:
            return json.load(response)
    except (TimeoutError, urllib.error.URLError) as error:
        if DEADLINE is not None and time.time() >= DEADLINE - keep:
            raise BudgetSpent from error
        raise


def checks(rows, short=False):
    """A result table for checks.sh checks, then each check's findings.

    Short: no row for a check that is not configured, and one line when every check that
    ran has a clean status and no findings. A status is clean only when it is one of CLEAN, so a
    partial read, a failure, a "not run" or a status this code does not know keeps the table.
    """
    results = [
        (name, label, read(name + ".status") or "not run: the step recorded no result", read(name + ".findings") or "")
        for name, label in rows
    ]
    if short:
        results = [r for r in results if r[2] != "not configured"]
        if not results:
            return ["None configured."]
        if all(status in CLEAN and not findings for _, _, status, findings in results):
            return [f"Nothing found by {', '.join(name for name, _, _, _ in results)}."]
    table = ["| Check | Result |", "|---|---|"]
    details = []
    for name, label, status, findings in results:
        table.append(f"| {label} | {cell(status)} |")
        findings = findings.splitlines()
        if findings:
            more = [f"... and {len(findings) - SHOWN} more"] if len(findings) > SHOWN else []
            # An indented code block has no closing fence for a finding to forge.
            details += ["", f"**{label}**", "", *("    " + line for line in findings[:SHOWN] + more)]
    return table + details


def verdict():
    statuses = [read(name + ".status") or "not run" for name, _ in GATE]
    ran = [s for s in statuses if s != "not configured"]
    missing = [s for s in ran if s.startswith("not run")]
    if any(s.startswith("failed") for s in statuses):
        return "failed"
    if not ran:
        return "not configured"
    if len(missing) == len(ran):
        return "not run"
    return "passed where it ran; a check did not run" if missing else "passed"


def matches(path, pattern):
    # `*` crosses directories; a leading `**/` also matches at the root.
    return fnmatch.fnmatchcase(path, pattern) or (pattern.startswith("**/") and fnmatch.fnmatchcase(path, pattern[3:]))


def proof_weight(config, base):
    """(the full table and notes, the short form): one diff read for both."""
    if not base:
        line = [f"Not run: {read('setup.reason') or 'no merge base was recorded'}."]
        return line, line
    diff = git("diff", "--numstat", "-z", "-M", base, "HEAD")
    if diff.returncode:
        line = [f"Not run: git diff failed ({(diff.stderr.strip().splitlines() or ['no output'])[0]})."]
        return line, line
    classes = {
        name: [globs] if isinstance(globs, str) else (globs or [])
        for name, globs in (config.get("classes") or {}).items()
    }
    totals = {}  # class: [files, lines added, lines removed, binary files]
    fields = diff.stdout.split("\0")
    i = 0
    while i < len(fields) - 1:
        added, removed, path = fields[i].split("\t", 2)
        if path:
            i += 1
        else:  # a rename: the old path, then the new one
            path, i = fields[i + 2], i + 3
        name = "generated" if path.rsplit("/", 1)[-1] in LOCKFILES else None
        name = name or next((c for c, globs in classes.items() if any(matches(path, g) for g in globs)), "product")
        row = totals.setdefault(name, [0, 0, 0, 0])
        row[0] += 1
        if added == "-":
            row[3] += 1
        else:
            row[1] += int(added)
            row[2] += int(removed)
    if not totals:
        line = ["No files changed against the base."]
        return line, line
    lines = ["| Class | Files | Lines added | Lines removed |", "|---|---:|---:|---:|"]
    for name in [c for c in dict.fromkeys([*classes, "generated", "product"]) if c in totals]:
        files, added, removed, binary = totals[name]
        files = f"{files} ({binary} binary, lines not counted)" if binary else files
        lines.append(f"| {cell(name)} | {files} | {added} | {removed} |")
    proof = [c for c in totals if c not in NOT_PROOF]
    product = totals.get("product", [0, 0])[1]
    proof_added = sum(totals[c][1] for c in proof)
    sentence = (
        f"Product +{product} lines against proof +{proof_added} lines"
        f" ({cell(', '.join(proof)) or 'no proof classes changed'})."
    )
    binary = sum(row[3] for row in totals.values())
    uncounted = [f"{binary} binary files changed; their lines are not counted."] if binary else []
    outweighs = ["Proof that outweighs the product it covers needs a reason in review."]
    full = lines + [
        "",
        sentence,
        "A file that matches no class counts as product; lockfiles and other generated files, and docs, count as neither.",
        *outweighs,
    ]
    return full, [sentence, *uncounted, *(outweighs if proof_added > product else [])]


def seconds(job):
    start, end = (datetime.fromisoformat(job[key].replace("Z", "+00:00")) for key in ("started_at", "completed_at"))
    return (end - start).total_seconds()


def duration(value):
    return f"{int(value // 60)}m {int(value % 60):02d}s"


def runner(job):
    # GitHub-hosted runners get a new name per job, so they compare by label; self-hosted ones by name.
    return ", ".join(job.get("labels") or []) if job.get("runner_group_id") == 0 else job.get("runner_name")


def runtime(config):
    names = config.get("test_jobs") or []
    if not (OUT / "config.json").exists() and Path(".github/quality.yml").exists():
        return ["Not run: the checks left no configuration."]
    if not names:
        return ["Not configured: no `test_jobs` in `.github/quality.yml`."]
    repo, run_id, branch = env("GITHUB_REPOSITORY"), env("GITHUB_RUN_ID"), env("EP_DEFAULT_BRANCH")
    if not (env("GITHUB_TOKEN") and repo and run_id and branch):
        return ["Not run: no GitHub Actions context (token, repository, run and default branch)."]
    try:
        jobs = api(f"/repos/{repo}/actions/runs/{run_id}/jobs?per_page=100", keep=POSTING)["jobs"]
        current = {job["name"]: job for job in jobs}
        workflow = api(f"/repos/{repo}/actions/runs/{run_id}", keep=POSTING)["workflow_id"]
        runs = api(
            f"/repos/{repo}/actions/workflows/{workflow}/runs?branch={branch}&event=push&status=completed&per_page=20",
            keep=POSTING,
        )["workflow_runs"]
        history = {name: [] for name in names}
        for run in runs:
            if all(len(past) == SAMPLES for past in history.values()):
                break
            for job in api(f"/repos/{repo}/actions/runs/{run['id']}/jobs?per_page=100", keep=POSTING)["jobs"]:
                mine, past = current.get(job["name"]), history.get(job["name"])
                if (
                    past is not None
                    and mine
                    and len(past) < SAMPLES
                    and job["conclusion"] == "success"
                    and runner(job) == runner(mine)
                ):
                    past.append(seconds(job))
    except BudgetSpent:
        return ["Not run: time budget used up."]
    except Exception as error:  # noqa: BLE001 - an API or data surprise leaves this measure "not run"
        return [f"Not run: could not read job times from the GitHub Actions API ({error!r})."]
    lines = [
        (
            f"This run against the median of the last {SAMPLES} successful `{branch}` runs of this workflow"
            " on the same runner, from the GitHub Actions API."
        ),
        "",
        f"| Job | This run | Median on {branch} | Change |",
        "|---|---:|---:|---:|",
    ]
    for name in names:
        job, past = current.get(name), history[name]
        if not job:
            lines.append(f"| {cell(name)} | not run: no job of that name in this run | | |")
        elif job["status"] != "completed":
            lines.append(f"| {cell(name)} | not run: still running; list it in the quality job's `needs` | | |")
        elif len(past) < MINIMUM:
            where = cell(f"{len(past)} {branch} runs on {runner(job)}")
            lines.append(f"| {cell(name)} | {duration(seconds(job))} | not comparable: {where} | |")
        else:
            now, median = seconds(job), statistics.median(past)
            change = f"{(now - median) / median:+.0%}" if median else "not comparable: median is 0s"
            lines.append(f"| {cell(name)} | {duration(now)} | {duration(median)} ({len(past)} runs) | {change} |")
    return lines


def render():
    """The report in two forms, the short PR comment and the full job summary. The diff and the
    job times are read once; each form reads the check results again from EP_OUT."""
    config = json.loads(read("config.json") or "null")
    config = config if isinstance(config, dict) else {}
    # In a job of its own the report gets this value from a job that may have run the repository's code, so
    # it goes to git only as a commit id, never as an option.
    base = read("merge_base")
    base = base if re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", base or "") else None
    head = git("rev-parse", "--short", "HEAD").stdout.strip()
    against = f"against base `{base[:7]}`" if base else "with no base"
    unknown_budget = ["", "Time budget unknown: the checks recorded none, so the report ran without a deadline."]
    unknown_budget = unknown_budget if DEADLINE is None else []
    gate = verdict()
    times = runtime(config)  # API calls: measured once for both forms
    weight, short_weight = proof_weight(config, base)
    opening = [
        MARKER,
        "## Quality report",
        "",
        (
            f"`{head}` {against}. Only the gate fails this check; the rest informs review."
            f" Why each check exists: [PRACTICES.md]({REGISTRY})."
        ),
        *unknown_budget,
        "",
        f"### Gate: {gate}",
        "",
    ]
    explain = [
        (
            "Dead code, lint findings and banned patterns on lines this pull request adds. Silence a false"
            " positive in `.github/quality.yml`, in the linter's own config, or for a banned pattern with a"
            " reasoned `# nosemgrep:` line."
        ),
        "",
    ]
    full = [
        *opening,
        *explain,
        *checks(GATE),
        "",
        "### Proof weight",
        "",
        "Lines added and removed per path class, from `git diff --numstat` against the base.",
        "",
        *weight,
        "",
        "### Measures on added lines",
        "",
        *checks(MEASURES),
        "",
        "### Test runtime",
        "",
        *times,
    ]
    repo, run_id = env("GITHUB_REPOSITORY"), env("GITHUB_RUN_ID")
    tables = (
        f"Every table: [this run's summary]({env('GITHUB_SERVER_URL', 'https://github.com')}/{repo}/actions/runs/{run_id})."
        if repo and run_id
        else "Every table: this run's job summary."
    )
    short = [
        *opening,
        *(explain if gate.startswith("failed") else []),
        *checks(GATE, short=True),
        "",
        "### Proof weight",
        "",
        *short_weight,
        "",
        "### Measures on added lines",
        "",
        *checks(MEASURES, short=True),
        *([] if not config.get("test_jobs") else ["", "### Test runtime", "", *times]),
        "",
        tables,
    ]
    return "\n".join(short), "\n".join(full)


def publish(body):
    """Create or update the one comment carrying MARKER. Returns why it was not posted, or None."""
    repo, number = env("GITHUB_REPOSITORY"), env("EP_PR_NUMBER")
    if not (env("GITHUB_TOKEN") and repo and number):
        return "Not posted as a pull request comment: no pull request context."
    writing = False
    try:
        comments, page = [], 1
        while True:
            batch = api(f"/repos/{repo}/issues/{number}/comments?per_page=100&page={page}")
            comments += batch
            if len(batch) < 100:
                break
            page += 1
        mine = next(
            (c for c in comments if MARKER in (c.get("body") or "") and (c.get("user") or {}).get("login") == AUTHOR),
            None,
        )
        writing = True
        if mine:
            api(f"/repos/{repo}/issues/comments/{mine['id']}", "PATCH", {"body": body})
        else:
            api(f"/repos/{repo}/issues/{number}/comments", "POST", {"body": body})
    except urllib.error.HTTPError as error:
        try:
            message = json.load(error).get("message")
        except Exception:  # noqa: BLE001 - the body is only detail for the note
            message = None
        detail = cell(f"{error.code} {message or error.reason}")
        return f"Not posted as a pull request comment: GitHub answered HTTP {detail}. This summary is the report."
    except BudgetSpent as error:
        if writing and error.__cause__ is not None:  # cut off mid-request, which may have reached GitHub
            return "May not have been posted as a pull request comment: time budget used up. This summary is the report."
        return "Not posted as a pull request comment: time budget used up. This summary is the report."
    except Exception as error:  # noqa: BLE001 - a network or data surprise leaves the summary as the report
        return f"Not posted as a pull request comment: {error!r}. This summary is the report."
    return None


def main():
    try:
        body, full = render()
    except Exception as error:  # noqa: BLE001 - a report bug must not block a merge
        print(f"::warning::Quality report not rendered: {error!r}")
        return
    note = publish(body)
    summary = full + (f"\n\n> {note}" if note else "")
    if env("GITHUB_STEP_SUMMARY"):
        with open(env("GITHUB_STEP_SUMMARY"), "a") as handle:
            handle.write(summary + "\n")
    print(summary)


if __name__ == "__main__":
    main()
