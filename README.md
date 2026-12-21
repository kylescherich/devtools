# repo-xray

A static, read-only overview of an unfamiliar Python repository as a single HTML file.

## Install

```bash
uv tool install --editable .
```

## Usage

```bash
repo-xray <path> [--output FILE] [--format html|md] [--max-files N] [--no-docstrings]
```

**Arguments:**
- `<path>` — Path to the repository to analyze
- `--output FILE` — Output file path (default: `<repo-name>-xray.html` in current directory)
- `--format html|md` — Output format: HTML (default) or Markdown
- `--max-files N` — Maximum number of files to process (default: 2000)
- `--no-docstrings` — Omit docstrings from the report

**Exit codes:**
- `0` — Success
- `2` — Usage error or output path is inside the target
- `3` — Target is unreadable or has too many files

## Import checks (`--cycles`, `--boundaries`)

```bash
repo-xray <path> --cycles [--boundaries [--independent PKG,PKG]] [--format text|md|json] [--max-files N]
```

With `--cycles` and/or `--boundaries`, repo-xray writes no report file. It
prints the checks to stdout (`--format text`, the default, `md` or `json`;
`html` and `--output` are usage errors) and exits as below.

- `--cycles` lists each import cycle once, as the shortest loop through a
  module, starting at its smallest module name, with `file:line` of each edge.
- `--boundaries` checks independent packages: any import from a module of one
  listed package into a module of another listed package is a violation,
  shown with `file:line`. A package may import itself; packages not on the
  list may import listed ones and be imported by them. The list comes from
  `--independent pkg_a,pkg_b`, or else from the root pyproject.toml:

  ```toml
  [tool.repo-xray]
  independent = ["pkg_a", "pkg_b"]
  ```

  `--independent` without `--boundaries` is a usage error. A missing,
  malformed or invalid `[tool.repo-xray]` table is exit 2; the message names
  the file only and never quotes its content. Listed packages with no module
  in the repo are shown as "Not found" and do not change the exit code.

What counts as an import edge:
- Absolute and relative imports (level resolved) that land on a module of
  the repo. `from pkg import name` is an edge to `pkg.name` if that module
  exists, else to `pkg`; `import a.b.c` is an edge to the longest module
  prefix that exists.
- Imports inside functions and inside `try` blocks count, because they run.
- Imports under `if TYPE_CHECKING:` / `if typing.TYPE_CHECKING:` are listed
  separately and never count for cycles or rules (their `else:` branch counts).
- Standard-library names (`sys.stdlib_module_names`) are never internal, even
  if a repo module shadows one (for example a top-level `string.py`).
  Third-party imports are ignored. A module importing itself is not a cycle.
- The same files are scanned as for the report (same skipped directories,
  symlinks, size limit and `--max-files`).

**Exit codes with `--cycles` / `--boundaries`** (when several apply, the
leftmost wins: 2 > 4 > 1 > 0):
- `0` — no cycle and no violation
- `1` — at least one cycle (with `--cycles`) or violation (with `--boundaries`)
- `2` — usage error, or a missing, malformed or invalid `[tool.repo-xray]`
- `4` — target unreadable or has too many files

## What it reads

It reads .py files and the [project.scripts] table of the root pyproject.toml, nothing else. With `--boundaries` and no `--independent`, it also reads the [tool.repo-xray] table of that file.

repo-xray never runs or imports code from the target repository.

Symlinks and Windows junctions are not followed.

.py files over 1 MB, files with syntax errors, and non-UTF-8 files are listed under "Skipped / not parsed".

## What the report contains

Names, signatures and the first docstring line (optional; --no-docstrings leaves it out). Never full source or string literals.

The report includes:
- Module structure and package hierarchy
- Classes with their bases and methods
- Functions with their signatures
- Import relationships (internal and external)
- Entry points (console scripts and `if __name__ == "__main__"` blocks)
- Test modules with inferred targets
- Dependency graph (HTML format only, for repos with ≤150 non-test modules)

## Limits

Static analysis only. Test targets are statically inferred. Dynamic and optional imports are listed, not guessed.

# loglens

Summarises text and JSONL log files (optionally gzipped) into grouped,
redacted findings: which errors and warnings happened, how often, when, and
where they spiked. Standard library only; Python 3.11 and 3.12.

## Usage

```bash
loglens FILE [FILE ...] [--format text|md|html] [--output PATH [--force]]
        [--bucket auto|1m|5m|15m|1h|6h|1d] [--context N] [--raw]
        [--input-format auto|text|jsonl] [--year YYYY] [--field NAME=KEY]
        [--max-bytes N] [--max-lines N]
```

Examples (synthetic file names):

```bash
loglens app.log                                  # text report on stdout
loglens app.log worker.log.gz events.jsonl       # merged into one timeline
loglens app.log --format html --output ~/reports/app.html
loglens syslog.1 --year 2026 --bucket 15m --format md
loglens app.log --context 3                      # neighbours of each incident
loglens app.log --context 3 --raw                # plus redacted raw messages
loglens export.log --input-format jsonl --field message=text --field ts=when
```

Every report has the same sections in all three formats: a header (files and
sizes, lines read, entries, untimed entries, invalid JSONL lines, replaced
non-UTF-8 bytes, sampling, syslog year, bucket size, raw lines on/off,
redaction on), a one-sentence summary, warnings, the groups table, the timeline,
spikes, the incident view (the top 5 WARNING+ groups by count; INFO and
DEBUG groups appear only in the groups table) and, only with `--raw`,
examples.
Syslog lines: a `host app[pid]:` or `host app:` header right after the
timestamp is taken out of the message before grouping, so the same error from
several hosts is one group; the incident view lists each group's hosts and
apps (count and up to 3 names, e.g. `hosts: 2 (web1, web2)  apps: 1 (nginx)`).

Timeline bounds: `--bucket auto` picks the smallest size giving at most 200
buckets; an explicit `--bucket` giving more than 2,000 buckets is refused with
exit 2 and the message names the smallest size that fits. Entries more than
30 days before or after the median timestamp are outliers: they still count
in their groups, but are left off the timeline, its span and spike detection,
and the warnings section reports them ("none" when there are none). Runs of 5
or more buckets without WARNING+ events are shown as one "... N empty buckets
..." line (one row in HTML).

