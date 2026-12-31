# kDrive as a place for Matriarch memory

- Status: Reviewed by a fresh session, waiting for the owner's approval. No code before that.
- Owner: repository owner · Task: none · Issue: none yet
- "kDrive" is read as Infomaniak kDrive.
- Decisions relied on: central memory is shared per project and is the source of
  truth; each person's memory stays private; no code before the spec is approved.

## Problem

Matriarch keeps memory in Notion or in a local folder (`files`). A team that
stores its work on kDrive cannot keep a project's memory there safely. Pointing
the `files` backend at a folder synced by the kDrive app looks like it works,
but two people editing one row can lose an edit without any warning:

- Infomaniak documents that the online version generally wins, and the losing
  local version is kept only on that computer, with `_conflict` in its name. It
  is not uploaded [1].
- `files_tool.py` at 0.7.1 treats such a copy as a normal row. Tested: with
  `ORD-D01.md` and `ORD-D01_conflict.md` in one folder, `query` returns both and
  `check` reports nothing. A person can then read an outdated decision as current.

## Goals and non-goals

Goals:

1. A person can put a project's central memory, their personal memory, or both on
   kDrive. Each is chosen separately and per project; Notion stays the default.
2. A sync conflict is shown on the computer that holds the copy, and the copy is
   never read there as a current row.
3. The documentation says plainly which apps can reach kDrive.

Non-goals: replacing Notion; real locks; a hosted Matriarch server.

## Decision

Everything here is Proposed (repository owner decides).

Build in two phases. Phase 1 is what this spec asks approval for.

**Phase 1: the kDrive desktop folder.** Keep the `files` backend and its layout.
Add a setting that says the folder is synced by kDrive, and make the tools handle
sync conflicts.

**Phase 2: kDrive without the desktop app**, for claude.ai, ChatGPT and cloud
sessions. It gets its own spec, after the checks listed under Open questions.

| App | Notion today | kDrive, phase 1 | kDrive, phase 2 |
| --- | --- | --- | --- |
| Claude Code on a computer | yes | yes | yes |
| Codex on a computer | yes | yes | yes |
| Cloud sessions, including claude.ai project threads | yes | no | goal |
| claude.ai chat | yes | no; paste-ready updates only | goal |
| ChatGPT | depends on plan | no; paste-ready updates only | to be checked |

### How earlier central-memory decisions map to kDrive

