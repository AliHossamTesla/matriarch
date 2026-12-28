---
name: standup
description: What I did since my last standup, with estimated hours - collect the person's own sessions, tasks, decisions, commits and PRs for the period, estimate hours per item from measured session time, ask about unclear items, and write one Standups row with its Effort rows after the person approves. Use when someone asks for their standup, a progress report or hours since last time.
license: Apache-2.0
---

# matriarch:standup — what I did, and how long it took

## Before you start

Matriarch's shared files live in the plugin root (`ROOT`): in Claude Code
`${CLAUDE_PLUGIN_ROOT}`; in other tools two folders above this file; when this
skill was uploaded alone (claude.ai), the `matriarch/` folder next to this file.
Read `ROOT/core/session.md`, `ROOT/core/memory.md`, `ROOT/core/settings.md` and
`ROOT/core/voice.md` now.

A standup is a report for one person: the person running it. It never
estimates for someone else. It reads and writes only the central memory (and
counts the person's own personal rows without reading their text), so it runs
in every tool, chat apps included. It is not a decision and needs no review;
a team leader can comment on the row.

## 1. Load and find the period

`session.md` §1–3. Name: `<Project> · standup`, Type = Planning,
Ref = `STANDUP`. The person is `user.name`; when it is empty, ask once and
suggest saving it (`session.md` §3).

If the hub has no Standups or Effort database, or the Work log has no
`Started`/`Ended`: stop and point the owner to `setup` → "add missing
databases".

Query **Standups** with `Who` = `user.name`, newest `Period end` first.
- **Start** = that row's `Period end`.
- No earlier standup: ask once for the start, default the last 7 days.
- **End** = now.

## 2. Collect

One database per query (`memory.md` §3):

- **Work log:** the person's rows (`Who` = `user.name`) dated on or after the
  start's date, not Archived. On `files`, filter dates as
  `backends/files.md` says (a date-only upper bound leaves that day out).
- **Effort:** the person's earlier Effort rows, through their Standups, to read
  their `Sessions`. **Skip** every Work log row already linked there.
- **Leave for the next standup** every Work log row with no `Ended`: it is
  still running (this standup's own row is one of them).
- **Tasks** named by the remaining rows' `Ref`.
- **Decisions, Open questions, Library** rows the person created in the period.
- **Repository**, when reachable: `git log --author=<each user.git_authors
  entry> --since=<start>` and the person's pull requests in the period
  (`gh api`). `git_authors` values are for queries only; never write them into a
  row.
- **Personal memory:** only the count and dates of the person's Personal rows in
  the period, never their text (`memory.md` §4b).

## 3. Group into items

- One item per task ID.
- Other work by Ref (`DISC`, `STATUS`, `REVIEW`, …), one item per Ref.
- Personal work as one generic item, "study and notes", with no content, unless
  the owner says otherwise.

## 4. Measured session time

For each counted Work log row:

| Row | Time | Confidence |
| --- | --- | --- |
| `Ended − Started` under 4 h, within one day | that span | High |
| longer than 4 h, or across days | capped at 4 h | Low (a question candidate: "this session was open 9 h; how much was work?") |
| Done, no times, on Notion | the row's created and last-edited times | Medium |
| Done, no times, on `files` | no fallback | Low |

This is measured session time, not a lower bound: work outside the session
(reading, testing, meetings) is what the questions are for. First-to-last
commit time per item is shown as a cross-check; it is never added.

## 5. Draft

Per item: a range (for example 2 to 3 h) and a confidence. High when measured,
Medium when inferred, Low when guessed. The proposed hours are the range's
midpoint, rounded to 0.5.

## 6. Ask about Low items only

At most **3 questions** per run, one at a time, about the Low items with the
most hours first ("did you test this outside the session?", "was there a
meeting about it?"). An item still unclear stays Low.

## 7. Show one table and wait

One table: item, task, range, proposed hours, confidence, note. Then
`Blockers` and `Next` (drafted from the rows; the person edits them). The
person corrects everything in one reply. **Write nothing before they approve.**

## 8. Write

1. One **Standups** row: `Entry` = `<Who> — <period end date>`, `Who`, `Date`,
   `Period start`, `Period end`, `Confidence`, `Blockers`, `Next`, `Summary`.
   `Confidence` is the lowest confidence among the items that hold at least a
   quarter of the hours.
2. One **Effort** row per item: `Entry`, `Standup`, `Task` (when the item is a
   task), `Sessions` = the Work log rows it counted, `Hours` = the approved
   number, `Confidence`, `Note`.
3. Where the backend has no rollup (`files`, or a hub noted `Rollups: computed
   by the skill`), also write `Total hours` = the sum of the Effort rows.
4. `session.md` §5.

**Corrections, no redo.** While this session is open it may fix its own rows
(`memory.md` §4). A later correction goes into the next standup as an Effort
row with `Note` = `correction to <standup Entry>`, linked to the same Task;
only such a row may have negative `Hours`. Earlier rows are never edited.