Reports are reproducible: the same inputs and arguments (including `--year`)
give byte-identical output; the current date or time never appears.

## Privacy defaults

- No raw log line is printed unless you pass `--raw`. The default report shows
  signatures: messages with numbers, IDs, IPs, paths, URLs, e-mails and quoted
  strings replaced by placeholders such as `<n>` and `<path>`.
- Everything printed or written passes through one redaction function, with no
  way to turn it off (the report header always says `redaction: on`); it also
  applies under `--raw`. See "What is redacted" below.
- Control characters and bidi overrides in log text are shown as `\xNN` /
  `\uXXXX`; in text and Markdown a literal backslash from the log is shown
  doubled (`\\`), so a typed `\x1b` reads `\\x1b` and only a real control
  reads `\x1b`; Markdown and HTML are escaped; the HTML report has no scripts,
  links or event handlers.
- Inputs are only read: never through a symlink, and never written.
  `--output` refuses an existing file (unless `--force`), any symlink, and the
  directory of any input file (so `loglens app.log --output report.txt` run
  next to `app.log` is refused; write elsewhere). No network, no subprocess,
  no tailing.

### What is redacted (the privacy boundary)

Log Lens redacts:

- credentials and secrets: values of labelled keys, known provider token
  shapes, auth headers, URL passwords, PEM blocks and JWTs;
- session material: cookies, session ids, CSRF/refresh tokens, client secrets;
- e-mail addresses;
- payment card numbers (13-19 digits passing the Luhn check);
- values of explicitly labelled personal fields (`phone`, `tel`, `mobile`,
  `dob`, `birth_date`, `ssn`, `patient_id`, `member_id`, `customer_id`, `mrn`).

Provider tokens are also recognised when glued to a name with `_`
(`key_<token>`, `test_with_<token>`) (BRIEF-DEVWS-025).

It does **not** promise general PII redaction: free-text names and postal
addresses are not detected. Do not run Log Lens on logs you would not show in
a terminal.

Details:

- Keys (`key=v`, `key: v`, `"key": "v"`, `'key': 'v'`; case-insensitive) are
  matched by name: any identifier containing `password`, `passwd`,
  `passphrase`, `secret`, `token`, `api_key`/`apikey`, `credential`,
  `private_key`, `access_key`, `account_key` or `signature`
  (`AWS_SECRET_ACCESS_KEY=`, `refresh_token=`, `AccountKey=`). The short
  words `pass`, `pwd`, `sig` and `auth` count only as a whole name component
  (`db_pass=`, `dbPass=`, `X-Auth:`, `sas_sig=`, but not `bypass=`,
  `oauth_state=`, `design=`, `signal=`). Names that merely contain a word are
  redacted too, so `tokens: 5` becomes `tokens: <redacted>`.
- Multi-word values: for names containing `password`, `passwd`,
  `passphrase`, `secret` or `credential`, and for the personal fields, an
  unquoted value runs to the end of the line or to the next ` key=`,
  `, key=`, `; key=` or `&key=` field: `password=a b c user=bob` becomes
  `password=<redacted> user=bob`. Spoken forms `password is X`, `password was
  X`, `passphrase is X`, `credentials were X` redact the next word (also
  "password is incorrect"; keep-words below stay).
- Session material: names containing `csrf`, `xsrf` or `cookie`; `session`
  and `sid` as the whole name or its last component (`session_id`,
  `jsessionid`, `user_session`, `connect.sid`; not `session_count`,
  `sessions`, `sidebar`). `Cookie:`, `Set-Cookie:` and `cookie=` values are
  redacted to the end of the line.
- Card numbers: 13-19 digits, as one run or in groups with one consistent
  space or dash (4-4-4-4, 4-6-5, ...), first digit 2-6, passing the Luhn
  check and not touching another digit or a letter. Other long numbers
  (ids, epoch-millisecond timestamps) are kept.
- Labelled personal fields: `phone`, `tel`, `mobile`, `dob`, `birth_date`,
  `ssn`, `patient_id`, `member_id`, `customer_id`, `mrn`, `telephone`,
  `date_of_birth`, as a whole name component anywhere in the name
  (`user_phone=`, `mobilePhone=`, `phone_number=`, `patient_id_hash=`; not
  `hotel=`, `hotel_id=`, `telemetry=`, `automobile=`). Privacy over noise:
  `phone_count=` and `mobile_app_version=` are redacted too. There is no
  free-text phone, name or address detection.
- URL userinfo is redacted only when it contains `:` (a password):
  `https://u:pw@host` becomes `https://<redacted>@host`, while
  `ssh://git@host.example.test/r.git` stays unchanged (the e-mail rule does
  not fire on URL userinfo).
- Keep-words: a key-based rule keeps a value that is exactly one of
  `expired`, `invalid`, `missing`, `none`, `null`, `empty`, `true`, `false`,
  `present`, `absent`, `revoked`, `ok` (any case), so `token=expired` and
  `csrf=missing` stay readable.
- Accepted over-redaction: `auth: login ok` becomes `auth: <redacted> ok`
  (DEC-183), and e-mail-like service identities
  (`svc-deploy@proj.iam.example.test`) become `<email>` like any address.
  Long `sk-...` words are redacted on purpose, also after `_`, `-` or `/`
  (`build_sk-checkpoint` becomes `build_<redacted>`): privacy over fidelity
  (BRIEF-DEVWS-026).
- Provider token shapes anywhere: AWS (`AKIA`/`ASIA`), Slack (`xox?-`),
  GitLab (`glpat-`), Google (`AIza`), Stripe (`sk_live_`, `rk_test_`, ...),
  GitHub (`ghp_` ..., `github_pat_`), `sk-`; JWTs; PEM blocks.
- `Basic <token>` / `Bearer <token>` anywhere, when the token looks like one
  (16+ characters, or 8+ with a digit, `+`, `/`, `=` or an inner capital), so
  "Basic authentication failed" stays; a word that does not qualify is
  skipped, never consumed ("basic Basic <token>" is caught); the whole
  `Authorization:` value always.

### Redaction speed (BRIEF-DEVWS-027)

Each redaction rule first runs a cheap pre-check that is a necessary condition
of its pattern (for example: no `@` means no e-mail address can match), so a
rule that cannot match is skipped. The output is byte-identical to the
redaction before this change; `tests/test_redact_differential.py` compares
both on 54,454 inputs. Privacy behaviour is unchanged.

