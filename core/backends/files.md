# Backend: files

Memory as folders of Markdown files: works offline, can live in its own git
repository, and needs no account. Works only in tools that can read and write
files on the machine that holds the folders (Claude Code, Codex, an IDE chat
with file access). Chat apps without file access cannot use it; there, the
session ends with ready-to-paste updates (`../memory.md` §5).

If the `path` for a memory that uses this backend is empty, or the folder does
not exist, stop and tell the owner. Never take an empty result as "no memory".

## Layout

Two separate trees. They must not overlap, must not be inside any product
repository that goldfish search, and must not be inside `~/.matriarch/`. The
personal tree must never be inside the central tree or any shared repository.

```
<memory.central.path>/                 shared (often its own git repository)
  registry/<project-slug>.md           one row per project
  <project-slug>/
    hub.md                             Start here, Rules, People, Environment,
                                       Settings, Where we are
    decisions/<ID>.md
    questions/<ID>.md
    tasks/<ID>.md
    worklog/<YYYY-MM-DD>-<session-slug>.md
    library/<slug>.md
    standups/<YYYY-MM-DD>-<who-slug>.md
    effort/<standup stem>-<n>.md

<memory.personal.path>/                yours only, never shared
  personal/<YYYY-MM-DD>-<slug>.md
```

Registry row for a files project: `Hub` = `<project-slug>/hub.md`;
`Data sources` empty (the seven folders above are fixed). `setup` creates
`hub.md` and the seven folders.

## Row format

One file per row. A file whose name starts with `.` is never a row: queries
skip it, and the next-free-ID step ignores it. `files_tool.py` writes each change
to a `.tmp-*.md` file next to the row and then renames it over the row, so a
crash can leave a `.tmp-*.md` file behind; `tidy` lists those for the owner.

- **One-line properties** (title, ID, Status, Area, dates, people, Ref, links)
  go in front matter, one `key: value` per line, with the property names of
  `../memory.md` §2. Checkboxes are `true` or `false`. A relation holds the
  target row's ID (or IDs, comma-separated).
- **Date-times** (`Started`, `Ended`, `Period start`, `Period end`) are stored
  in UTC with `Z`: `2026-12-17T08:51Z`. Text comparison then sorts them
  correctly across time zones and daylight saving; show local time only to the
  person. A date-only filter compares as text, so a lower bound includes that
  day (`Started>=2026-12-17` matches `2026-12-17T08:51Z`) but an upper bound
  leaves that day out (`Started<=2026-12-17` does not match
  `2026-12-17T08:51Z`, because the longer string sorts after the shorter one).
  For an upper bound, use a full timestamp: `Started<=2026-12-17T23:59Z`.
- **Relations to rows without an ID** (`Standup`, `Sessions`, and `Task` on an
  Effort row) hold the target files' stems, comma-separated; for a row with an
  ID the stem is the ID. A rollup (`Tasks.Hours`,
  `Standups.Total hours`) is never stored on this backend: `status` sums
  `Effort.Hours` when it reads a task, and `standup` writes `Total hours`.
- **Multi-line properties** (Statement, Progress, Notes, Summary, Answer, Body)
  go in the body, each under its own `## <Property>` heading, written with the
  `section` command. `## ` is kept for property names: the `section` command
  writes a `## ` line in the text as `### ` (except inside a fenced code
  block) and closes a code fence the text leaves open. A `## ` line inside a
  fenced code block never starts a section. When a row has one name twice, `get`
  and `section` use the first and `get` lists it under `duplicate_sections`.
- Anything else in the body is the row's page.

```markdown
---
ID: ORD-D04
Decision: One item table for raw and prepared items
Status: Proposed
Area: ORD
Decided by: <name>
Date: 2026-11-16
Ref: ORD-DB-02
Superseded by:
---
## Statement
Decision: …
Status: …
```

**Child pages** (prompts, reports, packets, findings) live in a folder named
after their parent file without `.md`:
`tasks/ORD-API-03/Prompt · ORD-API-03.data.md`. A child's own children go in a
folder named after the child. In titles, replace `/` with `-`
(`Findings · zoom-out · claude-code-opus · 2026-11-16.md`).

## Operations

`files_tool.py` next to this file does the routine work:
`python3 ROOT/core/backends/files_tool.py <command>`. It prints JSON; an error
is `{"error": …}` with exit code 1.

| Operation | How |
| --- | --- |
| `find_registry` | `query <central>/registry` |
| `read_page` | `get <file>` (properties, `## ` sections, body) |
| `schema` | the tables in `../memory.md` §2 (files have no stored schema) |
| `query` | `query <dir> Key=Value Key=a\|b Key!=Value Key~text Date>=YYYY-MM-DD` |
| `create_row` | `new <dir> <ID or slug> Key=Value …`, then `section` for multi-line properties; fails if the file exists |
| `update_row` | `set <file> Key=Value …` for one-line properties; `section <file> <Name> <textfile>` for multi-line ones |
| `child_page` | write `<parent without .md>/<title>.md` |
| `edit_page` | `section <file> <Name> <textfile>` (for example the hub's `Where we are`) |
| `tidy` check | `check <central>` lists leftover `.tmp-*.md` files older than one hour, rows with a section name twice and rows it cannot read; it changes nothing |

A row that cannot be read (not UTF-8, or no permission) is skipped by `query`,
which prints a `{"warning": "row skipped", …}` line naming the file. When you
see one, tell the owner which files were skipped. A UTF-16 file is read, and
the next write saves it as UTF-8. `doctor` and `tidy` list unreadable rows.

Two sessions running `set` or `section` on the same row at the same time can
still lose one of the updates: the tool reads, changes and writes the row with
no lock. This is the "one writer per task" limit (`docs/roadmap.md`).

## Sharing the central memory between people

Put the central tree in its own git repository.

- `git pull` at the start of the session, and again right before the claim
  check and before choosing a new ID.
- Commit and push right after creating a claim row (Work log, In progress), any
  row with a new ID, and any change to a row another session may touch (Tasks,
  Decisions, Open questions, the hub). Then the next person's pull sees it.
- A push rejected because someone else pushed first: pull, check whether the
  same row or ID was changed, resolve with the owner if it was, then push.

The personal tree is never pushed to a shared remote.
