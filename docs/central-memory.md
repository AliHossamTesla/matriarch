# Central memory for teams: design

- **Status:** agreed design, not built yet. Phase 0 is a manual trial.
- **Related issues:** #20 (`sync`), #21 (`standup`).
- **Extends:** [`design.md`](design.md) §4.1 and [`../core/memory.md`](../core/memory.md).

## 1. Problem

Today each person on a team keeps the project memory in their own Notion. Nobody
else can open it. The team has no single place where decisions, tasks and
documents meet, and a team leader cannot see or steer what is written.

## 2. The model

```
                 Team leader
  rules, roles ──▶     │  ▲
  send updates ──▶     ▼  │ ◀── get updates
              ┌──────────────────┐
              │  Central memory  │  one per project, shared
              └──────────────────┘
        ▲   │          ▲   │          ▲   │
  send  │   ▼ get      │   ▼          │   ▼
   Member's Notion  Member's Notion  Member's Notion
   (personal, with a read-only replica of the central)
```

- **Central memory:** one shared Notion space per project. It is the single
  source of truth for the team.
- **Personal memory:** each person's own Notion. Nobody else can access it. It
  holds private work and a complete, read-only replica of the central memory.
- **Team leader:** sets rules and roles, and approves the items that need
  approval. The leader also sends and gets updates like any member.
- **Members:** send updates to the central memory and get updates from it.

## 3. Where the central memory lives

One shared Notion workspace for the team, with one teamspace per project.

- Every team member is a member of that workspace. Personal workspaces stay
  separate and private.
- Access to a project is teamspace membership, not a shared link. A link can be
  forwarded; membership cannot.
- Rejected: one workspace per project. It multiplies logins and connections for
  no gain.
- Fallback when the Notion plan has no closed teamspaces: one page per project,
  shared with named people.

## 4. What the central memory holds

| Part | Holds | Who edits |
| --- | --- | --- |
| Hub | Start here, Rules, People and roles, Settings, Where we are | leader only |
| Decisions, Open questions, Tasks, Work log | the existing databases (`core/memory.md` §2) | members, by the rules in §7 |
| Docs | document trees published by members | the publisher; others comment |
| Inbox | items waiting for the leader's approval | written by sessions, cleared by the leader |

- Every row and page carries **Source** (who sent it, and a link to the original
  in their personal memory) and **Sent at**.
- **A doc for every finished task.** When a task is done, a doc is recorded in
  Docs and linked to the task: what was built, the decisions it used, and how
  it was verified.
- **Never in the central memory:** drafts, personal notes, study, personal
  lessons, anything the owner has not chosen to share.

## 5. Getting data in

### 5.1 One-time move (`migrate`)

1. The leader migrates first. The leader's data becomes the baseline.
2. Then each member, one at a time.
3. The session reads the member's existing project databases and lists the
   candidates. The member chooses what to send. Default selection: Decided
   decisions, open questions, active tasks and docs.
4. A duplicate, or a decision that contradicts one already in the central
   memory, is never merged silently. It becomes an Open question for the
   leader.
5. The central memory assigns new IDs. The old ID is kept in Source, because IDs
   from different people can collide.

### 5.2 New items

- Anything the team needs goes straight to the central memory as it happens, as
  Matriarch does today. Anything private goes to personal memory. When unsure,
  the session asks.
- Documents move with `share` (publish):
  - It copies a page and its child pages into Docs, under a parent the owner
    picks, and keeps their inner structure.
  - The original stays in personal memory. The copy links back to it.
  - Sharing again updates the same central page; it never makes a second copy.
  - If someone edited the central page since the last share, `share` stops and
    asks, so nobody's edit is lost.
  - Rejected: moving the page. The owner would lose the working draft, and
    edits would collide.

## 6. Getting data out (`sync`, #20)

Personal memory keeps a complete replica of the central memory.

1. **One way: central to personal.** The replica is read-only. A local edit is
   overwritten on the next sync. New items go to the central memory or through
   `share`.
2. **Incremental.** Only rows and pages changed since the last sync are copied.
   Notion is slow and rate-limited; a full copy each time does not scale.
3. **When:** on demand, and at the start and end of each session (a setting).
4. **Mapping:** each replicated row keeps the central ID and URL, so a re-sync
   updates the same row. Rows superseded or deleted centrally are marked, not
   dropped.
5. **Report:** the sync lists what changed: new decisions, claimed tasks,
   published docs. This is also "what changed since your last session" in
   `status`.

## 7. How the leader stays in control

Two layers:

1. **Notion permissions** are the hard limit. Only the leader edits the hub.
   Members can edit the databases and Docs and can only comment on Rules and
   Settings.
2. **Matriarch rules** in the hub's Settings. Each kind of item is either
   **direct** (written at once) or **review** (goes to the Inbox until the leader
   approves). Default:

| Item | Mode |
| --- | --- |
| Work log rows | direct |
| Status of a task you own | direct |
| New open question | direct |
| Decision with status Proposed | direct |
| Decision moved to Decided | review |
| New task | review |
| Doc entering the official Docs | review |
| Change to Rules or Settings | review |

- The leader's `status` shows the Inbox. The leader approves, rejects or edits
  each item. Every action is written to the Work log.
- The weekly `tidy` adds a report for the leader: who sent what, what waits in
  the Inbox, and stalled tasks.
- **Limit:** Notion grants edit access per database, not per kind of change. A
  member can still mark a decision Decided by hand. The skills never do it
  without approval, and the Work log shows who changed what.

## 8. Connector limit

A chat app's Notion connector (claude.ai, ChatGPT) reaches one workspace at a
time. Work that reads one workspace and writes another (`sync`, `share`,
`migrate`) therefore runs in Claude Code or Codex, with two Notion MCP entries:
one for the central workspace and one for the personal one.

In chat apps, connect the central workspace, since that is what every session
works on. The personal replica then waits for the next sync, which catches up
everything at once.

## 9. Standups (#21)

A `standup` command and a new **Standups** database in the central memory. Each
run reports what the person did since their last standup, with estimated hours
per item. The estimate counts the work around the chat, not only the chat. When
the session cannot pin an item down, it asks one question at a time until it
can. Details are in #21.

## 10. Plan

### Phase 0: manual trial, no code

1. Create the shared workspace and a teamspace for one project. The leader owns
   it.
2. Run the current `setup` and create the hub and databases inside the
   teamspace.
3. Set permissions as in §7. Check which Notion plan page-level permissions
   inside a teamspace need, and whether closed teamspaces are available.
4. Each member connects their Notion connector to the shared workspace. Personal
   workspaces stay as they are.
5. Work this way for one to two weeks and record what gets in the way.

### Phase 1: code, after the trial

- `setup` gets two modes: **create** for the leader and **join** for a member,
  who adopts the hub by its URL.
- Roles (Leader, Member) in the hub's People section; the skills follow them.
- Settings: the direct and review table; the Inbox database; Source and Sent at
  on every row.
- New commands: `migrate`, `share` (publish), `sync` (#20), `standup` (#21).
- `status`: the leader's Inbox, and "what changed since your last session".
- `plan` and `check`: record the task doc in Docs when a task is done.

### Later

The parked items in [`roadmap.md`](roadmap.md) (atomic claims, an event journal)
and a database server behind Matriarch. They wait until this Notion setup has
been tested by a real team.