Timing on a 20 MB synthetic log of ordinary lines (219,458 lines, seed 27),
median of 3 runs, `python3 -I scripts/redact_bench.py`:

| | Python 3.12 before | after | speed-up | Python 3.11 before | after | speed-up |
| --- | --- | --- | --- | --- | --- | --- |
| `redact()` alone | 11.48 s | 4.15 s | 2.8x | 11.84 s | 4.47 s | 2.6x |
| loglens end to end | 12.02 s | 6.34 s | 1.9x | 12.58 s | 6.31 s | 2.0x |

The 2x target is met for `redact()` itself. End to end is about 1.9x on 3.12
and 2.0x on 3.11, because reading the log and normalising messages are outside
this brief and now take most of the remaining time. No timing is asserted in
CI.

## Exit codes

When several apply, the leftmost wins: 2 > 3 > 4 > 1 > 0.

| code | meaning |
| --- | --- |
| 0 | no entries at WARNING or above |
| 1 | WARNING entries, none at ERROR or above |
| 2 | usage error, including a refused `--output` or a `--bucket` over 2,000 buckets |
| 3 | input missing, unreadable, invalid, a symlink, or over `--max-bytes` |
| 4 | entries at ERROR or above (ERROR, ERR, CRITICAL, FATAL, ALERT, EMERG) |

# gitarch

Git Archaeologist: a read-only summary of a git repository's history. It
shows which files and directories change most (by number of commits and by
lines changed, all time and recently), when the repository was active, when
each file was introduced, last changed and renamed, and which files were
deleted. Standard library only; Python 3.11 and 3.12; needs `git` on PATH.

## Usage

```bash
gitarch [REPO] [--rev REV] [--path PATH] [--format text|md|html]
        [--recent DAYS] [--authors] [--messages] [--diffs]
        [--output PATH [--force]] [--timeout SECONDS]
```

Examples (synthetic paths):

```bash
gitarch                                         # the repository in ., text on stdout
gitarch ~/src/app --format html --output ~/reports/app.html
gitarch ~/src/app --rev v1.2.0 --recent 30      # an older revision, 30-day hotspots
gitarch ~/src/app --path src/core/db.py         # one file, followed across renames
gitarch ~/src/app --path src/core/db.py --messages --diffs
gitarch ~/src/app --authors                     # author names with commit counts
```

The report has the same sections in every format: a header (repository,
revision and short hash, commits, merges, first and last commit date in
UTC, author count, which of messages/diffs/authors are on, `redaction: on`),
an overview sentence, hotspots (top 15 files and directories by changes and
by churn, all time and for the `--recent` DAYS before the newest analysed
commit, default 90), activity per ISO week (per month when the history
spans more than a year), the file timeline and deleted files. `--path` adds
the commits that touched the path. Reports are reproducible: the same
repository and arguments give byte-identical output; the current date or
time never appears.

## Safety rules, in plain words

- gitarch only reads. The only program it starts is `git`, without a shell,
  with a fixed list of arguments, and only these read-only subcommands:
  `rev-parse`, `log`, `show`, `diff-tree`, `ls-files`, `cat-file`. The one
  documented exception is `git --version` (exactly that, with the same
  environment, timeout and output cap), run once for the report header's
  `git:` line.
- git is found once, on the absolute entries of PATH only (`.`, empty and
  relative entries are ignored), and always called by that absolute path.
  gitarch refuses (exit 3) a git that resolves inside the repository or
  whose directory is the current directory.
- A repository cannot make gitarch run its programs: hooks, the pager,
  fsmonitor, external diff drivers, textconv filters and signature checks
  (and so `gpg.program`) are switched off on every call, your global and
  system git config and the system attributes file are ignored
  (`core.attributesFile=/dev/null`), lazy fetching from promisor remotes
  is off (`GIT_NO_LAZY_FETCH=1`), and any `GIT_*` environment variable is
  removed before git starts.
- Paths are taken literally (`--literal-pathspecs`): `--path ':!x'` or
  `--path ':(attr:foo)x.py'` names a file called exactly that, and a
  `--path` that matches nothing in the history is exit 3 "path not in
  history".
- Each git call has a timeout (60 s, `--timeout`) and hard output limits
  (100 MB on stdout, 1 MB on stderr), read as a stream so nothing beyond
  the limit is kept. git runs in its own process group; a timeout or an
  output limit kills the whole group, including any child it started
  (SIGTERM, then SIGKILL after 2 s), and gitarch exits 3 ("git timed out"
  or "output limit").
- `--rev` may not start with `-`, and git always reads it as a revision,
  never as an option; `--path` is always passed as a path.
- `--output` never writes inside the analysed repository (work tree or
  `.git`), never through a symlink, and never over an existing file unless
  you pass `--force`. For a linked worktree it also refuses the common
  directory and the main work tree that holds it.

## Repository boundary

gitarch reads one ordinary repository: its working tree and its own .git
directory. It refuses (exit 3, clear message, before any git call) anything
that would make git read or write elsewhere or reach the network. Linked
worktrees are allowed only with --allow-linked-worktree, which adds the
resolved common directory to scope and nothing else.

M1.1 refuses partial clones, alternates, includes, gitdir pointers and
symlinked git dirs.

These checks run in pure Python before any git process starts: bare
repositories; a symlinked repository path, `.git`, or `HEAD`, `config`,
`refs`, `packed-refs`, `objects`, `info`, `commondir`, `objects/info` or
`objects/pack`; a `.git` file unless `--allow-linked-worktree` and it is a
genuine linked worktree; a `commondir` file in an ordinary repository;
non-empty `objects/info/alternates` or `http-alternates`; `.promisor` packs;
and in the repository config (and `config.worktree` with
`extensions.worktreeConfig`) any `[include]` or `[includeIf]` section,
`core.attributesFile`, `core.worktree`, `extensions.partialClone`,
`remote.*.promisor`, `remote.*.partialCloneFilter`, `mailmap.file` or
`mailmap.blob`. The config is read by a strict reader: anything it cannot
read without guessing is refused. Every git call then gets an explicit
`GIT_DIR` and `GIT_WORK_TREE`.

