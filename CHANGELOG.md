# Changelog

Every change to `main` adds an entry here and raises the version in
`plugin.json` and `pyproject.toml` (see `CONTRIBUTING.md`). Installed copies
update when the version changes.

## 0.8.0 (2026-12-24)

### Added

- `standards/delivery-quality.md`: every task delivers unit, integration and
  automation tests, CI/CD that runs them, docs and code comments. A level that
  does not apply needs a reason the owner approves with the spec.
- The same standard covers the owner's trial of the flow and business rules that
  arrive while a task runs: decision, spec, test, then code.
- The spec template has a Quality section. `plan` puts each item in a prompt;
  `check`, `fix`, `review` and the test-evidence and spec-compliance lenses
  verify it.

Upgrade: nothing to do. Specs already approved keep their shape; add a Quality
section when you next change one. Who reviews and merges is unchanged.

## 0.7.1 (2026-12-17)

### Added

- A dedication to Ahmed Gamal, who first pointed the author to the
  Elephant-Goldfish paper: `DEDICATION.md`, a paragraph in `NOTICE` (kept by
  redistributors under Apache-2.0) and a section at the end of `README.md`.
- A test fails if the dedication is removed from any of the three files, and
  `CODEOWNERS` names the owner for them explicitly (`AGENTS.md` rule 9).

## 0.7.0 (2026-12-17)

### Added