| Decision | On kDrive |
| --- | --- |
| Central is the source of truth | Unchanged. The online kDrive copy is the reference. |
| Access is per project | One shared kDrive folder per project, each with its own `registry/`. Sharing one parent folder would expose every project. |
| Personal memory is private | A separate, unshared folder. The existing check that the two paths do not overlap applies. |
| The leader controls the hub through permissions | Not confirmed. The pages read do not say whether one file can have narrower rights than its folder. Until the trial shows it, only the skills enforce this rule, which is weaker than Notion. |
| One-way sync from central to a personal replica (#20, parked) | Not covered. The desktop app already keeps a local copy of the central folder. |

Teammates must be users of the kDrive organization. An external user who installs
the desktop app sees no data [2], so phase 1 does not work for them.

### Simultaneous edits

kDrive sync gives no lock, and neither does Notion. Phase 1 lowers the risk and
makes conflicts visible; it does not remove them.

- Work log rows are one file per session, so they rarely collide.
- Two people creating the same ID while out of sync produces a conflict copy. It
  is resolved as case 3 under *Resolving a conflict*.
- A claim is visible to others only after both computers have synced. Teams
  should assign each task an owner and not rely on the claim check alone.

## Alternatives considered

| Option | Why not now |
| --- | --- |
| Document "point `files` at kDrive" and change nothing | Conflict copies are read as rows. |
| A new `kdrive` backend with its own layout | Same files and same operations as `files`; it would duplicate the backend. |
| kDrive REST API first | Reaches cloud sessions, but needs a token stored in each environment. Safe overwrite (refuse if the file changed) was not confirmed; the official reference could not be read from here. |
| A community MCP connector first | No official kDrive MCP server was found. One community server documents remote access and says claude.ai is the only client it has verified [3]. It is a beta, and the team would have to host it and trust it with a kDrive token. |
| WebDAV | Not available on kSuite Free, kSuite Standard, my kSuite or my kSuite+. Infomaniak describes it as for occasional use and recommends the app to avoid file loss [4]. |
| A git repository inside the synced folder | Two sync systems writing the same `.git` folder can corrupt it. Use git or kDrive, not both. |
| Wait | Reasonable if every member mainly uses claude.ai or cloud sessions, since phase 1 does not serve them. |

## Contract

**Settings** (`memory.central` and `memory.personal`, also inside a `projects:`
entry):

```yaml
memory:
  central:
    backend: files
    path: <kDrive folder>/<Project> memory
    sync: kdrive        # none (default) | kdrive
```

`sync` is used only when the effective backend is `files` and ignored otherwise.
So a `projects:` entry that switches one project to Notion, and inherits
`sync: kdrive` from the user level, stays valid. No new invariant is needed.

**Conflict copy.** A `*.md` file whose name without `.md` is
`<row name>_conflict<tail>`. The trial gives the exact `<tail>`, and the pattern is
anchored at the end of the name. If the tail turns out to be empty, a file counts
as a copy only when `<row name>.md` is beside it; otherwise it stays a normal row
and `check` lists it under `possible_conflict_copies`. A row such as
`merge_conflict_guide.md` is therefore still returned. These rules apply whatever
`sync` says, because the tool does not read settings.

**`files_tool.py`**

| Command | Change |
| --- | --- |
| `query` | Leaves copies out. Prints `{"warning": "conflict copy skipped", "file": …}` for each to stderr, exit code 0, like today's `row skipped`. |
| `get <file>` | Also returns `hash` (SHA-256 of the file's bytes), `conflict_copies` (list, only when there are any) and `is_conflict_copy: true` for a copy. |
| `new` | Returns `hash`. Refuses a name that matches the copy pattern. |
| `set <file> [--expect <hash>] Key=Value …` | Returns the new `hash`. Exit 1 with `changed since read` when the hash differs. Exit 1 when the target is a copy or has one beside it. |
| `section <file> [--expect <hash>] <Name> <textfile>` | Same as `set`. |
| `resolve <copy> --keep row\|copy\|both [--new-id <ID or file name>]` | New, see below. |
| `check` | Adds `conflict_copies` and `possible_conflict_copies`. |

The `--expect` hash is computed from the same bytes the command then edits. It
catches a change that reached this computer between reading and writing. It cannot
catch an edit that has not synced yet.

**Resolving a conflict.** The session shows both versions and the owner chooses.
The command always writes and reads back the saved text before it replaces or
removes anything, comparing bytes. If any step fails, the copy stays. It accepts a
file from either `check` list, once the owner confirms it is a copy.

1. **Keep the row** (`--keep row`): save the copy's full text as the child page
   `<row name>/Conflict · <date> · <n>.md`, then remove the copy.
2. **Keep the copy** (`--keep copy`): save the row's full text as that child page,
   replace the row with the copy's text, then remove the copy.
   When the row no longer exists (one person deleted it), `--keep row` saves the
   copy as the child page and leaves the row deleted; `--keep copy` renames the
   copy to `<row name>.md`.
3. **Two different rows with one name** (`--keep both --new-id <new name>`): the
   copy becomes `<new name>.md` and the row is untouched. Its `ID` property is set
   only when it already has one; Work log, Standups, Effort and Library rows do
   not. The new name passes the same checks as `new`, and the command fails if the
   file exists. The session then lists every row that holds the old name in `Ref`,
   `Blocked by`, `Blocks`, `Task`, `Decision`, `Superseded by`, `Standup` or
   `Sessions`, and every child page under `<old name>/`. It asks the owner which
   ones belong to the renamed row, and changes only those.

**Line endings.** Today `write_atomic` writes in text mode, so a row with Windows
line endings can gain a stray carriage return on each write on Windows. `new`,
`set` and `section` will write `\n` only and normalize what they read.

`core/memory.md` §4 gets one more exception: any row may be changed to resolve a
conflict copy, with the owner's answer, and the Work log row says what was kept.
For a personal row, only its own child page says so; nothing goes to central.

**`matriarch.py doctor`**, when the effective backend is `files` and `sync` is
`kdrive`: `warn` for each conflict copy; `warn` for a `.git` folder at or above the
memory path; `info` that it cannot see whether sync has finished.

**Skills and core files**

- `core/backends/files.md`: a "Sharing through kDrive" section: folder per
  project, members of the organization, keep the folder available offline (version
  4 stores files online-only by default on macOS and Windows [5]), no git inside,
  the resolve steps, and: with `sync: kdrive`, every `update_row` and `edit_page`
  passes `--expect` with the hash from the last `get` or write.
- `core/settings.md`: the `sync` key, its values, that it is ignored unless the
  backend is `files`, and that a `projects:` entry using a local or git folder
  sets `sync: none` when the user level says `kdrive`.
- `core/session.md`: run `check` on each memory path whose own `sync` is `kdrive`,
  at session start and before closing, and resolve what it lists. A scheduled run asks nothing: it reports the
  copies and changes nothing.
- `skills/setup`: offers Notion, a local folder or a kDrive folder for each memory.
  For kDrive it writes the person's `projects:` entry (`match`, `backend: files`, `path`, `sync`)
  first, then looks for the registry in that path. It asks whether the project is
  new or shared by someone else. When joining and the registry is missing, it says
  the folder may not have synced and stops; it creates a registry only for a new
  project. For personal memory it asks the owner to confirm the folder is not
  shared, because the tool cannot see sharing.
- `skills/tidy`: lists the copies. With `sync: kdrive`, its schedule must run on a
  computer that has the synced folder.
- `skills/doctor`: reports the three `doctor` lines above.
- `README.md`: the app table above, without the phase 2 column.

## Risks and mitigations

| Risk | Mitigation |
| --- | --- |
| The conflict copy exists only on one person's computer | Checked at the start and end of every session there. If that person never opens a session, nobody else learns of it. This limit is documented. |
| The real file name or behavior differs from the documentation | The trial comes before code. If its result changes the Contract, the owner approves the spec again. |
| A session reads an old copy because sync is paused or offline | The tool cannot detect it. `doctor` and the kDrive section say so. |
| Members can edit the hub | Test permissions in the trial; if they cannot be narrowed, state it in `setup`. |
| Version history cannot undo a bad edit | Infomaniak's version page speaks of Office files [6]; Markdown is not confirmed. Do not promise recovery. |

## Out of scope

- Phase 2 code.
- Moving an existing Notion project to kDrive. Phase 1 serves new memories.
- The Inbox, `share` and `migrate` parts of the central memory design.

## Open questions

Trial, needed before phase 1 code. It takes two members of one kDrive
organization, both with the desktop app, and a test folder with no real data.
Both work offline and then reconnect. All writes use today's `files_tool.py`
(`new`, `set`, `section`), because it replaces files by renaming, which a sync app
may handle differently from a text editor.

1. What is the exact name of a conflict copy, and which version ends up online,
   when both edit one file, when both create the same name, and when one edits and
   the other deletes?
2. Can a member have read-only access to `hub.md` and edit access to the other
   folders? If not, `setup` states that hub protection is by the skills only.
3. Are names that start with `.tmp-` synced? If not, nothing changes. If they are
   and leave files or conflicts on the other computer, the temporary file moves
   outside the synced folder, and the Contract is updated for approval.

Before the phase 2 spec:

4. Does the kDrive API offer an overwrite that is refused when the file changed,
   and a create that is refused when the name exists?
5. Can a token be limited to one folder? The clients read here describe only a
   general `drive` scope.
6. Who would host a remote connector, and does ChatGPT accept it?

## Implementation plan

### Files

| Path | Change | Why |
| --- | --- | --- |
| `docs/design.md` | Modify | design first |
| `core/backends/files_tool.py` | Modify | copies, `hash`, `--expect`, `resolve` |
| `core/tools/matriarch.py` | Modify | `doctor` lines |
| `settings/schema.json`, `settings/defaults.yaml` | Modify | `sync` key |
| `dashboard/template.html` | Modify | show the `sync` key |
| `core/backends/files.md`, `core/session.md`, `core/settings.md`, `core/memory.md` | Modify | Contract |
| `skills/setup/SKILL.md`, `skills/tidy/SKILL.md`, `skills/doctor/SKILL.md` | Modify | Contract |
| `README.md`, `CHANGELOG.md`, `plugin.json`, `pyproject.toml` | Modify | minor version |
| `tests/test_repo.py` | Modify | tests below |

Generated files come from `scripts/build.py`. Each sub-task from 2 on writes its
failing tests first, and ends with `scripts/build.py --check` and `pytest` green.

### Sub-tasks

1. **Trial** (owner and one teammate). Files: this spec. Done when questions 1 to
   3 have answers here. Check: read them.
2. **Row tool.** Files: `docs/design.md`, `files_tool.py`, tests. Depends on 1.
   Done when tests T1 to T8 pass. Check: make a copy by hand, then run `query`,
   `check` and `resolve`.
3. **Settings and doctor.** Files: `settings/*`, `matriarch.py`, the dashboard,
   `core/settings.md`, `skills/doctor`, tests. Depends on 2. Done when T9 to T11
   pass. Check: run `matriarch.py doctor` with a `kdrive` test folder.
4. **Skills and documentation.** Files: `files.md`, `session.md`, `memory.md`,
   `setup`, `tidy`, `README.md`, the `docs/design.md` status line, version files,
   tests. Depends on 3. Done when
   T12 passes. Check: run `setup` once as the first person and once as a joiner
   with an empty folder; the joiner must be stopped.

### Done when

- T1: given a row and its copy, `query` returns only the row, and stderr names
  the copy.
- T2: given a row named `merge_conflict_guide`, `query` still returns it.
- T3: given a row with a copy, `get` lists the copy; `get` on the copy marks it.
- T4: given a row with a copy, `set` and `section` exit 1 on the row and on the
  copy, and both files are unchanged.
- T5: given a file changed after `get`, `set` and `section` with the old hash exit
  1 and change nothing; with the current hash they succeed and return the new one.
- T6: `new` refuses a name that matches the copy pattern.
- T7: `resolve` with `row`, `copy` and `both` gives the results described above;
  the losing text is in the child page; a failed save, or an existing new ID,
  leaves both files unchanged. Also: a copy whose row is gone, a row without an
  `ID`, and a row with Windows line endings.
- T8: given copies in several folders, `check` lists all and changes nothing.
- T9: given no `sync` key, existing `files` settings stay valid.
- T10: given `sync: kdrive` at user level and a `projects:` entry with `backend:
  notion`, `config` reports no error.
- T11: `doctor` warns for a copy and for a `.git` folder at or above the path, and
  prints the sync reminder as `info`; without `sync: kdrive` it prints none.
- T12: `core/backends/files.md`, `core/settings.md`, `core/session.md` and the
  `setup` and `tidy` skills mention `sync: kdrive`; `core/memory.md` holds the
  conflict exception; `README.md` holds the app table.

### Locked tests

`tests/test_repo.py`, for the cases above, once the owner approves them.

## Sources

Read on 2026-12-31.

1. [Sync conflicts](https://www.infomaniak.com/en/support/faq/2403/resolve-a-synchronization-conflict-in-the-kdrive-app)
2. [Sharing organization folders](https://www.infomaniak.com/en/support/faq/1793/kdrive-manage-sharing-and-access-to-organization-folders)
3. [Community kDrive MCP server](https://github.com/sstolz/kdrive-mcp-server)
4. [WebDAV](https://www.infomaniak.com/en/support/faq/2409/connect-to-kdrive-via-webdav)
5. [Desktop storage modes](https://www.infomaniak.com/en/support/faq/535/kdrive-desktop-app-v4-manage-the-synchronization-and-storage-modes-for-online-and-offline-files)
6. [File versions](https://www.infomaniak.com/en/support/faq/2384/kdrive-manage-file-versions)

## As built

Not built yet.