## Privacy defaults

- No commit messages, no diffs and no author names by default. Commit
  subjects (first line only, at most 120 characters) appear only with
  `--messages`; diffs only with `--path ... --diffs` (the newest 10 commits,
  at most 200 lines each, binary diffs skipped); author names with commit
  counts only with `--authors`. Author e-mail addresses are never shown.
- Everything gitarch prints or writes passes through the same redaction as
  Log Lens (see "What is redacted" above), with no way to turn it off.
  A token glued to a name with `_` in a subject (`name_<token>`) is
  redacted too (BRIEF-DEVWS-025).
- File names, subjects and diff lines are escaped for the output format:
  control characters as `\xNN`, bidi and line-separator characters as
  `\uXXXX`; the HTML report has a strict Content-Security-Policy and no
  scripts, links, images or event handlers.

## Exit codes

| code | meaning |
| --- | --- |
| 0 | ok |
| 2 | usage error: unknown option, a `--rev` starting with `-`, `--diffs` without `--path`, `--force` without `--output`, or a refused `--output` |
| 3 | git: not a git repository, no commits, unknown revision, a `--path` not in history, git missing or found inside the repository or the current directory, a git call timed out, git output too large, or a repository outside the boundary (refused before any git call) |

# testdelta

Test Delta: did this change make the tests better or worse? `testdelta`
compares two test-run results, either two `python -m unittest -v` logs or
two JUnit XML reports (pytest `--junitxml` and others), and lists newly
failing, added failing, fixed, removed, added and much slower tests. It never
runs tests.
Standard library only; Python 3.11 to 3.13.

## Usage

```bash
testdelta BEFORE AFTER [--input-format junit|unittest]
          [--format text|md|html|json] [--output PATH [--force]]
          [--details] [--slow-ratio R] [--slow-min SECONDS] [--fail-on-slow]
          [--max-bytes N] [--strict-ids]
```

Examples (synthetic file names):

```bash
python -m unittest -v 2> before.txt          # on the old commit
python -m unittest -v 2> after.txt           # on the new commit
testdelta before.txt after.txt               # text report on stdout

pytest --junitxml=before.xml; pytest --junitxml=after.xml
testdelta before.xml after.xml --format html --output ~/reports/delta.html
testdelta before.xml after.xml --format json --fail-on-slow
testdelta before.xml after.xml --details     # redacted failure text, regressions only
```

## Inputs

The format is detected per file (a file starting with `<` is JUnit XML,
anything else unittest text); `--input-format` sets it for both. Both files
must be the same format.

- **JUnit XML**: every `testcase` under `testsuites`/`testsuite` (nested
  suites included). The id is `classname::name`, or `file::name` when
  `classname` is empty. A `failure` child is fail, `error` is error,
  `skipped` is skip; pytest's `skipped type="pytest.xfail"` is xfail and a
  strict xpass (`failure message="[XPASS(strict)] ..."`) is xpass. Times
  come from the `time` attribute; a missing, negative or non-numeric time is
  n/a. The `tests`/`failures`/`errors`/`skipped` attributes of every
  `testsuite` and `testsuites` and any `error`/`failure` element outside a
  `testcase` are read for the report-level check below.
- **unittest -v text** (what `python -m unittest -v` writes to stderr):
  result lines `test_x (pkg.mod.Class.test_x) ... ok` (3.11 and later) and
  the older `test_x (pkg.mod.Class) ... ok`; a docstring description on its
  own line before ` ... ok`; test output printed between the test name and
  its status; subtests (folded into their test with the worst status);
  `setUpClass`/`setUpModule` errors; the `FAIL:` / `ERROR:` /
  `UNEXPECTED SUCCESS:` blocks; the `Ran N tests` line and the final
  `OK (...)` / `FAILED (...)` line. Test names may contain ` ... `, `(` and
  `)` (real unittest prints them): the status is found from the right end
  of the line, then the id from the last parenthesised group before it that
  names the test; a docstring line is always the description of the test
  above it. The id is `pkg.mod.Class.test_x`. unittest
  text has no times, except for the tests listed by Python 3.12's
  `--durations N`; every other time is n/a. A time is never invented.
  Accepted false regression (safe side): when a result line has output
  glued between the test name and a final ` ... ok`, a `FAIL` or `ERROR` at
  the start of that output counts as the test's status, so a passing test
  that prints `FAIL ... ` on its own result line is reported as failing.
- Statuses: pass, fail, error, skip, xfail (expected failure), xpass
  (unexpected success). A test id that appears twice in one file is warned
  about and keeps its worst status (error > fail > xpass > skip > xfail >
  pass).
- Report-level check: a file whose own counts say the run failed (JUnit
  `failures`/`errors` above 0 on a suite, or a suite-level `error`/`failure`
  element; a unittest `FAILED (...)` line) but in which no fail, error or
  xpass test can be identified is refused with exit 4: "report says the run
  failed but no failing test could be identified". A failed run never ends
  in exit 0. Any other difference between the declared and the parsed
  counts (subtests counted separately by unittest, skips, ...) is a loud
  warning listing both; the exit code is unchanged.

## What the report shows

Every format has the same sections, in this order: a header (input file
names, input format, slow rule, details on/off, `redaction: on`), a result
sentence, warnings, totals (count per status before and after), then:

| section | rule | counts as |
| --- | --- | --- |
| Newly failing | pass/skip/xfail -> fail/error/xpass | regression |
| Added failing | missing before, fail/error/xpass after (Hub DEC-233) | regression |
| Removed | in before, missing after | regression |
| Newly skipped | pass -> skip | regression |
| Slower | see below | regression only with `--fail-on-slow` |
| Fixed | fail/error -> pass | improvement |
| Unskipped | skip -> pass | improvement |
| Added | missing before, pass/skip/xfail after | improvement |
| Faster | see below | not counted |
| Still failing (not new) | fail/error/xpass -> fail/error/xpass | not counted |
| Other status changes | any other change (e.g. xpass -> pass, fail -> skip, pass -> xfail) | not counted |

Slower: both times known, after >= `--slow-ratio` (default 2.0) times
before AND after - before >= `--slow-min` seconds (default 0.5). Faster is
the same rule in reverse. An n/a time is never treated as 0, so a test
without both times is never slower or faster.

