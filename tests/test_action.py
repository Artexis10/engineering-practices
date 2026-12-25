"""Fixture tests for the quality action; they gate moving the v1 tag.

Each test builds a throwaway repository with a base and a head commit and runs
scripts/checks.sh or scripts/report.py in it, as the action does on a pull
request. The first run downloads the pinned tools (set EP_TOOLS to reuse them).

    python3 -m unittest discover -s tests -v
"""

import json
import os
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
TOOLS = os.environ.get("EP_TOOLS") or tempfile.mkdtemp(prefix="ep-tools-")

PACKAGE = '{"name": "fixture", "version": "1.0.0", "private": true, "main": "src/index.ts"}\n'
LOCK = (
    '{"name": "fixture", "version": "1.0.0", "lockfileVersion": 3, "requires": true,'
    ' "packages": {"": {"name": "fixture", "version": "1.0.0"}}}\n'
)
UTIL = "export function used() {\n  return 1;\n}\n\nexport function oldDead() {\n  return 2;\n}\n"
# A TS/JS package in a subdirectory, with an unused export already on main.
JS = {
    ".github/quality.yml": "javascript:\n  root: web\n",
    "web/package.json": PACKAGE,
    "web/package-lock.json": LOCK,
    "web/src/index.ts": 'import { used } from "./util";\nconsole.log(used());\n',
    "web/src/util.ts": UTIL,
}
# A Python package with an unused import already on main.
PY = {
    ".github/quality.yml": "python:\n  roots: [src]\n",
    "src/app.py": "import os\nimport sys\n\nprint(sys.argv)\n",
}
# A Go module whose CI targets windows.
GO = {
    ".github/quality.yml": "go:\n  goos: windows\n",
    "go.mod": "module example.com/fixture\n\ngo 1.22\n",
    "main.go": "package main\n\nfunc main() {}\n",
}
# A package in a subdirectory whose own ESLint, pinned by its lockfile, errors on unused variables,
# with one already on main.
ESLINT_PACKAGE = Path(__file__).parent / "fixtures" / "eslint"
ESLINT = {
    ".github/quality.yml": "eslint:\n  root: web\n",
    "web/package.json": (ESLINT_PACKAGE / "package.json").read_text(),
    "web/package-lock.json": (ESLINT_PACKAGE / "package-lock.json").read_text(),
    "web/eslint.config.mjs": 'export default [{ rules: { "no-unused-vars": "error" } }];\n',
    "web/src/app.js": 'const old = 1;\nconsole.log("app");\n',
}

# A Python service checked for banned patterns, and code that decides what a person meant with a word list.
SEMGREP = {".github/quality.yml": "semgrep:\n  paths: [src]\n", "src/__init__.py": ""}
WORD_LIST = (
    'CONFIRM_WORDS = {"yes", "ok", "sure"}\n\n\n'
    "def confirmed(message_text):\n"
    "    return all(word in CONFIRM_WORDS for word in message_text.lower().split())\n"
)
LEFT_PAD = {
    "1.2.0": "sha512-OQadpCyFCT/VLniZQgym8d3/ofIJtuZyw2ibsVeIUOexKgW/osn8+mMFJbwGMPeDC4GnLzD8q115WPCDx4YRWg==",
    "1.3.0": "sha512-XI5MPzVNApjAyhQzphX8BkmKsKUxD4LdyK24iZeQGinBN9yTQT3bFlCBy/aVx2HrNcqQGsdot8ghrjyrvMCoEA==",
}


def left_pad(version):
    """web/package.json and its lockfile declaring left-pad, which no code imports."""
    package, lock = json.loads(PACKAGE), json.loads(LOCK)
    package["dependencies"] = lock["packages"][""]["dependencies"] = {"left-pad": version}
    lock["packages"]["node_modules/left-pad"] = {
        "version": version,
        "resolved": f"https://registry.npmjs.org/left-pad/-/left-pad-{version}.tgz",
        "integrity": LEFT_PAD[version],
    }
    return {"web/package.json": json.dumps(package, indent=2), "web/package-lock.json": json.dumps(lock, indent=2)}


def git(path, *args):
    identity = ["-c", "user.name=fixture", "-c", "user.email=fixture@example.com"]
    return subprocess.run(["git", "-C", str(path), *identity, *args], check=True, capture_output=True, text=True).stdout


def commit(path, files):
    """Write `files` into the repository and commit them; returns the commit."""
    for name, text in files.items():
        (path / name).parent.mkdir(parents=True, exist_ok=True)
        (path / name).write_text(text)
    git(path, "add", "-A")
    git(path, "commit", "-q", "-m", "change")
    return git(path, "rev-parse", "HEAD").strip()


def repository(base, head):
    """A git repository whose HEAD~1 holds `base` and HEAD adds `head`; returns (path, base commit)."""
    path = Path(tempfile.mkdtemp(prefix="ep-fixture-"))
    git(path, "init", "-q", "-b", "main")
    base_commit = commit(path, base)
    commit(path, head)
    return path, base_commit


def main_moved_on(base, branch, main_later, merge_ref):
    """A pull request checked out after main moved on: returns (path, event base, pull request head).

    main holds `base`, which the event recorded; the pull request branches off it and adds `branch`;
    main then gains `main_later`. With `merge_ref`, HEAD merges the pull request into main as it is
    now, as actions/checkout does. Without, HEAD is the pull request's own head after its branch
    merged main, and origin/main is fetched.
    """
    path = Path(tempfile.mkdtemp(prefix="ep-fixture-"))
    git(path, "init", "-q", "-b", "main")
    event_base = commit(path, base)
    git(path, "checkout", "-q", "-b", "pr")
    head = commit(path, branch)
    git(path, "checkout", "-q", "main")
    commit(path, main_later)
    if merge_ref:
        git(path, "merge", "-q", "--no-ff", "-m", "merge", "pr")
    else:
        git(path, "update-ref", "refs/remotes/origin/main", "main")
        git(path, "checkout", "-q", "pr")
        git(path, "merge", "-q", "--no-ff", "-m", "merge main", "main")
        head = git(path, "rev-parse", "HEAD").strip()
    return path, event_base, head


