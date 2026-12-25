# Engineering practices

The practices Hugo's agents follow in every repository, what enforces each one, and what that
enforcer costs when it fires wrongly. Agent instructions link this file instead of restating it.
Cite a practice by its ID (for example, "T3") in reviews and pull requests.

**Enforcers**

- **gate**: a check fails the pull request or refuses the merge.
- **report**: the [quality action](README.md) measures it in the Quality report on every pull request.
  Nothing fails; the reviewer must answer it or say why not.
- **review**: a row the independent reviewer checks.
- **test**: a test in the repository that owns the practice fails. It runs wherever that repository runs
  its suite.
- **instruction**: agent instructions only.

A practice whose only enforcers are review or instruction is listed under [Gaps](#gaps).

## Tests

| ID | Practice | Source | Enforcer | Prevents | Wrong-fire cost | Who pays |
|---|---|---|---|---|---|---|
| T1 | A test names the realistic failure only it catches. No such failure, no test. | [Hugo 10-01]; [Vocke], avoid test duplication | review; report (proof weight) | Tests that add runtime and upkeep but catch nothing another test or check does not | The author states a needed test's failure in one line | Author agent, minutes |
| T2 | Test what someone depends on: user-visible behaviour, auth, tenant isolation, money, stored data, through public interfaces. Not markup bytes, call order or private helpers. | [Hugo 10-01]; [SWE 12], test via public APIs, test state not interactions; [Beck], structure-insensitive; [Vocke], test observable behaviour | review | Tests that break on harmless refactors and miss real regressions | A test of a genuinely tricky internal is questioned; the author says why it earns its place | Author agent, minutes |
| T3 | One case per behaviour that differs. Parametrise only where the code branches. | [Hugo 10-01]; [SWE 12], test behaviours, not methods | review; report (proof weight) | Cases and fixtures multiplied across combinations | A real branch loses its case; the reviewer restores it | Reviewer, minutes |
| T4 | The pyramid: a few end-to-end tests, each driving one whole user workflow through every layer and naming it; integration tests at the boundaries (API, database, auth, tenant); unit and contract tests where logic branches. No ratio is enforced. | [Vocke]; [SWE 11], test sizes; [SWE 14]; [Hugo 10-01] | report (test runtime against main); review (a new end-to-end test names its workflow) | Slow suites built from tests at the wrong level | Runner noise reads as a slowdown; the reviewer checks the median and the run count | Reviewer, minutes |
| T5 | A test exercises real code and asserts something a realistic defect would change. Prefer real implementations to mocks. | [Hugo 10-01]; [SWE 13], prefer realism over isolation | review | Tests that pass whatever the code does | A justified mock (network, clock) is questioned; the author names the reason | Author agent, minutes |
| T6 | DAMP in tests: each test reads on its own; repeat setup rather than hide its meaning in shared helpers. | [SWE 12], DAMP, not DRY; [Beck], readable | instruction; review | Tests whose meaning lives several files away | Duplicate test code appears in the report (C2) and is accepted, not deduplicated | Reviewer, seconds |
| T7 | "Nothing changes" means it works the same: prove a port or refactor by its workflows and data, not by snapshots of its output. | [Hugo 10-01] | review | Byte-for-byte snapshot suites that outweigh the change | A snapshot that pins a real contract (a wire format) is questioned; the author names the contract | Author agent, minutes |
| T8 | Coverage percentages gate nothing. | [Fowler]; [SWE 11], code coverage; [Hugo 10-05] | review (a new threshold is refused) | Tests written to execute lines rather than catch failures | None from the rule; a coverage drop goes unflagged, and T1 to T5 carry the judgement | Nobody |

## Code

| ID | Practice | Source | Enforcer | Prevents | Wrong-fire cost | Who pays |
|---|---|---|---|---|---|---|
| C1 | No new dead code: no unused file, export or dependency (TS/JS), no unreachable function (Go), and no unused import or variable, undefined name or redefinition (Python) on the lines a pull request adds. | [Hugo 10-05] | gate (knip, deadcode, ruff's F rules on added lines); report (vulture for unreferenced Python definitions) | Dead weight that the 2026-10-05 audit removed by the thousand lines | An entry point the tool cannot see (framework file, dynamic dispatch) blocks the PR until an ignore entry lands in `.github/quality.yml`, where review sees it. Editing the declaration line of an export, function or import that was already unused also fails; the remedy is deleting it | Author agent, minutes |
| C2 | DRY of knowledge in product code: one source for each rule, value or vendored file. A second copy needs an import, generator or dependency that keeps it in step, or names the change that deletes it. | [PragProg], DRY is about knowledge; [Hugo 10-01] | report (jscpd duplicate code, exact token clones, on added lines); review | Copies that drift apart | jscpd flags copies that encode different knowledge (boilerplate, DAMP tests); the reviewer dismisses it (see C3, T6) | Reviewer, seconds |
| C3 | Prefer duplication over the wrong abstraction. Do not merge code that merely looks alike; inline an abstraction that has grown a parameter per caller. | [Metz] | review | Shared helpers bent to fit every caller | Real shared knowledge stays duplicated; the test is whether the copies encode the same rule (C2) | Reviewer, minutes |
| C4 | Copying is not a justification, and new code sets the pattern the next change copies. Name an unsound existing pattern and propose a better shape. | [Hugo 10-01] | instruction; gate (C6, for the patterns copied most); audit (`checks.sh audit` lists the old instances a change must not copy) | Unsound patterns spreading by imitation | The author spends minutes on a pattern that was fine, or keeps a closed set with a reason | Author agent, minutes |
| C5 | No new lint findings on the lines a pull request adds: no ESLint error under the repository's own config, no staticcheck finding (Go), no ShellCheck warning or error in a changed shell script. Each linter is turned on per repository in `.github/quality.yml`. | [Hugo 10-06] | gate (ESLint, staticcheck, ShellCheck on added lines) | ESLint: code that breaks the rules the repository's own config sets. staticcheck: Go bugs (ignored errors, impossible conditions, misused standard library calls) and needless complexity. ShellCheck: quoting, word-splitting and portability bugs in the scripts that build, deploy and operate the product | A rule the team disagrees with, or a check that misreads the code, blocks the PR until a disable comment or config entry lands, where review sees it. Editing a line that already had a finding also fails; the remedy is fixing that line. ShellCheck notes and style findings (such as SC2086 quoting) do not count unless `shellcheck.args` lowers the severity | Author agent, minutes |
| C6 | Code does not decide what a person meant with a word list or a word regex, does not read a generated structured language (SQL, HTML, XML) with a regex, and does not fix in code knowledge that is or will become configurable or evolving (stages, statuses, entity or relation types, domain vocabularies). A check of a field's format and a closed machine format are fine. | [Hugo 10-07] | gate (semgrep, `rules/banned-patterns.yml` plus the repository's own rules, on added lines: a set, search or membership test of three or more words whatever the names, in Python, TypeScript, JavaScript and Go (no membership test in Go); in Python, a word list over a value named for a person's text and a regex over SQL or markup; and a `nosemgrep` comment without a rule and a reason); audit (`checks.sh audit` lists every old instance); review (each `nosemgrep: <rule> -- <reason>` comment) | Word lists that miss phrasings and grow one case at a time, regexes that break when a model's output changes shape, values a customer cannot change without a deploy | A closed set (a grammar's operators, a provider's enum, a format) fails the line that adds it until the author keeps it with a reason that review accepts. Audits find many word sets and membership tests to be closed sets, so in TypeScript, JavaScript and Go a word set is a warning for the reviewer | Author agent, minutes; reviewer, seconds per reason |

## Weight and tooling

| ID | Practice | Source | Enforcer | Prevents | Wrong-fire cost | Who pays |
|---|---|---|---|---|---|---|
| W1 | Weight is a finding: report a diff's product lines against its proof (tests, fixtures, evaluation, tooling, scripts, specs). Proof that outweighs the product it covers needs a reason. | [Hugo 10-01] | report (proof weight per path class); review (the reviewer names the failures the extra proof catches, or blocks it) | Proof growing faster than the product it protects | A proof-heavy change that is right (tests for untested auth code) needs a one-line reason | Author agent, minutes |
| W2 | Tooling earns its place: a custom lint, validator, harness or generator needs a problem an off-the-shelf tool or a line of config cannot solve. | [Hugo 10-01] | review | Tooling larger than what it checks | A needed tool is questioned; the author names the off-the-shelf options it beats | Author agent, minutes |
| W3 | Answer a finding by simplifying first: ask whether the mechanism it guards should exist before adding a guard. Deleting a test, harness or control that protects nothing is legitimate work. | [Hugo 10-01]; [Hugo 09-04] | instruction; review | Each finding answered with one more guard | A guard that was needed is removed; review of the deletion catches it | Reviewer, minutes |

## Controls

| ID | Practice | Source | Enforcer | Prevents | Wrong-fire cost | Who pays |
|---|---|---|---|---|---|---|
| K1 | Before adding a gate, refusal, required approval or fail-closed branch, state what it prevents, what it costs when it fires wrongly, and who pays. A control that needs a human names why automation cannot do it. | [Hugo 09-04] | review | Controls whose wrong fires cost more than what they prevent | The author writes three lines for an obvious control | Author agent, minutes |
| K2 | Never gate the internal on the external: a third party's requirement may gate what that party controls, never Hugo's own users, admission or releases. | [Hugo 09-04] | instruction | Releases blocked on another organisation's process | None | Nobody |
| K3 | Fail closed where an unexpected state means something is wrong (parsers, authentication, money, schema validation), not where the environment is eventually consistent (Kubernetes, cloud APIs, network-fetched tools). | [Hugo 09-04] | instruction; review | Outages and normal drift turned into merge or deploy freezes | A real fault passes as drift; monitoring, not the gate, catches it | Hugo, when it surfaces |
| K4 | Size governance to blast radius. Removing a control is legitimate work, argued with the same evidence as adding one. | [Hugo 09-04] | instruction | Controls that only ratchet up | None | Nobody |

## Design

| ID | Practice | Source | Enforcer | Prevents | Wrong-fire cost | Who pays |
|---|---|---|---|---|---|---|
| S1 | Give each module, service and role one job, and keep a change to one job from reaching into another's. | [Hugo 11-06] | instruction; review | Changes that leak across owners, so one fix breaks another's work and no owner sees the whole of a job | A change that is truly cross-cutting is questioned; the author names why it spans owners | Author agent, minutes |
| S2 | Put powerful machinery behind a simple interface: a person-facing interface takes a plain-language request and works; an agent-facing interface is one obvious operation. Hide intermediate steps and leftovers unless the person must act on them; an unknown, partial or failed outcome stays visible. | [Hugo 11-06] | instruction; review | People and agents overloaded with internal steps: on 2026-11-06 a successful hosted import told its user that thousands of upload copies were still staged and asked whether to discard them | A detail the user needs is hidden; review or the first user question restores it | Reviewer, minutes |

## Delivery

| ID | Practice | Source | Enforcer | Prevents | Wrong-fire cost | Who pays |
|---|---|---|---|---|---|---|
| D1 | Every merge has an independent review: a reviewer that did not author the change and reads the Quality report. | [Hugo delivery]; [SWE 9] | gate (the yadm merge guard requires an independent approval note) | Self-reviewed merges | A trivial change waits for a reviewer lane | Orchestrating agent, minutes |
| D2 | Merges wait for the repository's own CI: every GitHub Actions check on the head concluded success, skipped or neutral. Failed and cancelled refuse; pending refuses unless the approval note says `CI unavailable: <reason>`. Other apps' checks are not read. | [Hugo 10-05] | gate (the yadm merge guard) | Merging untested or failing code, as after a cancelled run on 2026-10-05 | A queued run makes an agent wait; with no runner online, the escape line is visible on the PR and counted by the weekly audit | Merging agent, minutes |
| D3 | A pull request's required checks run one fast tier on the lowest supported runtime. The full tier (every runtime and the long measurement suites) runs on `main`, on a schedule or on dispatch. A release reuses a successful full run of its exact tree; a red or missing full run blocks the release. A check that protects users, data or releases moves to `main` or the release, never out of CI, and the author names each move in the pull request. | [Hugo 10-30] | review | Pull requests that wait on the full tier. On one repository, the median time from run creation to the required check went from 10 minutes (n=297) to 99 (n=47) when every ready pull request ran the full tier. Median cost went from 128 to 753 runner-minutes per run (2026-10-23 to 2026-10-30) | A failure that only the full tier catches reaches `main` and is fixed there. From 2026-10-28 to 2026-10-30, 5 of 15 failures of required pull-request checks came from the full tier only | The next author on `main`, minutes to hours |
| D4 | An advisory job runs in its own workflow, never in a run that release evidence waits on. A run completes only when all its jobs finish. | [Hugo 10-30] | review | Releases that wait on advisory jobs: on one repository, a full run passed its required check and then ran 21 more minutes for advisory jobs before release evidence could use it (2026-10-30) | The moved job loses the setup and outputs it shared with the run it left, and repeats them at its own cost | Owner of the measurement, minutes |
| D5 | Judge a CI speed change by the time from run creation to the required check, queue included, beside runner-minutes per run and runs per day. Job execution time alone misleads when runners share a concurrency cap. | [CI 10-31] | instruction | Speed changes judged by job time while the queue dominates. On one repository, a full run's longest job took 14 minutes and its required check finished after 40. After a 75% cut in median per-run cost, run volume kept the median at 34 minutes (n=119) | Queue time set by unrelated load hides a real saving or blames the change; runner-minutes per run show the change's own effect | Author agent, minutes |
| D6 | Sessions work on their own and stop only for a decision, approval or credential that only Hugo holds. They rule on routine, reversible choices and record each ruling. Write a question to Hugo as one plain sentence that says what Hugo decides and what each option does. | [Hugo 11-06] | instruction | Work that stalls overnight on questions an agent could answer, and questions Hugo cannot read without the session's context | A session rules on a choice Hugo wanted to make; the recorded ruling lets Hugo reverse it | Hugo, minutes |
| D7 | Evaluate in small rounds that each change one thing and give a solid signal: a per-case comparison with its confidence interval; an interval that includes zero is no change. Scale only after the approach is shown to work. | [Hugo 11-06]; [Hugo measurement] | instruction; review | Large runs that cannot say which change moved the result, and spend on approaches not yet shown to work | A question that needs a large sample is held to small rounds; the author names the sample size it needs | Author agent, minutes |

## Agent harness

These practices govern the instructions, skills, hooks and launchers that agents run under.

| ID | Practice | Source | Enforcer | Prevents | Wrong-fire cost | Who pays |
|---|---|---|---|---|---|---|
| A1 | Keep the text that loads on every request lean. Say when and why a rule applies, not a fixed procedure. Text that only some requests need loads on its own trigger: a skill, a document a rule points to, a hook or a tool result. | [Unhobbling] | test (the harness measures its always-loaded text against a size budget in its config; a raise edits the config with a one-line reason) | Instructions that grow a rule per incident and cost every request in tokens and attention | A rule that must load everywhere, such as a guard on live systems, needs a budget raise and its reason | Author agent, minutes |
| A2 | No boosters: no all-caps emphasis words (`MUST`, `IMPORTANT`, `CRITICAL`, `NEVER`) or booster headings in always-loaded instructions and agent guidance. Give the reason instead. | [Unhobbling] | test (scans the always-loaded files, skill descriptions and agent guidance) | Current models over-apply emphasised rules; the article measured "be extra careful" at 11% more cost | A literal token in capitals is reworded | Author agent, seconds |
| A3 | One completion check at the end of the work. An added verification instruction or intermediate review step needs a measured result or a recorded failure as its reason. | [Unhobbling] | review (a line in the reviewer brief; without the reason it blocks) | Rituals that cost without gain: the article measured a per-step reviewer at 89% more cost with no accuracy gain | A needed check waits until its failure is recorded | Author agent, minutes |
| A4 | Delegation is the model's call when it pays. Instructions never make delegation mandatory, except where the delegate supplies independence, such as a blind reviewer or critic. | [Unhobbling] | review (a line in the reviewer brief) | Mandatory delegation: the article measured it at 55% more cost | A delegation rule that paid is argued again with a measurement | Author agent, minutes |
| A5 | Remove a rule written for an older model once current models no longer show the failure it guards. | [Unhobbling]; K4 | none | Rules that only accumulate | A rule still needed is removed; its failure returns and is recorded (A3) | Next author, minutes |
| A6 | Give agents real resource signals: the actual deadline and limits, stated once. A usage line is information, never a countdown that pushes an early stop. | [Unhobbling] | test (lane prompts carry the deadline; the removed countdown phrases stay out of usage lines) | Work cut short or skipped under countdown pressure | None from the rule; a reworded countdown passes the test | Nobody |
| A7 | An unattended run can report a problem: a lane that cannot finish writes a blocked status with its cause, and the launcher records the run as blocked, never as a pass. | [Unhobbling] | test (one per lane launcher) | Unattended runs that fail silently or report a stuck run as done | A lane that marks itself blocked wrongly ends as blocked; the owner reads the cause | Owner of the run, minutes |
| A8 | Change instructions by before and after: run the same realistic prompts against the old and the new instruction text on the same model, and compare what each loads and does. | [Unhobbling]; D7 | none (a budget raise under A1 must name its reason) | Moved or removed rules that no longer load when their trigger comes up | A few headless runs on a subscription; they show only gross misses | Author agent, minutes |
| A9 | A tool, skill or hook carries only text that its own trigger needs. Text that loads unchanged on every request is an instruction under another name and lives with the instructions (A1). | [Unhobbling]; S2 | instruction | Tool and skill descriptions that bloat every request | A description that needs more context is questioned; the author moves the rest to the tool's own documentation | Author agent, minutes |

## Gaps

These practices have no automated enforcer; they rely on the author and the independent reviewer.

- **Review, with or without an instruction:** T1, T2, T3 (proof weight hints at T1 and T3 but cannot
  judge them), T5, T6, T7, T8, C3, W2, W3, K1, K3, D3, D4, S1, S2, D7, A3, A4.
- **Instruction only:** K2, K4, D5, D6, A9.
- **No enforcer yet:** A5 and A8. No instruction or check carries them; agents follow them only when an author applies them.
- **Partly covered:** C1 does not catch a callee left dead when a pull request removes its caller in another
  file; the monthly gardener sweeps that. For Python the gate covers ruff's F rules only; unreferenced
  definitions are the vulture measure, which a reviewer judges.
- **Partly covered:** C4 is gated only for the patterns C6 names. C6's word set and word search rules read
  Python, TypeScript, JavaScript and Go, its word membership rule all but Go, and its other rules Python
  only. Its word rules miss words held in a dict or object, a default argument or a prompt string; a
  chain such as `x == "a" or x == "b"`, and a `switch` over word cases; a Python `for` statement over
  words; in TypeScript, JavaScript and Go, a membership or equality test of a value that is not folded
  first (Go's `slices.Contains`, an unfolded `==` in a loop); in TypeScript, a list declared with a type
  other than `string`; in TypeScript, JavaScript and Go, word lists in test files; a verbose-mode or capitalised
  regex, or one built with `"|".join(...)`; a word added to an old loop's word literal on a line other
  than its test; and a word list that also holds a key, code, digit or capital. One or two words are
  found only in a Python value named for a person's text, and not when a function uses that name both as
  text and as a mapping, nor in a field such as `status` or `action` that holds a person's words. Review
  covers the rest.

An automated enforcer for a gap is welcome when it passes K1: what it prevents must outweigh what its
wrong fires cost.

## Changing this registry

A practice and its enforcer change in the same pull request. The `v1` tag moves only after this
repository's CI passes on `main` (see the [README](README.md)).

## Sources

- [Vocke]: Ham Vocke, [The Practical Test Pyramid](https://martinfowler.com/articles/practical-test-pyramid.html),
  martinfowler.com, 2018. Many fast unit tests, fewer integration tests at the boundaries, very few
  end-to-end tests for the journeys that carry the product's value; test observable behaviour, not
  internal structure; push each test as far down the pyramid as it can go and avoid duplicating it at
  higher levels.
- [SWE 9], [SWE 11], [SWE 12], [SWE 13], [SWE 14]: Titus Winters, Tom Manshreck, Hyrum Wright,
  [Software Engineering at Google](https://abseil.io/resources/swe-book), O'Reilly, 2020. Chapters
  [9, Code Review](https://abseil.io/resources/swe-book/html/ch09.html);
  [11, Testing Overview](https://abseil.io/resources/swe-book/html/ch11.html) (test sizes and scope, code coverage);
  [12, Unit Testing](https://abseil.io/resources/swe-book/html/ch12.html) (test via public APIs, test state
  not interactions, test behaviours not methods, DAMP not DRY);
  [13, Test Doubles](https://abseil.io/resources/swe-book/html/ch13.html) (prefer realism over isolation);
  [14, Larger Testing](https://abseil.io/resources/swe-book/html/ch14.html).
- [Beck]: Kent Beck, [Test Desiderata](https://testdesiderata.com/), 2019. The properties good tests trade
  off, among them behavioural (fail when behaviour changes), structure-insensitive (survive refactoring)
  and readable.
- [Metz]: Sandi Metz, [The Wrong Abstraction](https://sandimetz.com/blog/2016/1/20/the-wrong-abstraction), 2016.
  Duplication costs less than an abstraction that no longer fits; when one has grown conditionals per
  caller, inline it and start again.
- [PragProg]: Andrew Hunt and David Thomas,
  [The Pragmatic Programmer, 20th anniversary edition](https://pragprog.com/titles/tpp20/the-pragmatic-programmer-20th-anniversary-edition/),
  2019, topic 9 "DRY: The Evils of Duplication". DRY concerns knowledge and intent, not identical-looking code.
- [Fowler]: Martin Fowler, [TestCoverage](https://martinfowler.com/bliki/TestCoverage.html), 2012. Coverage
  helps find untested code; as a numeric target it says little about how good the tests are.
- [Unhobbling]: "Unhobbling agent harnesses", claude.dev, 2026-12-08. Structure written for older
  models costs newer ones accuracy and money: verification rituals, intermediate review steps, fixed process
  guidance, mandatory delegation, boosters, hidden resource signals, and unattended runs with no way to report
  a problem.
- [Hugo 10-01]: Hugo's engineering rules, 2026-10-01, "Tests and tooling must justify themselves".
- [Hugo 09-04]: Hugo's engineering rules, 2026-09-04, "Controls must justify themselves".
- [Hugo 10-07]: Hugo's ruling, 2026-10-07, after two reviewed changes copied word lists and regexes over SQL and
  HTML: ban them or restrain them hard. Context decides: a format check or a closed machine format is fine.
- [Hugo 10-05]: Hugo's ruling, 2026-10-05, after the audit of every repository: dead-code gate, no coverage
  gates, merges wait for their own CI.
- [Hugo 10-06]: Hugo's approval, 2026-10-06, of automatic checks across all repositories: linters on added lines join the gate.
- [Hugo delivery]: Hugo's delivery rules: author-independent review during implementation and before merge.
- [Hugo 10-30]: Hugo's ruling, 2026-10-30, after full CI on every ready pull request made verdicts take over an
  hour: pull requests get one fast tier, full coverage runs on `main` and supplies release evidence, and
  expensive measurement runs move to a nightly schedule so that they stop holding up pull requests and
  releases.
- [Hugo 11-06]: Hugo's rulings, 2026-11-06: separate concerns and responsibilities; keep the interface simple for people
  and agents over powerful machinery; sessions work on their own and ask only what Hugo must decide, in plain words;
  evaluate in small rounds that still give a solid signal.
- [Hugo measurement]: Hugo's measurement rules: small rounds that each teach something, per-case comparison with a
  confidence interval, one blind held-out run decides a switch.
- [CI 10-31]: GitHub Actions jobs API measurements of one repository's CI, 2026-10-16 to 2026-11-01, before
  and after the [Hugo 10-30] change.