Renamed parametrized tests (JUnit only; BRIEF-DEVWS-039): pytest ids whose
`[...]` parameter part changes between runs (a timestamp in the id, say)
would otherwise show as removed + added. Tests are first matched by full
id. The still unmatched ones are grouped by base id, the id with the
trailing `[...]` of its last `::` part removed. When a base id has as many
unmatched tests before as after, and every one of them has the same status
on both sides (all pass before and all pass after, say), they are reported
as renamed: count, status and up to 3 `old -> new` examples, in a
"Renamed parametrized tests (N)" section after the others (shown only when
there are any), plus the warning
`N parametrized tests renamed (ids not stable: <base id>) -- fix the ids`.
Renamed tests count as unchanged: no regression, no exit 1, no
slower/faster. Unequal counts or any status difference leave the whole
group removed/added as before, so a failing test is never hidden behind a
rename. unittest ids are never grouped. `--strict-ids` matches by full id
only and gives exactly the pre-039 output (no section, warning or JSON
key).

Warnings: the total test count dropping comes first and loud
(`!!! total test count dropped from N to M`); then, per side, duplicate ids,
tests that started without a status (a truncated log), a unittest log with
no `Ran N tests` summary (loud: `no summary line: the log may be
truncated`) and declared-vs-parsed count mismatches (loud: `report declares
... ; parsed ...`, or `report has N suite-level error/failure elements not
tied to any test`); then a side with no times at all. Loud warnings are
`!!!` in text, bold in Markdown and highlighted in HTML. Warnings hold
counts only; the ids are listed after them. A failing added test is not a
warning but a regression (the Added failing section).

Known limit: if a log is cut so that the only evidence of a failure (its
status word and its `FAIL:` block) is gone and the test was the last one,
the cut log cannot be told apart from a passing one; the loud
`no summary line` warning is then the signal.

Reports are reproducible: the same inputs and arguments give byte-identical
output in every format; the current date or time never appears.

## JSON schema (`--format json`, schema `testdelta/1`)

One object, keys in this order, lists sorted by id, ASCII only:

```
{
  "schema": "testdelta/1",
  "inputs": {"before": "<file name>", "after": "<file name>"},
  "input_format": "junit" | "unittest",
  "slow_rule": {"ratio": 2.0, "min_seconds": 0.5},
  "details": false,
  "fail_on_slow": false,
  "counts": [{"status": "pass", "before": 8, "after": 7}, ...
             one per status: pass, fail, error, skip, xfail, xpass,
             then {"status": "total", ...}],
  "summary": {"regressions": 2, "improvements": 1},
  "warnings": ["total test count dropped from 10 to 9 (1 fewer)", ...],
  "newly_failing": [ITEM, ...],
  "added_failing": [ITEM, ...],
  "removed": [...], "newly_skipped": [...], "slower": [...],
  "fixed": [...], "unskipped": [...], "added": [...], "faster": [...],
  "still_failing": [...], "other_changes": [...],
  "duplicates": {"before": [id, ...], "after": [id, ...]},
  "unresolved": {"before": [id, ...], "after": [id, ...]},
  "renamed_params": [{"base_id": "pkg.mod::test_x", "count": 6, "status": "pass",
                      "examples": [{"before": id, "after": id}, ... at most 3]}, ...]
}

ITEM = {"id": "pkg.mod::test_x", "before": "pass", "after": "fail",
        "before_time": 0.012, "after_time": null}
```

A status is `null` on the side where the test is missing; a time is `null`
when n/a. With `--details`, `newly_failing` and `added_failing` items also
carry `"message"` (first line or `null`), `"traceback"` (at most 20 lines) and
`"traceback_omitted"` (the number of earlier lines left out); no other item
ever has these keys. Ids, names and details are redacted (see below).
`warnings` holds the same strings as the other formats (the report-level
check only adds new strings; the schema stays `testdelta/1`).
`summary.regressions` counts slower tests only with `--fail-on-slow`.
`renamed_params` (BRIEF-DEVWS-039) is additive: one entry per renamed base
id, sorted by base id, `[]` when there are none; its warnings are in
`warnings` too. With `--strict-ids` the key is left out.

## Privacy defaults

- The default report holds test ids, statuses and times only: no failure
  messages, tracebacks, captured output or skip/xfail reasons.
- `--details` adds, for newly failing and added failing tests only, the
  first line of the
  failure message and the last 20 traceback lines (with a count of the
  lines left out). Captured stdout/stderr (`system-out`, `system-err`,
  unittest `-b` `Stdout:`/`Stderr:`) and skip reasons are never read into
  the report, with or without `--details`.
- Everything testdelta prints or writes passes through the same redaction
  as Log Lens (see "What is redacted" above), with no way to turn it off;
  a traceback is redacted as a whole before it is cut to 20 lines, so a
  multi-line secret is never split. Test names are untrusted input and are
  redacted too: `test_login[<token>]` loses the token. A token glued to a
  name with `_` (`test_with_<token>`) is redacted too (BRIEF-DEVWS-025).
  Long `sk-...` words in test names are redacted on purpose
  (`test_build_sk-checkpoint` shows as `test_build_<redacted>`).
- Test names are escaped for the output format: control characters as
  `\xNN`, bidi and line-separator characters as `\uXXXX`, a literal
  backslash doubled in text and Markdown; the HTML report is one file with
  a strict Content-Security-Policy and no scripts, links, images or event
  handlers.

## Input safety

- The results comparison opens only the two inputs and `--output`: no
  network, no subprocess, no test runs (`test-diff` below runs read-only
  git only). Inputs are never written and never read
  through a symlink.
- Each input is limited to 50 MB (`--max-bytes`), checked before reading,
  and must be UTF-8.
- XML containing `<!DOCTYPE` or `<!ENTITY` (any case) is refused before it
  is parsed, as is XML declaring another encoding; only then is it parsed
  with the standard library's `xml.etree.ElementTree`. Error messages never
  quote input content.
- `--output` refuses an existing file unless `--force`, any symlink (even
  with `--force`), and either input file.

## Exit codes

When several apply, the leftmost wins: 2 > 4 > 1 > 0.