def row(markdown, name):
    """The cells of the one report table row for `name`; a second row for it is an error."""
    [line] = [line for line in markdown.splitlines() if line.startswith(f"| {name} |")]
    return [cell.strip() for cell in line.strip("|").split("|")]


def run(path, base, *command, **env):
    """Run a script in the repository as the action would; returns (exit code, output dir)."""
    out = Path(tempfile.mkdtemp(prefix="ep-out-"))
    proc = subprocess.run(
        command,
        cwd=path,
        env={**os.environ, "EP_OUT": str(out), "EP_TOOLS": TOOLS, "EP_BASE": base, **env},
        capture_output=True,
        text=True,
        check=False,
    )
    return proc, out


def gate(base, head, **env):
    path, base_commit = repository(base, head)
    proc, out = run(path, base_commit, str(SCRIPTS / "checks.sh"), "gate", **env)
    return proc.returncode, out


def result(out, check):
    findings = out / f"{check}.findings"
    return (out / f"{check}.status").read_text().strip(), findings.read_text() if findings.exists() else ""


class Gate(unittest.TestCase):
    def test_added_unused_export_fails(self):
        code, out = gate(JS, {"web/src/util.ts": UTIL + "\nexport function addedDead() {\n  return 3;\n}\n"})
        status, findings = result(out, "knip")
        self.assertEqual(code, 1, status)
        self.assertIn("web/src/util.ts:9: Unused export: addedDead", findings)

    def test_edit_beside_old_dead_code_passes(self):
        code, out = gate(JS, {"web/src/util.ts": UTIL.replace("return 1;", "return 10;")})
        self.assertIn("oldDead", (out / "knip.sarif").read_text())  # knip still reports it on the head
        self.assertEqual((code, result(out, "knip")[0]), (0, "passed"))

    def test_declared_entry_point_passes(self):
        config = "javascript:\n  root: web\n  knip:\n    entry: [src/worker.ts]\n"
        code, out = gate({**JS, ".github/quality.yml": config}, {"web/src/worker.ts": 'console.log("worker");\n'})
        self.assertEqual((code, result(out, "knip")[0]), (0, "passed"))

    def test_added_unused_file_fails(self):
        code, out = gate(JS, {"web/src/worker.ts": 'console.log("worker");\n'})
        status, findings = result(out, "knip")
        self.assertEqual(code, 1, status)
        self.assertIn("web/src/worker.ts:1: Unused file", findings)

    def test_added_unreachable_go_function_fails_for_the_configured_goos(self):
        # Built only for windows, so it is seen only when deadcode runs with the configured GOOS.
        code, out = gate(GO, {"main_windows.go": "package main\n\nfunc unreachable() {}\n"})
        status, findings = result(out, "deadcode")
        self.assertEqual(code, 1, status)
        self.assertIn("main_windows.go:3: unreachable func: unreachable", findings)

    def test_edit_of_already_unused_file_passes(self):
        base = {**JS, "web/src/legacy.ts": "// legacy helper\nconsole.log('x');\n"}
        code, out = gate(base, {"web/src/legacy.ts": "// legacy helper, reworded\nconsole.log('x');\n"})
        self.assertIn("legacy.ts", (out / "knip.sarif").read_text())  # knip still reports it on the head
        self.assertEqual((code, result(out, "knip")[0]), (0, "passed"))

    def test_added_unused_dependency_fails(self):
        code, out = gate(JS, left_pad("1.3.0"))
        status, findings = result(out, "knip")
        self.assertEqual(code, 1, status)
        self.assertIn("Unused dependency: left-pad", findings)

    def test_bump_of_already_unused_dependency_passes(self):
        code, out = gate({**JS, **left_pad("1.2.0")}, left_pad("1.3.0"))
        self.assertIn("left-pad", (out / "knip.sarif").read_text())  # knip still reports it on the head
        self.assertEqual((code, result(out, "knip")[0]), (0, "passed"))

    def test_configuration_error_fails(self):
        config = "javascript:\n  root: web\n  knip:\n    entry: 5\n"
        code, out = gate(JS, {".github/quality.yml": config})
        status, _ = result(out, "knip")
        self.assertEqual(code, 1, status)
        self.assertRegex(status, r"^failed: knip reports a configuration error: exit 2: \S")

    def test_broken_lockfile_fails(self):
        code, out = gate(JS, {"web/package-lock.json": "{\n"})
        status, _ = result(out, "knip")
        self.assertEqual(code, 1, status)
        self.assertRegex(status, r"^failed: npm ci rejects the repository's package files: exit \d+: \S")

    def test_listed_goos_report_only_functions_dead_under_all_of_them(self):
        base = {
            ".github/quality.yml": "go:\n  goos: [linux, windows]\n",
            "go.mod": GO["go.mod"],
            "main.go": "package main\n\nfunc main() { run() }\n",
            "run_windows.go": "package main\n\nfunc run() {}\n",
            "run_other.go": "//go:build !windows\n\npackage main\n\nfunc run() {}\n",
        }
        head = {  # helper is called only from the non-windows build, so it ships in linux
            "run_other.go": "//go:build !windows\n\npackage main\n\nfunc run() { helper() }\n",
            "helper.go": "package main\n\nfunc helper() {}\n\nfunc unused() {}\n",
        }
        code, out = gate(base, head)
        status, findings = result(out, "deadcode")
        self.assertEqual(code, 1, status)
        self.assertIn("helper.go:5: unreachable func: unused", findings)
        self.assertNotIn("unreachable func: helper", findings)

    def test_go_code_that_does_not_load_fails(self):
        code, out = gate(GO, {"main.go": 'package main\n\nimport _ "example.com/fixture/missing"\n\nfunc main() {}\n'})
        status, _ = result(out, "deadcode")
        self.assertEqual(code, 1, status)
        self.assertRegex(status, r"^failed: deadcode cannot load the packages \(GOOS=windows\): exit \d+: \S")

    def test_go_root_below_the_module_root_reports_its_dead_code(self):
        base = {
            ".github/quality.yml": "go:\n  root: cmd/app\n",
            "go.mod": GO["go.mod"],
            "cmd/app/main.go": "package main\n\nfunc main() {}\n",
        }
        code, out = gate(base, {"cmd/app/extra.go": "package main\n\nfunc unreachable() {}\n"})
        status, findings = result(out, "deadcode")
        self.assertEqual(code, 1, status)
        self.assertIn("cmd/app/extra.go:3: unreachable func: unreachable", findings)

    def test_go_check_in_a_symlinked_workspace_reports_dead_code(self):
        path, base = repository(GO, {"main_windows.go": "package main\n\nfunc unreachable() {}\n"})
        link = Path(tempfile.mkdtemp(prefix="ep-link-")) / "workspace"
        link.symlink_to(path)
        proc, out = run(link, base, str(SCRIPTS / "checks.sh"), "gate", PWD=str(link))
        status, findings = result(out, "deadcode")
        self.assertEqual(proc.returncode, 1, status)
        self.assertIn("main_windows.go:3: unreachable func: unreachable", findings)

    def test_build_tags_in_callers_goflags_do_not_hide_dead_code(self):
        # deadcode ignores tags in GOFLAGS, so the file list it is matched against must too.
        dead = "//go:build !foo\n\npackage main\n\nfunc unreachable() {}\n"
        code, out = gate(GO, {"main_notfoo.go": dead}, GOFLAGS="-tags=foo")
        status, findings = result(out, "deadcode")
        self.assertEqual(code, 1, status)
        self.assertIn("main_notfoo.go:5: unreachable func: unreachable", findings)

    def test_go_check_in_a_linked_worktree_reports_dead_code(self):
        # A linked worktree's .git is a file, which Go's VCS lookup walks past to the nearest .git
        # directory above it: here an empty stub that git rejects, as an agent sandbox leaves.
        path, base = repository(GO, {"main_windows.go": "package main\n\nfunc unreachable() {}\n"})
        parent = Path(tempfile.mkdtemp(prefix="ep-worktree-"))
        (parent / ".git").mkdir()
        git(path, "worktree", "add", "-q", "--detach", str(parent / "linked"))
        proc, out = run(parent / "linked", base, str(SCRIPTS / "checks.sh"), "gate")
        status, findings = result(out, "deadcode")
        self.assertEqual(proc.returncode, 1, status)
        self.assertIn("main_windows.go:3: unreachable func: unreachable", findings)

    def test_spent_time_budget_leaves_a_download_not_run(self):
        tools = tempfile.mkdtemp(prefix="ep-tools-")  # empty, so reviewdog must be downloaded
        code, out = gate(JS, {"web/src/note.ts": "x\n"}, EP_BUDGET="0", EP_TOOLS=tools)
        status, _ = result(out, "knip")
        self.assertEqual(code, 0, status)
        self.assertEqual(status, "not run: cannot install reviewdog: time budget of 0s used up")

    def test_spent_time_budget_is_neutral_and_reported(self):
        code, out = gate(
            JS, {"web/src/util.ts": UTIL + "\nexport function addedDead() {\n  return 3;\n}\n"}, EP_BUDGET="0"
        )
        status, _ = result(out, "knip")
        self.assertEqual(code, 0, status)
        self.assertRegex(status, r"^not run: .*time budget of 0s used up$")

    def test_go_mod_that_does_not_parse_fails(self):
        code, out = gate(GO, {"go.mod": GO["go.mod"] + "\nbogus directive\n"})
        status, _ = result(out, "deadcode")
        self.assertEqual(code, 1, status)
        self.assertRegex(status, r"^failed: go.mod does not parse: go.mod:\d+: unknown directive: bogus")

    def test_added_unused_python_import_fails(self):
        code, out = gate(PY, {"src/app.py": "import json\n" + PY["src/app.py"]})
        status, findings = result(out, "ruff")
        self.assertEqual(code, 1, status)
        self.assertIn("src/app.py:1: `json` imported but unused", findings)

    def test_added_undefined_python_name_fails(self):
        code, out = gate(PY, {"src/app.py": PY["src/app.py"].replace("sys.argv", "sys.argv, missing")})
        status, findings = result(out, "ruff")
        self.assertEqual(code, 1, status)
        self.assertIn("src/app.py:4: Undefined name `missing`", findings)

    def test_edit_beside_old_unused_python_import_passes(self):
        code, out = gate(PY, {"src/app.py": PY["src/app.py"].replace("import sys", "import sys  # arguments")})
        self.assertIn("`os` imported but unused", (out / "ruff.sarif").read_text())  # ruff still reports it
        self.assertEqual((code, result(out, "ruff")[0]), (0, "passed"))

    def test_added_eslint_error_fails_and_an_old_one_beside_an_edit_passes(self):
        head = {"web/src/app.js": 'const old = 1;\nconsole.log("app, edited");\nconst added = 2;\n'}
        code, out = gate(ESLINT, head)
        status, findings = result(out, "eslint")
        self.assertIn("'old' is assigned a value but never used", (out / "eslint.json").read_text())  # still reported
        self.assertEqual(code, 1, status)
        self.assertEqual(findings, "web/src/app.js:3: 'added' is assigned a value but never used. (no-unused-vars)\n")

    def test_added_staticcheck_finding_fails_and_an_old_one_beside_an_edit_passes(self):
        config = "go:\n  goos: windows\n  staticcheck: true\n"
        old = 'package main\n\nfunc main() {\n\tx := 1\n\tif x == x {\n\t\tprintln("old")\n\t}\n}\n'
        new = (
            'package main\n\nfunc main() {\n\tx := 1\n\tif x == x {\n\t\tprintln("edited")\n\t}\n'
            '\ty := 2\n\tif y != y {\n\t\tprintln("new")\n\t}\n}\n'
        )
        code, out = gate({**GO, ".github/quality.yml": config, "main.go": old}, {"main.go": new})
        status, findings = result(out, "staticcheck")
        self.assertIn("'==' operator", (out / "staticcheck.windows.json").read_text())  # still reported
        self.assertEqual(code, 1, status)
        self.assertEqual(
            findings, "main.go:9: identical expressions on the left and right side of the '!=' operator (SA4000)\n"
        )

    def test_added_shellcheck_warning_fails_but_an_added_note_or_an_old_warning_passes(self):
        base = {".github/quality.yml": "shellcheck:\n", "run.sh": "#!/bin/sh\ncd /tmp\necho start\n"}
        # deploy has no extension; its shebang makes it a shell script. Line 2 is a note (SC2086), line 3 a warning.
        head = {"run.sh": "#!/bin/sh\ncd /tmp\necho started\n", "deploy": "#!/usr/bin/env bash\necho $1\ncd /srv\n"}
        code, out = gate(base, head)
        status, findings = result(out, "shellcheck")
        self.assertIn('"file":"run.sh","line":2,', (out / "shellcheck.json").read_text())  # still reported
        self.assertEqual(code, 1, status)
        self.assertEqual(findings, "deploy:3: warning: Use 'cd ... || exit' or 'cd ... || return' in case cd fails. [SC2164]\n")

    def test_added_shellcheck_warning_in_a_file_name_with_a_space_fails(self):
        code, out = gate({".github/quality.yml": "shellcheck:\n"}, {"my script.sh": "#!/bin/sh\ncd /tmp\n"})
        status, findings = result(out, "shellcheck")
        self.assertEqual(code, 1, status)
        self.assertEqual(
            findings, "my script.sh:2: warning: Use 'cd ... || exit' or 'cd ... || return' in case cd fails. [SC2164]\n"
        )

    def test_shellcheck_skips_templates_and_excluded_paths_but_checks_other_scripts(self):
        # A string is a one-item list, and a leading **/ also matches at the root.
        config = "shellcheck:\n  exclude: '**/vendor/*'\n"
        head = {
            "deploy.sh.j2": "#!/usr/bin/env bash\necho {{ var }}\n",  # a template, not the script that runs
            "vendor/lib.sh": "#!/bin/sh\ncd /tmp\n",
            "run.sh": "#!/bin/sh\ncd /tmp\n",
        }
        code, out = gate({".github/quality.yml": config}, head)
        status, findings = result(out, "shellcheck")
        self.assertEqual(code, 1, status)
        self.assertEqual(
            findings, "run.sh:2: warning: Use 'cd ... || exit' or 'cd ... || return' in case cd fails. [SC2164]\n"
        )

    def test_added_word_list_over_a_persons_text_fails(self):
        code, out = gate(SEMGREP, {"src/bot.py": WORD_LIST})
        status, findings = result(out, "semgrep")
        self.assertEqual(code, 1, status)
        self.assertIn("src/bot.py:5: ep-lexical-intent: a word list or a word regex decides what a person meant", findings)

    def test_edit_beside_old_word_list_passes(self):
        code, out = gate({**SEMGREP, "src/bot.py": WORD_LIST}, {"src/bot.py": '"""Replies."""\n' + WORD_LIST})
        self.assertIn("ep-lexical-intent", (out / "semgrep.sarif").read_text())  # semgrep still reports it on the head
        self.assertEqual((code, result(out, "semgrep")[0]), (0, "passed"))

    def test_format_checks_on_a_persons_text_pass(self):
        checks = (
            "import re\n\n"
            'COUNTRY_CODES = {"GB", "FR", "DE"}\n\n\n'
            "def is_attachment(text):\n"
            '    return bool(re.search(r"\\.(pdf|docx|xlsx)$", text.lower()))\n\n\n'
            "def is_country(text):\n"
            "    return text.strip().upper() in COUNTRY_CODES\n\n\n"
            "def is_country_any_case(text):\n"
            "    codes = {code.upper() for code in COUNTRY_CODES}\n"
            "    return text.strip().upper() in codes\n\n\n"
            # A dict of empty accumulators is not a set, though Go's map[string]struct{} of the same shape is.
            'TOTALS = {"pending": {}, "done": {}, "failed": {}}\n'
        )
        code, out = gate(SEMGREP, {"src/forms.py": checks})
        self.assertEqual((code, result(out, "semgrep")), (0, ("passed", "")))

    def test_added_word_checks_fail_whatever_their_names(self):
        # No name says "words" or "text", and the last check's words live in another file.
        checks = (
            "import re\n"
            "from src.labels import KINDS\n\n"
            'PARTS = ("um", "uh", "er")\n'
            'ASIDE = re.compile(r"\\b(?:btw|fyi|ps)\\b")\n\n\n'
            "def kind(value):\n"
            '    if value in ("yes", "yeah", "sure"):\n'
            '        return "agree"\n'
            "    folded = {known.lower() for known in KINDS}\n"
            "    return value.lower() in folded\n"
        )
        code, out = gate(SEMGREP, {"src/kind.py": checks})
        status, findings = result(out, "semgrep")
        self.assertEqual(code, 1, status)
        self.assertEqual(
            sorted(":".join(line.split(":")[:3]) for line in findings.splitlines()),
            [
                "src/kind.py:12: ep-word-membership",
                "src/kind.py:4: ep-word-set",
                "src/kind.py:5: ep-word-search",
                "src/kind.py:9: ep-word-membership",
            ],
        )

    def test_a_machines_reply_and_a_named_format_pass(self):
        # `reply` is a mapping here: the function reads it by a string key, which text does not allow.
        checks = (
            "import json\n\n\n"
            "def read_worker(line):\n"
            "    reply = json.loads(line)\n"
            '    if "error" in reply:\n'
            '        raise RuntimeError(str(reply["error"]))\n'
            "    return reply\n\n\n"
            "def is_whole(line, rows):\n"
            "    reply = json.loads(line)\n"
            "    match reply:\n"
            '        case {"outcome": "done"}:\n'
            '            return not rows or ("shape" in reply and isinstance(reply.get("reads"), list))\n'
            "    return False\n\n\n"
            "def upload_page(replies):\n"
            "    for reply in replies:\n"
            '        yield next((step["url"] for step in reply["next"] if step["step"] == "page"), None)\n\n\n'
            "def sends(replies):\n"
            '    return [next(step for step in reply["next"] if step["step"] == "send") for reply in replies]\n\n\n'
            "def refuse(output_format):\n"
            '    return output_format is not None and output_format not in {"json", "markdown", "csv"}\n'
        )
        code, out = gate(SEMGREP, {"src/worker.py": checks})
        self.assertEqual((code, result(out, "semgrep")), (0, ("passed", "")))

    def test_words_beside_a_machines_reply_or_a_format_still_fail(self):
        # Near twins of the case above: each line decides what a person meant.
        checks = (
            "from src.words import CONFIRM_WORDS\n\n\n"
            "def agrees(reply):\n"
            '    return "yes" in reply\n\n\n'
            "def agrees_in_a_field(reply):\n"
            '    return "yes" in reply["text"]\n\n\n'
            "def agrees_after_unwrapping(reply):\n"
            '    reply = reply["body"]\n'
            '    return "yes" in reply\n\n\n'
            "def agrees_in_a_turn(reply):\n"
            '    return any(turn["said"] == "yes" for turn in reply["turns"])\n\n\n'
            "def wants_a_table(output_format):\n"
            '    return output_format.strip().lower() in ("table", "grid", "sheet")\n\n\n'
            "def agrees_formatted(formatted):\n"
            '    return formatted in ("yes", "yeah", "sure")\n\n\n'
            "def helper(reply, other):\n"
            '    return other["error"] if "sorry" in reply else None\n\n\n'
            "def confirms(reply):\n"
            '    return reply["action"].lower() in CONFIRM_WORDS\n\n\n'
            "def agrees_when_wrapped(reply):\n"
            "    if isinstance(reply, dict):\n"
            '        reply = reply["body"]\n'
            '    return "yes" in reply\n\n\n'
            "def agrees_after_a_try(reply):\n"
            "    try:\n"
            '        reply = reply.get("body", "")\n'
            "    except AttributeError:\n"
            "        pass\n"
            '    return "yes" in reply\n\n\n'
            "def agrees_as_text(reply):\n"
            '    kind = reply["kind"]\n'
            "    reply = str(reply)\n"
            '    return kind if "yes" in reply else None\n\n\n'
            "def agrees_in_a_format(format):\n"
            '    return format in ("yes", "yeah", "sure")\n\n\n'
            "def judges_a_format(self):\n"
            '    return self.reply.format not in ("nice", "good", "json")\n\n\n'
            "def agrees_in_an_item(reply):\n"
            '    for reply in reply["items"]:\n'
            '        if "yes" in reply:\n'
            "            return True\n"
            "    return False\n\n\n"
            "def agrees_in_any_item(reply):\n"
            '    return any("yes" in reply for reply in reply["items"])\n\n\n'
            "def lists_agreeing_items(reply):\n"
            '    return [1 for reply in reply["items"] if "yes" in reply]\n\n\n'
            "def agreeing_items(reply):\n"
            '    return {reply for reply in reply["items"] if "yes" in reply}\n\n\n'
            "def agrees_once_unwrapped(reply):\n"
            '    if (reply := reply["body"]) is None:\n'
            "        return False\n"
            '    return "yes" in reply\n'
        )
        code, out = gate(SEMGREP, {"src/person.py": checks})
        status, findings = result(out, "semgrep")
        self.assertEqual(code, 1, status)
        self.assertEqual(
            sorted((":".join(line.split(":")[:3]) for line in findings.splitlines()), key=lambda f: int(f.split(":")[1])),
            [
                "src/person.py:5: ep-lexical-intent",
                "src/person.py:9: ep-lexical-intent",
                "src/person.py:14: ep-lexical-intent",
                "src/person.py:18: ep-lexical-intent",
                "src/person.py:22: ep-word-membership",
                "src/person.py:26: ep-word-membership",
                "src/person.py:30: ep-lexical-intent",
                "src/person.py:34: ep-lexical-intent",
                "src/person.py:40: ep-lexical-intent",
                "src/person.py:48: ep-lexical-intent",
                "src/person.py:54: ep-lexical-intent",
                "src/person.py:58: ep-word-membership",
                "src/person.py:62: ep-word-membership",
                "src/person.py:67: ep-lexical-intent",
                "src/person.py:73: ep-lexical-intent",
                "src/person.py:77: ep-lexical-intent",
                "src/person.py:81: ep-lexical-intent",
                "src/person.py:87: ep-lexical-intent",
            ],
        )

    def test_word_added_to_an_old_multiline_word_set_fails(self):
        # The finding spans the literal and starts on its first line, which the pull request leaves alone.
        old = 'FILLER = {\n    "um",\n    "uh",\n    "er",\n}\n'
        code, out = gate({**SEMGREP, "src/words.py": old}, {"src/words.py": old.replace('"er",\n', '"er",\n    "like",\n')})
        status, findings = result(out, "semgrep")
        self.assertEqual(code, 1, status)
        self.assertIn("src/words.py:1: ep-word-set:", findings)

    def test_nosemgrep_without_a_rule_and_a_reason_fails(self):
        # semgrep honours " nosem" and " nosemgrep" in any case, on the line or alone on the line above; each
        # form below hides the word set's finding. Only the documented form passes, and a Markdown file
        # that semgrep does not scan is not read.
        hiding = ["  # nosemgrep", "  # nosem", "  # NOSEMGREP", "  # NoSem", "  # Nosemgrep", "  # nosem: ep-word-set"]
        lines = ['STATES = ("queued", "running", "done")  # nosemgrep: ep-word-set -- the job runner documents these']
        lines += [f'AGREE = ("yes", "yeah", "sure"){comment}' for comment in hiding]
        lines += ["# nosem", 'AGREE = ("yes", "yeah", "sure")']
        head = {"src/states.py": "\n".join(lines) + "\n", "src/NOTES.md": "Keep a closed set with `# nosemgrep`.\n"}
        head["src/last.py"] = 'AGREE = ("yes", "yeah", "sure")  # nosem'  # a last line without a newline
        code, out = gate(SEMGREP, head)
        status, findings = result(out, "semgrep")
        self.assertEqual(code, 1, status)
        self.assertEqual(
            sorted(":".join(line.split(":")[:3]) for line in findings.splitlines()),
            sorted(["src/last.py:1: ep-nosemgrep-form"]
                   + [f"src/states.py:{number}: ep-nosemgrep-form" for number in range(2, len(hiding) + 3)]),
        )

    def test_added_typescript_and_javascript_word_checks_fail(self):
        # Each language block has its own rule id; a bare `// nosemgrep` fails like `# nosemgrep`.
        checks = (
            'import { KINDS } from "./labels";\n\n'
            'const PARTS = new Set(["um", "uh", "er"]);\n'
            "const ASIDE = /\\b(?:btw|fyi|ps)\\b/;\n"
            'const STATES = ["queued", "running", "done"]; // nosemgrep\n\n'
            "export function kind(value: string): string {\n"
            '  if (["yes", "yeah", "sure"].includes(value.trim().toLowerCase())) return "agree";\n'
            '  if (["urgent", "asap", "today"].some((word) => value.includes(word))) return "urgent";\n'
            "  const folded = new Set(KINDS.map((known) => known.toLowerCase()));\n"
            '  return folded.has(value.toLowerCase()) ? "known" : "other";\n'
            "}\n"
        )
        head = {"src/kind.ts": checks, "src/filler.js": 'export const FILLER = ["um", "uh", "er"];\n'}
        code, out = gate(SEMGREP, head)
        status, findings = result(out, "semgrep")
        self.assertEqual(code, 1, status)
        self.assertEqual(
            sorted(":".join(line.split(":")[:3]) for line in findings.splitlines()),
            [
                "src/filler.js:1: ep-word-set-hint-js",
                "src/kind.ts:11: ep-word-membership-js",
                "src/kind.ts:3: ep-word-set-hint-js",
                "src/kind.ts:4: ep-word-search-js",
                "src/kind.ts:5: ep-nosemgrep-form",
                "src/kind.ts:8: ep-word-membership-js",
                "src/kind.ts:9: ep-word-search-js",
            ],
        )
        # A word set is a WARNING in these languages: listed for the reviewer, never a failure on its own.
        code, out = gate(SEMGREP, {"src/filler.js": 'export const FILLER = ["um", "uh", "er"];\n'})
        self.assertEqual(code, 0, result(out, "semgrep")[0])
        self.assertIn("src/filler.js:1: ep-word-set-hint-js: ", result(out, "semgrep")[1])

    def test_edit_beside_old_typescript_word_set_and_a_kept_closed_set_pass(self):
        old = 'export const FILLER = ["um", "uh", "er"];\n'
        kept = 'export const STATES = ["queued", "running", "done"]; // nosemgrep: ep-word-set-hint-js -- the job runner documents these\n'
        # Closed sets that the rules read by shape: a list of a declared type, unfolded status tests, a test file.
        closed = (
            'export const PHASES: Phase[] = ["queued", "running", "done"];\n'
            'export const ended = (job: Job) => ["failed", "done", "cancelled"].includes(job.state);\n'
            'export const live = (job: Job) => ["queued", "running", "paused"].some((s) => s === job.state);\n'
            'for (const mode of ["quiet", "loud", "off"]) if (mode === "off") break;\n'
        )
        code, out = gate(
            {**SEMGREP, "src/words.ts": old},
            {"src/words.ts": "/** Filler. */\n" + old + kept + closed, "src/words.test.ts": old},
        )
        self.assertIn("ep-word-set", (out / "semgrep.sarif").read_text())  # semgrep still reports the old set on the head
        self.assertEqual((code, result(out, "semgrep")), (0, ("passed", "")))

    def test_added_go_word_checks_fail(self):
        checks = (
            "package words\n\n"
            'import (\n\t"regexp"\n\t"strings"\n)\n\n'
            'var filler = map[string]bool{"um": true, "uh": true, "er": true}\n'
            "var aside = regexp.MustCompile(`(?i)\\b(?:btw|fyi|ps)\\b`)\n"
            'var states = []string{"queued", "running", "done"} // nosemgrep\n\n'
            "func Urgent(value string) bool {\n"
            '\tfor _, word := range []string{"urgent", "asap", "today"} {\n'
            "\t\tif strings.Contains(value, word) {\n"
            "\t\t\treturn true\n"
            "\t\t}\n"
            "\t}\n"
            "\treturn false\n"
            "}\n"
        )
        code, out = gate(SEMGREP, {"src/words.go": checks})
        status, findings = result(out, "semgrep")
        self.assertEqual(code, 1, status)
        self.assertEqual(
            sorted(":".join(line.split(":")[:3]) for line in findings.splitlines()),
            [
                "src/words.go:10: ep-nosemgrep-form",
                "src/words.go:14: ep-word-search-go",
                "src/words.go:8: ep-word-set-hint-go",
                "src/words.go:9: ep-word-search-go",
            ],
        )

    def test_edit_beside_old_go_word_set_and_a_kept_closed_set_pass(self):
        old = 'package words\n\nvar filler = []string{"um", "uh", "er"}\n'
        kept = 'var states = []string{"queued", "running", "done"} // nosemgrep: ep-word-set-hint-go -- the job runner documents these\n'
        # Unfolded equality in a range loop is a membership test of the program's tokens; a test file's words are fixtures.
        cases = (
            'func live(state string) bool {\n\tfor _, s := range []string{"queued", "running", "paused"} {\n'
            "\t\tif state == s {\n\t\t\treturn true\n\t\t}\n\t}\n\treturn false\n}\n"
        )
        code, out = gate(
            {**SEMGREP, "src/words.go": old},
            {"src/words.go": old + "\n// Filler.\n" + kept + cases, "src/words_test.go": old},
        )
        self.assertIn("ep-word-set", (out / "semgrep.sarif").read_text())  # semgrep still reports the old set on the head
        self.assertEqual((code, result(out, "semgrep")), (0, ("passed", "")))

    def test_one_pull_request_in_three_languages_keeps_every_finding(self):
        # semgrep drops a rule block's findings when another language's block shares its id and one scan reads both.
        head = {
            "src/agree.py": 'def agree(answer):\n    return answer.strip().lower() in ("yes", "yeah", "sure")\n',
            "src/aside.ts": "export const ASIDE = /\\b(?:btw|fyi|ps)\\b/;\n",
            "src/aside.go": 'package aside\n\nimport "regexp"\n\nvar aside = regexp.MustCompile(`(?i)\\b(?:btw|fyi|ps)\\b`)\n',
            "src/urgent.py": 'import re\n\nURGENT = re.compile(r"\\b(?:urgent|asap|today)\\b")\n',
        }
        code, out = gate(SEMGREP, head)
        status, findings = result(out, "semgrep")
        self.assertEqual(code, 1, status)
        self.assertEqual(
            sorted(":".join(line.split(":")[:3]) for line in findings.splitlines()),
            [
                "src/agree.py:2: ep-word-membership",
                "src/aside.go:5: ep-word-search-go",
                "src/aside.ts:1: ep-word-search-js",
                "src/urgent.py:3: ep-word-search",
            ],
        )

    def test_go_module_download_failure_is_neutral(self):
        # A required module whose host cannot resolve, fetched directly rather than through the proxy.
        head = {"go.mod": GO["go.mod"] + "\nrequire example.invalid/dep v1.0.0\n"}
        code, out = gate(GO, head, GOPRIVATE="example.invalid")
        status, _ = result(out, "deadcode")
        self.assertEqual(code, 0, status)
        self.assertRegex(status, r"^not run: cannot download the Go modules or toolchain: exit \d+: \S")

    def test_tool_error_is_neutral_and_reported(self):
        # The registry is down and nothing is cached, so npm ci cannot install a dependency.
        env = {"npm_config_registry": "http://127.0.0.1:9/", "npm_config_fetch_retries": "0"}
        code, out = gate(JS, left_pad("1.3.0"), npm_config_cache=tempfile.mkdtemp(prefix="ep-npm-"), **env)
        status, _ = result(out, "knip")
        self.assertEqual(code, 0, status)
        self.assertRegex(status, r"^not run: npm ci exit \d+: \S")


