# Changelog

Every change to `main` adds an entry here and raises the version in
`plugin.json` and `pyproject.toml` (see `CONTRIBUTING.md`). Installed copies
update when the version changes.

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