| code | meaning |
| --- | --- |
| 0 | no regressions |
| 1 | regressions: newly failing or erroring tests, added tests that fail, error or unexpectedly pass, removed tests, newly skipped tests; slower tests only with `--fail-on-slow` |
| 2 | usage error: unknown option, a bad number, `--force` without `--output`, or a refused `--output` |
| 4 | input missing, unreadable, a symlink or directory, empty, over `--max-bytes`, not UTF-8, not a recognised format, the two inputs in different formats, malformed XML, XML with a DOCTYPE or ENTITY declaration (refused unparsed), or a report that says the run failed but names no failing test |

## test-diff: weakened-test audit (BRIEF-DEVWS-052)

A passing test can still be a weakened test: an assertion loosened or
removed, a skip or a mock added, parametrize cases dropped. The results
comparison above cannot see that. `testdelta test-diff` reads two git
revisions and lists every test whose *code* changed, with flags for the
changes that can weaken it. It prints names, counts and flags only, never
test code: the reader opens the diff itself.

```bash
testdelta test-diff BASE HEAD [--repo PATH] [--format text|md|json]
testdelta test-diff main HEAD                       # text on stdout
testdelta test-diff 1a2b3c4 5d6e7f8 --repo ~/src/myapp --format json
```

(A results file literally named `test-diff` must be given as `./test-diff`
to the results comparison.)

**What is read.** It uses read-only git only: `rev-parse` to check the
repository and the revisions, `git diff --name-only --no-renames BASE HEAD`
and `git show REV:path`. It never checks out, never writes and never runs
tests. git runs by absolute path with `shell=False`, an allow-list of those
three subcommands, `GIT_*` removed from the environment, hooks, fsmonitor,
pager, attributes and diff drivers off, a 60 s timeout per call and output
caps. Test files are `test_*.py`, `*_test.py`, `conftest.py` and any `.py`
under a `tests/` folder. Each is parsed with `ast`, never imported. Items
are module functions and class methods named `test*` (id
`path::Class.test_x`) and fixtures: functions decorated `fixture` /
`pytest.fixture(...)` and the unittest/pytest setup and teardown hooks
(`setUp`, `setUpClass`, `setup_method`, ...), in any test file.