class Base(unittest.TestCase):
    """main gains an unused export and a file after the pull request opens; only its own line counts."""

    def check_only_the_pull_requests_line_counts(self, merge_ref):
        base = {**JS, ".github/quality.yml": JS[".github/quality.yml"] + "classes:\n  product: ['web/src/*']\n"}
        main_later = {
            "web/src/util.ts": UTIL + "\nexport function mainDead() {\n  return 4;\n}\n",
            "web/src/more.ts": "1\n2\n",
        }
        branch = {"web/src/index.ts": JS["web/src/index.ts"] + 'console.log("pull request");\n'}
        path, event_base, head = main_moved_on(base, branch, main_later, merge_ref)
        proc, out = run(path, event_base, str(SCRIPTS / "checks.sh"), "gate", EP_HEAD=head, EP_BASE_REF="main")
        report, _ = run(path, event_base, "python3", str(SCRIPTS / "report.py"), EP_OUT=str(out))
        self.assertIn("mainDead", (out / "knip.sarif").read_text())  # knip reports main's new dead code on HEAD
        self.assertEqual((proc.returncode, result(out, "knip")[0]), (0, "passed"))
        self.assertEqual(row(report.stdout, "product"), ["product", "1", "1", "0"])  # only the pull request's line

    def test_on_the_merge_ref(self):
        self.check_only_the_pull_requests_line_counts(merge_ref=True)

    def test_on_a_head_whose_branch_merged_main(self):
        self.check_only_the_pull_requests_line_counts(merge_ref=False)