- `matriarch:standup`: what I did since the last standup, with estimated
  hours. It reads closed Work log rows, finished tasks, decisions and commits
  since the last Standups row, groups them, and estimates hours from measured
  session time (`Started`/`Ended`) with a confidence of High, Medium or Low. It
  asks at most three questions about Low items, shows one table, and writes
  only after approval: a Standups row plus one Effort row per item, linked to
  the Work log rows it counted so they are never counted twice (#21).
- Two new databases, Standups and Effort (seven in all). Work log rows gain
  `Started` and `Ended` date-times, and Tasks gain an `Hours` rollup (summed on
  read where the backend has no rollups).
- Settings: `user.name`, `user.git_authors` and `models.sessions.standup`.
- The files backend documents UTC date-times: a date-only upper bound such as
  `Started<=2026-12-17` excludes that day's timestamps; use
  `Started<=2026-12-17T23:59Z` to include them. A test checks this.

Upgrade: existing hubs run `matriarch:setup` → "Add missing databases", then
set `user.name`. `matriarch:doctor` warns until both are done.

## 0.6.0 (2026-12-17)

### Changed

- `gate` and `export` need `--project <hub settings as YAML>` or
  `--no-project`; without either they stop with exit 2. Before, leaving out
  `--project` silently used the defaults, so a hub with
  `external_review: deny` or an extra lens was not applied. The docs and skills
  that call them are updated, and a test checks every documented call.

### Fixed

- `config`, `gate`, `export`, `which` and `doctor` find the user settings the
  same way: `--user F`, else `$MATRIARCH_CONFIG`, else
  `~/.matriarch/config.yaml` when it exists. `--no-user` uses the defaults
  only. Before, only `doctor` read the default file.
- `gate` and `export` print the settings they used: `"settings": {"sha256",
  "layers"}`, with the home folder shown as `~` and the project file by name.
  A round record may hold `settings_sha256`; `gate` refuses it when the
  settings differ (#30).

## 0.5.0 (2026-12-17)

- `gate` checks that the rounds passed together are one series: every
  `--previous` record must have the same `point`, `mode`, `sensitive`, `port`
  and `database` as the current one; each record needs `round` (1, 2, ...)
  when `--previous` is given, and the numbers must run without a gap, oldest
  first; the same file passed twice is refused. Before, one clean round passed
  three times, or rounds of another review point or mode, could make a clean
  streak. New `--target FILE` recomputes the reviewed file's SHA-256 and
  refuses a record that does not match. The output has a `series` block.
  `core/gate.md` §5 and the review skill write `round` on every record (#23).

## 0.4.9 (2026-12-17)

- Files backend: one row that cannot be read (not UTF-8, no permission) no
  longer breaks every `query` with a traceback. `query` skips it and prints a
  `{"warning": "row skipped", ...}` line to stderr naming the file; `get` on it
  returns a JSON error that names it. Any other unexpected error is printed as
  JSON with exit code 1. A UTF-16 row is read, and the next write saves it as
  UTF-8. `files_tool.py check`, `doctor` and `tidy` list unreadable rows (#29).

## 0.4.8 (2026-12-17)

- Files backend: a `## ` line in the text of a `section` call no longer splits
  the section. `section` writes such lines as `### ` (except inside a fenced
  code block), closes a code fence the text leaves open, and refuses an empty
  name, a name with a line break or one starting with `#`. Reading and writing
  use one parser that follows the CommonMark fence rule. When a row has one
  section name twice, `get` and `section` use the first and `get` lists
  `duplicate_sections`; `check` and `tidy` list such rows. Existing rows are
  not repaired automatically (#28).

## 0.4.7 (2026-12-17)

- Files backend: a file whose name starts with `.` is never a row, so a
  `.tmp-*.md` file left by a crash no longer shows up in `query`. `new` refuses
  a name starting with `.`. `write_atomic` now syncs before the rename, removes
  its temp file when a write fails, and keeps the row's permissions (before,
  every `set` or `section` made the row readable by its owner only). New
  `files_tool.py check <dir>` lists leftover temp files older than one hour;
  `tidy` offers to delete them with the owner (#27).

## 0.4.6 (2026-12-17)

- The status lines in `README.md` and `docs/design.md` now say v0.4 (they
  still said v0.2). A test checks that they name the minor version in
  `plugin.json`, and `AGENTS.md` rule 8 says to update them on a minor or
  major bump (#32).

## 0.4.5 (2026-12-17)

- `which` now checks the user settings file with the same schema check as
  `config`, so the two no longer disagree. A string `match.path` or
  `match.repo` was never valid for `config`; `which` used to accept it and now
  stops with the same message (`must be an array, for example path: [...]`).
  Type errors use the right article (`an array`, `an object`, `an integer`),
  and the settings dashboard shows an error for a string there instead of
  splitting it into characters (#31).

## 0.4.4 (2026-12-17)

### Security

- `scan` (and so `export`) now finds more secret formats: fine-grained GitHub
  tokens (`github_pat_`), GitLab tokens, Google API keys, Anthropic and OpenAI
  keys (`sk-ant-`, `sk-proj-`, and a bare `sk-` key with a digit), Stripe keys,
  npm tokens and `Bearer` tokens. Password and secret assignments are found in
  JSON (`"api_key": "..."`). A bare `token:`, `key:` or `credentials:` is a hit
  when its value has 20+ characters with a digit and a letter, except a value
  shaped like a code name (`user_id_2024_primary_lookup`). The README and
  `core/goldfish.md` say what the scan covers and that it is not a
  guarantee (#25).

## 0.4.3 (2026-12-17)

- `scan` no longer reports dates, times, date ranges or long numbers as phone
  numbers. Dates and times are removed for the phone check only, and a
  candidate counts when it starts with `+`, has separators and at least 3 digit
  groups, or is 10 or 11 digits starting with `0`. Numbers in brackets, such as
  `(415) 555-0100`, are now found. A bare run of digits in another form is not
  flagged; the README lists this limit (#26).

## 0.4.2 (2026-12-17)

- `which` now matches git remotes with a port (`ssh://git@host:22/o/n.git`),
  a different case (`Acme/Shop`), a trailing `/` or a leading `/` in the scp
  form. Remotes and `repo` patterns are normalized to `host/owner/name` and
  compared ignoring case; local paths keep their case. The `remote` output is
  the normalized form and never holds a user or password (#24).

## 0.4.0 (2026-12-03)

- New lens `parity`: for a port of existing code to another framework,
  library, runtime, platform or language version, it finds where the new code
  can behave differently from the old one (changed defaults, implicit
  behavior, wiring, moved configuration, outside contracts) and asks for proof
  of each.
- New lens `db-change`: for database scripts and migrations, it checks the
  target, a safe second run, failure halfway, the rollback, dependencies, run
  order, locks and proof of a trial run. It runs on the strong tier.
- Two new panels next to `sensitive`: `port` (`parity`), added to `spec`,
  `subtask`, `task` and `pr` reviews of a port task, and `database`
  (`db-change`), added to `subtask`, `task` and `pr` when the diff changes
  database scripts. The round record has `port` and `database` flags, and
  `matriarch.py gate` requires their lenses when a flag is true.
- `port` is set once per task: `plan` (and `fix`) record it on the Tasks row
  next to `Mode` (new Tasks property `Port`), `check` and `review` read it from
  there, and the gate refuses a round whose `port` differs from the earlier
  rounds. `doctor` reports a missing `Port` property as `warn`.
- The gate refuses `sensitive`, `port` and `database` values that are not
  `true` or `false`.
- `sensitive` now says "database migrations", and its docs (and the
  `always_sensitive` comment) cover `pr` reviews too, as the gate already
  applied it.
- The settings page previews and counts the new panels.

## 0.3.0 (2026-11-21)

- `setup`: new §2e, a settings review on first use. It detects what it can
  (language, time zone, tests in git, solo owner, merge methods), shows about
  ten main settings in one table with the proposed value and why, asks one
  question, validates the answer and writes only the differences. It replaces
  the question-per-group walk through the project settings. A second `setup`
  on a project skips it; settings then change through `status` or the dashboard.
- `start.md`, README and design doc describe the review.

## 0.2.2 (2026-11-21)

- Notion backend: query one data source at a time. Filter queries are the
  default; SQL only for single-source questions; never SQL across databases,
  which needs the Business plan. A failed `entitlement_required` query is
  re-run as one filter query per data source (#5).
- `memory.md` §3: new read rule "One database per query"; `status` and `tidy`
  follow it.
- `doctor`: new check "Queries" tries one filter query and, on Notion, one
  two-database SQL query, and reports `info` when the plan does not allow it.

## 0.2.1 (2026-11-20)

- `models.order`: a model now matches the longest name it contains, so
  `gpt-5-mini` is no longer read as `gpt-5` and an inverted pair is caught.
- Settings page: every field's label names its control for screen readers;
  focus stays on the reset buttons; clearer note on the personal page.
- Status lines in the README and design doc say v0.2.

## 0.2.0 (2026-11-20)

- First public release.
- `doctor` command: checks tools, settings, memory and the project hub.
- Settings page (`dashboard/settings.html`): edit, check, import and export
  settings offline; one button resets everything to the defaults.
- `models.order`: model names from strongest to weakest. A tier never gets a
  stronger model than the tier above it.
- Open-source files: contributing guide, security policy, code of conduct,
  issue and pull request templates.

## 0.1.0

- First version: memory protocol (Notion and files backends), sessions,
  goldfish reviews with a deterministic gate, settings in layers, 11 commands.