**What is reported.** Each item gets a normalised fingerprint: `ast.dump`
without positions, docstring removed, with arguments and decorators (its
own and its classes') included and the name left out. Comment, docstring
and formatting edits are not changes.

| kind / flag | rule |
| --- | --- |
| ADDED | only in HEAD (and no removed item has the same fingerprint) |
| REMOVED | only in BASE (and no added item has the same fingerprint) |
| RENAMED | removed + added with the same fingerprint, also across files |
| CHANGED | same id, fingerprint differs; always lists `asserts N -> M` |
| `FEWER-ASSERTS` | total assertion count went down |
| `ASSERT-REMOVED` | one assertion form's count went down (forms named) |
| `SKIP-ADDED` / `XFAIL-ADDED` | more skip/skipif/skipIf/skipUnless (or xfail/expectedFailure) decorators, own or class, or `self.skipTest` / `pytest.skip` / `pytest.xfail` calls |
| `FEWER-CASES` | parametrize case count (product of literal lists) went down; a non-literal list is `?` and never flagged |
| `MOCK-ADDED (check)` | more `patch`/`Mock`/`MagicMock`/`monkeypatch.*`/`mocker.*` uses or a new `monkeypatch`/`mocker` argument; best effort, read the diff |
| `FIXTURE-CHANGED` | the changed item is a fixture or setup hook |
| changed, count unchanged | CHANGED with the same assertion total: the edit is visible from the fingerprint only (e.g. `assert x == 3` to `assert x`) |

Assertion forms: `assert`, each `self.assert*` and `self.fail*` method,
`pytest.raises`, `pytest.warns`, `pytest.approx`. Per file, test-diff also
reports "unparseable" (syntax error, not UTF-8 or over 5 MB, in base, head
or both; that file's items are not classified and the run goes on),
"changed, not analysed" (a non-Python file under `tests/` or named
`test_*`, or a path that is not a regular file), and "other code changed"
(module code outside the tests and fixtures of a test file changed, such
as helpers, imports or class bodies). Reports are deterministic. Names and
paths are escaped and redacted like every other testdelta output. JSON
schema is `testdelta-testdiff/1`, with keys `schema, base, head, counts,
flagged, added, removed, renamed, changed, unparseable, not_analysed,
other_code_changed`.

| code | meaning |
| --- | --- |
| 0 | nothing flagged: only added or renamed tests, or no test edits |
| 1 | flagged: anything CHANGED or REMOVED, an unparseable or not-analysed test file, or other code changed in a test file |
| 2 | usage error, or a revision that starts with `-` |
| 4 | not a git repository, unknown revision, git missing, timed out or over an output limit |

**How the Hub uses it at acceptance.** Next to the existing before/after
comparison (`testdelta tests-before.txt tests-after.txt`, which catches
removed, renamed, newly skipped and newly failing tests), the Hub runs
`testdelta test-diff <base> <head> --repo <repo>` on the brief's range.
Exit 0 means no existing test or fixture was edited. On exit 1 the Hub
opens `git diff <base> <head> -- <path>` for every flagged name, first
for anything with `FEWER-ASSERTS`, `ASSERT-REMOVED`, `SKIP-ADDED`,
`XFAIL-ADDED`, `FEWER-CASES`, `MOCK-ADDED` or `FIXTURE-CHANGED`, then for
the "changed, count unchanged" ones, and checks each against the worker's
DEC-525 why-lines. A flag is a pointer to read the diff, not a verdict.

# envcontract

Env Contract: does the environment this program reads match what it
documents? `envcontract` lists environment variable names read in Python
code but missing from the example files ("undocumented"), names in the
example files that the code never reads ("unused"), reads it could not
check ("dynamic") and files it could not read ("unreadable"), plus counts.
It prints names, paths, line numbers and counts, never a value.
Standard library only; Python 3.11 to 3.13.

## Usage

```bash
envcontract REPO_DIR [--example FILE] [--format text|md|json]
```

Examples (synthetic paths):

```bash
envcontract ~/src/myapp                          # text report on stdout
envcontract ~/src/myapp --format json
envcontract ~/src/myapp --example deploy/app.env.template
```

`--example FILE` replaces discovery: only that file is the documentation.
A relative FILE is taken from REPO_DIR, not the current directory, and it
must resolve inside REPO_DIR.

## What it reads

- **Code**: every `*.py` file, parsed with `ast`. Code is never imported or
  run. It finds literal names in `os.getenv("X")`, `os.getenv("X", d)`,
  `os.environ["X"]`, `os.environ.get("X"[, d])`, `"X" in os.environ` and
  `"X" not in os.environ`, also through `import os as o` and
  `from os import getenv, environ` (with or without `as`). A name that is
  not a string literal (a variable, an f-string, a concatenation) is listed
  as dynamic with its file and line and is not checked.
- **Not reads**: `os.environ["X"] = ...` (a write), `os.environ.setdefault`
  and `os.environ.pop` are not reported.
- **Documentation**: only files whose name ends in `.example`, `.template` or
  `.sample` (`.env.example`, `config.env.template`). Lines `NAME=...`,
  `export NAME=...` and commented `# NAME=...` document NAME. Only the name
  and line number are kept; the value is never stored.
- **Skipped**: `.git`, `.venv`, `venv`, `__pycache__`, `node_modules` and
  any directory holding a `pyvenv.cfg`.
- A `.py` file that does not parse is listed under unreadable with its path
  and `parse error` only, never the error text (it quotes source). It does
  not stop the run.

## What the report shows

Example files found, then a summary (`read`, `documented`, `undocumented`,
`unused`, `dynamic`, `unreadable`), then the four sections. Each use is
printed as `path line N`. Paths are relative to REPO_DIR; the repo is named by
its directory name only. When no example file exists, the report says
"no example file found" and every name read is undocumented.

## JSON schema (`--format json`, schema `envcontract/1`)

One object, keys in this order, lists sorted, ASCII only:

```
{
  "schema": "envcontract/1",
  "repo": "<directory name>",
  "example_files": ["rel/path", ...],
  "summary": {"read": 3, "documented": 3, "undocumented": 1, "unused": 1,
              "dynamic": 1, "unreadable": 0},
  "undocumented": [{"name": "X", "uses": [{"path": "a.py", "line": 3}]}],
  "unused": [{"name": "Y", "where": [{"path": ".env.example", "line": 2}]}],
  "dynamic": [{"path": "a.py", "line": 9}],
  "unreadable": [{"path": "bad.py", "reason": "parse error"}]
}
```

`reason` is one of `parse error`, `not UTF-8`, `refused symlink`,
`outside repo`, `not a regular file`, `cannot read`.

## Safety rules

- envcontract opens only `*.py` and `*.example` / `*.template` / `*.sample`
  files. It never opens `.env`, `secrets.env`, `*.key` or anything else,
  even when named with `--example` (refused, exit 2, no content quoted).
- Symlinks are resolved before anything is opened. A file whose resolved
  name lacks the allowed suffix, or which resolves outside REPO_DIR, is
  refused and listed by path, never opened. Directory symlinks are never
  followed.
- No value is ever printed: not example values, not getenv defaults, in any
  format. Everything printed also passes through the same redaction as Log
  Lens (see "What is redacted" above); messages and reports put paths and
  names where redaction leaves them intact, so `OPENAI_API_KEY` prints as is.
- No network, no subprocess, writes nothing. Names and paths are untrusted:
  control and bidi characters are shown escaped; Markdown special
  characters are escaped.

## Exit codes

When several apply, the leftmost wins: 2 > 4 > 1 > 0.

| code | meaning |
| --- | --- |
| 0 | consistent: every literal name read is documented and every documented name is read |
| 1 | differences: undocumented or unused names; with no example file, any literal name read |
| 2 | usage error, or a refused `--example` (wrong suffix, a symlink to another name, or outside REPO_DIR) |
| 4 | REPO_DIR missing, not a directory or unreadable; `--example` missing, not a regular file or unreadable |

Dynamic reads and unreadable files alone do not change the exit code;
they are listed so you can check them by hand. With no example file and no
literal reads the exit code is 0.

# keycheck

Find key and secret files that others can read, stale backup copies, old
keys and keys inside a git repo that are not ignored. `keycheck` matches by
name only and never opens a matched file: it uses `lstat`, directory
listings, `git check-ignore` (names on stdin) and on Windows `icacls <path>`.
It prints paths, sizes, ages, modes and flags, never content, a hash of
content or an environment value. Standard library only; Python 3.11 to 3.13.

## Usage

```bash
keycheck [ROOT ...] [--format text|md|json] [--max-age-days 180] [--all]
```

Examples (synthetic paths):

```bash
keycheck                                  # your home directory, text report
keycheck ~/projects --format md
keycheck ~ --max-age-days 365 --format json
keycheck ~ --all                          # also scan ~/.local/share/uv, ~/.claude/plugins
```

## What it matches

Names are compared in lower case:

- `id_*` (not `*.pub`), `*.pem`, `*.key`, `.keys`
- `*secret*` and `*token*`, but not when the last extension is `.py`, `.h`,
  `.md`, `.msg` or `.txt` (source and docs: `tokenize.py`, `secret_shapes.py`,
  `notes-token.md`). `secrets.env`, `api.token`, `secret.json` and
  `token_store` still match. `id_token.txt` matches through `id_*`.
- `.env` and `.env.*`, but not `.env.example`
- `.git-credentials`, `.netrc`
- `*.url` with a folder named `healthchecks` above it
- `settings.json` directly inside a folder named `.openhands`
- `.credentials.json` directly inside a folder named `.claude`
- backup variants of any of these: `*.bak*`, `*.old`, `*.orig`, `*~`
  (stripped repeatedly, so `.netrc.old~` is a backup of `.netrc`). A backup
  of a name that is not a key name (`id_rsa.pub.old`, `notes.txt.bak`) is
  not matched. The extension rule uses the name after the suffix is
  removed: `secrets.py.bak` is not matched, `secret.json.bak` is a
  `STALE-COPY`.

The extension rule applies to `*secret*` and `*token*` only; every other
pattern matches whatever folder it is in and whatever its extension, so a
real `.env` under `tests/`, `docs/` or `lib/tokenizer/` is still found.

## What it skips

- directories named `.git`, `node_modules`, `__pycache__`, `site-packages`
- any directory holding a `pyvenv.cfg` (a virtualenv)
- `~/.cache` and `~/.local/share/docker`
- by default also `~/.local/share/uv` (uv's Python copies) and
  `~/.claude/plugins` (plugin sources); `--all` scans these two. The home
  paths are skipped wherever the root is; a `.claude/plugins` folder
  elsewhere is scanned.
- any directory on another device than the root (no crossing into mounts,
  so no `/mnt/c` on WSL)
- symlinks are never followed; a symlink with a matched name is listed as
  `SYMLINK`. Directories it cannot list are counted as `unreadable_dirs`.

Every skip except the two `--all` turns off stays on with `--all`.
The report lists the skips in effect (`Skipped` in text and md, `skips`
in JSON).

## Flags

One row per matched file. Rows with `IN-REPO-NOT-IGNORED` come first, then
other flagged rows, then the rest, each by path.

| flag | meaning |
| --- | --- |
| `IN-REPO-NOT-IGNORED` | inside a git work tree and `git check-ignore` says it is not ignored (a tracked file is not ignored even if a pattern matches it) |
| `OTHERS-CAN-READ` | POSIX: the group or other read bit is set. Windows: an ACE grants R, RX, M or F to a principal other than the owner, `NT AUTHORITY\SYSTEM` or `BUILTIN\Administrators` |
| `STALE-COPY` | a backup variant of a key name |
| `OLD` | unchanged for more than `--max-age-days` (default 180) |
| `SYMLINK` | the matched name is a symlink; not followed, no permission or age check |
| `OK` | none of the above |

An `IN-REPO-NOT-IGNORED` file whose path inside its repo has a `tests/` or
`test/` folder gets the note `in-repo fixture?` (the `note` column in text
and md, the `note` field in JSON). It is a hint, not a flag: the row stays
flagged and the exit code is still 1.

## JSON schema (`--format json`, schema `keycheck/1`)

```
{
  "schema": "keycheck/1",
  "root": "~",
  "skips": [".git", "__pycache__", "node_modules", "site-packages",
            "virtualenvs (pyvenv.cfg)", "~/.cache", "~/.local/share/docker",
            "~/.local/share/uv", "~/.claude/plugins", "other devices",
            "symlinks"],
  "files": [{"path": ".ssh/id_ed25519", "size": 411, "age_days": 12,
             "mode": "0600", "flags": ["OK"], "note": ""}],
  "counts": {"total": 1, "IN-REPO-NOT-IGNORED": 0, "OTHERS-CAN-READ": 0,
             "STALE-COPY": 0, "OLD": 0, "SYMLINK": 0, "OK": 1,
             "unreadable_dirs": 0}
}
```

Paths are relative to the root, and the root is shown with `~` for home.
With several ROOTs, `root` is a list and each path starts with its root
(`~/projects/app/.env`). `skips` lists the skips in effect (without the
last two under `--all`); `note` is `""` or `"in-repo fixture?"`. Both
fields were added in BRIEF-DEVWS-044; the schema stays `keycheck/1`.

## Safety rules

- A matched file is never opened, read or hashed; a test replaces `open`,
  `io.open`, `os.open`, `Path.open`, `Path.read_text` and `Path.read_bytes`
  and fails if any is called on a file under the scan root.
- `git` runs by absolute path with `shell=False`, a 30 s timeout, every
  `GIT_*` variable removed, no prompt, no optional locks, and
  `core.fsmonitor` and hooks off. Global git config stays on, so a global
  `core.excludesFile` counts as ignored. When git fails (not installed, a
  timeout, a repository git refuses) the file counts as not ignored.
- On Windows, `icacls <path>` output is parsed; `icacls` does not print the
  owner, so the owner is the current user from `whoami` (compared, never
  printed). When `icacls` fails, the file counts as readable by others.
- No network, writes nothing, fixes nothing. Everything printed also passes
  through the same redaction as Log Lens. Paths are untrusted: control and
  bidi characters are shown escaped; Markdown special characters are
  escaped.

## Known limits

- Windows rights given as specific-rights lists (`(RD)`, `(GR)`) are not
  counted; only R, RX, M and F are.
- Name matching misses a key file with an unusual name, and finds ordinary
  files whose names contain `secret` or `token` outside source and docs
  extensions (`token_cache.json`). The extension rule also hides a real
  secret saved as `secret.txt` or `token.md`.

## Exit codes

| code | meaning |
| --- | --- |
| 0 | nothing flagged except `OK`, `OLD` or `SYMLINK` |
| 1 | any `OTHERS-CAN-READ`, `STALE-COPY` or `IN-REPO-NOT-IGNORED` |
| 2 | usage error, or a ROOT that is missing or not a directory |

# Dependency audit

CI only (BRIEF-DEVWS-046, DEC-490): `.github/workflows/audit.yml` runs
`pip-audit==2.10.1` on every pull request, every push to any branch and by hand
(`workflow_dispatch`); there is no weekly schedule (DEC-746). pip-audit is never
installed or run outside CI, and it is not a dependency of this repo.

- What it audits: the set `pip install .` installs in a fresh venv, frozen to
  `audit-requirements.txt`. devtools has no dependencies, so the set is empty
  and the summary says so; that is not an error.
- How: pip-audit runs from its own venv with `--no-deps --disable-pip` against
  the default PyPI vulnerability service, and
  `.github/scripts/audit_summary.py` writes a Markdown table (package,
  installed, advisory id, aliases, fixed in) to the run summary.
- Phase 1 is report-only: the job is green whatever the audit finds, and also
  when pip-audit cannot run (`audit could not run (exit N)`). Only the
  formatter's own self-test can fail it.
- `audit-ignore.txt` takes one entry per line,
  `<advisory id> | <reason> | <expires YYYY-MM-DD> | <DEC-NNN>`. In Phase 1
  entries are shown, and malformed or expired ones are marked as warnings;
  nothing is enforced. Phase 2 needs a Hub DEC.
- A finding becomes a normal upgrade brief through the Hub. The workflow never
  upgrades anything and never opens a PR.

# CI

Tests in CI (BRIEF-DEVWS-057): `.github/workflows/tests.yml` runs the full
`unittest discover` on every push to any branch and every pull request
(Python 3.11-3.13) and uploads the JUnit XML as `junit-devtools-py<version>`
(14 days), written by the stdlib-only `.github/scripts/junit_unittest.py`.