class Audit(unittest.TestCase):
    def test_lists_an_old_word_set_in_a_file_the_gate_does_not_read(self):
        path, base = repository({**SEMGREP, "src/words.py": 'FILLER = ("um", "uh", "er")\n'}, {"src/app.py": "x = 1\n"})
        gated, out = run(path, base, str(SCRIPTS / "checks.sh"), "gate")
        self.assertEqual((gated.returncode, result(out, "semgrep")[0]), (0, "passed"))
        audited, out = run(path, "", str(SCRIPTS / "checks.sh"), "audit")  # no base commit
        self.assertEqual(audited.returncode, 0, audited.stdout)
        self.assertEqual((out / "semgrep.audit").read_text(), "src/words.py:1: ep-word-set\n")


class Report(unittest.TestCase):
    def report(self, base, head):
        path, base_commit = repository(base, head)
        _, out = run(path, base_commit, str(SCRIPTS / "checks.sh"), "gate")
        return run(path, base_commit, "python3", str(SCRIPTS / "report.py"), EP_OUT=str(out))[0].stdout

    def test_reports_proof_weight_per_class(self):
        config = "classes:\n  tests: ['tests/*']\n  product: ['src/*']\n"
        base = {".github/quality.yml": config, "src/app.py": "x = 1\n"}
        head = {"src/app.py": "x = 2\ny = 3\n", "tests/test_app.py": "a\nb\nc\n", "notes.txt": "n\n"}
        report = self.report(base, head)
        self.assertEqual(row(report, "product"), ["product", "2", "3", "1"])  # notes.txt matches no class
        self.assertEqual(row(report, "tests"), ["tests", "1", "3", "0"])
        self.assertIn("Product +3 lines against proof +3 lines (tests)", report)

    def test_a_forged_base_commit_reaches_git_as_no_option(self):
        # In a job of its own the report reads what an earlier job wrote, and that job may have run the pull request's code.
        path, base_commit = repository({**SEMGREP, "src/app.py": "x = 1\n"}, {"src/app.py": "x = 2\n"})
        _, out = run(path, base_commit, str(SCRIPTS / "checks.sh"), "gate")
        written = out / "written-by-git"
        (out / "merge_base").write_text(f"--output={written}\n")
        report, _ = run(path, base_commit, "python3", str(SCRIPTS / "report.py"), EP_OUT=str(out))
        self.assertEqual(report.returncode, 0, report.stderr)
        self.assertFalse(written.exists())
        self.assertIn("with no base", report.stdout)

    def test_a_report_without_the_gates_results_says_not_run(self):
        path, base_commit = repository({**SEMGREP, "src/app.py": "x = 1\n"}, {"src/app.py": "x = 2\n"})
        out = Path(tempfile.mkdtemp(prefix="ep-none-"))
        (out / "started").write_text("soon\n")
        (out / "budget").write_text("long\n")
        report, _ = run(path, base_commit, "python3", str(SCRIPTS / "report.py"), EP_OUT=str(out))
        self.assertEqual(report.returncode, 0, report.stderr)
        self.assertIn("Not run: the checks left no configuration.", report.stdout)
        self.assertNotIn("Not configured: no `test_jobs`", report.stdout)

    def test_a_forged_artifact_writes_only_the_results_the_report_reads(self):
        # The report job holds the token, and code of the pull request could have made the zip.
        path, base_commit = repository({**SEMGREP, "src/app.py": "x = 1\n"}, {"src/app.py": "x = 2\n"})
        root = Path(tempfile.mkdtemp(prefix="ep-job-"))
        script = root / "scripts" / "report.py"
        for file in (script, root / "artifact" / "results.zip"):
            file.parent.mkdir()
            file.write_text("untouched\n")
        with zipfile.ZipFile(root / "artifact" / "results.zip", "w") as archive:
            for name in ("x/../../scripts/report.py", "../scripts/report.py", str(script), "x/../../new", "x/ruff.status"):
                archive.writestr(name, "forged\n")
            archive.writestr("semgrep.status", "failed: 1 on added lines\n")
            archive.writestr("semgrep.findings", "src/app.py:1: from the gate job\n")
            archive.writestr("budget", "600\n")
        env = {"EP_OUT": str(root / "out"), "EP_ARTIFACT": str(root / "artifact")}
        report, _ = run(path, base_commit, "python3", str(SCRIPTS / "report.py"), **env)
        self.assertEqual(report.returncode, 0, report.stderr)
        self.assertIn("src/app.py:1: from the gate job", report.stdout)
        self.assertNotIn("Time budget unknown", report.stdout)
        self.assertEqual(script.read_text(), "untouched\n")
        self.assertEqual(
            sorted(str(file.relative_to(root)) for file in root.rglob("*") if file.is_file()),
            ["artifact/results.zip", "out/budget", "out/semgrep.findings", "out/semgrep.status", "out/started", "scripts/report.py"],
        )

    def test_an_artifact_that_cannot_be_read_says_not_run(self):
        path, base_commit = repository({**SEMGREP, "src/app.py": "x = 1\n"}, {"src/app.py": "x = 2\n"})
        root = Path(tempfile.mkdtemp(prefix="ep-job-"))
        env = {"EP_OUT": str(root / "out"), "EP_ARTIFACT": str(root / "artifact")}  # the download failed: no folder
        report, _ = run(path, base_commit, "python3", str(SCRIPTS / "report.py"), **env)
        self.assertEqual(report.returncode, 0, report.stderr)
        self.assertIn("::warning::The gate job's results could not be read", report.stdout)
        self.assertIn("### Gate: not run", report.stdout)

    def test_lockfiles_count_as_generated_even_under_a_product_glob(self):
        config = "classes:\n  tests: ['tests/*']\n  product: ['web/*']\n"
        base = {".github/quality.yml": config, "web/package-lock.json": "{\n}\n"}
        report = self.report(base, {"web/package-lock.json": '{\n  "a": 1,\n  "b": 2\n}\n', "src/app.ts": "a\nb\n"})
        self.assertEqual(row(report, "generated"), ["generated", "1", "2", "0"])
        self.assertIn("Product +2 lines against proof +0 lines", report)

    def comment(self, base, head):
        """The short form that report.py posts as the pull request comment."""
        path, base_commit = repository(base, head)
        _, out = run(path, base_commit, str(SCRIPTS / "checks.sh"), "gate")
        run(path, base_commit, str(SCRIPTS / "checks.sh"), "measures", EP_OUT=str(out))
        code = f"import sys; sys.path.insert(0, {str(SCRIPTS)!r}); import report; print(report.render()[0])"
        return run(path, base_commit, "python3", "-c", code, EP_OUT=str(out))[0].stdout

    def test_comment_drops_tables_but_keeps_the_weight_line_that_review_tooling_reads(self):
        config = "classes:\n  tests: ['tests/*']\n  product: ['src/*']\n"
        comment = self.comment({".github/quality.yml": config, "src/app.py": "x = 1\n"}, {"tests/test_app.py": "a\n"})
        self.assertNotIn("\n| ", comment)  # no table: no check configured, nothing found
        self.assertIn("\nProduct +0 lines against proof +1 lines (tests).", comment)

    def test_comment_keeps_a_failed_check_and_its_finding(self):
        comment = self.comment(PY, {"src/app.py": PY["src/app.py"].replace("sys.argv", "sys.argv, missing")})
        self.assertIn("### Gate: failed", comment)
        self.assertIn("src/app.py:4: Undefined name `missing`", comment)
        self.assertNotIn("| not configured |", comment)

    def test_comment_keeps_a_partial_read_and_names_the_file(self):
        comment = self.comment(PY, {"src/bad.py": "def broken(:\n"})
        self.assertIn("partial, could not read src/bad.py", comment)
        self.assertNotIn("Nothing found by jscpd, vulture", comment)


if __name__ == "__main__":
    unittest.main()
