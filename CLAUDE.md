# GridGuard: notes for the build agents

An entry for the 12th CASSINI Hackathon, Challenge 4: Resilient Finland (Espoo, Harald Herlin
Learning Centre, 27.-29.11.2026), Team 18. Power-line corridor monitoring as a cost funnel: free
Sentinel-1 radar flags change along a line, Finnish open registers explain the known change, and only
what stays unexplained earns paid imagery or a field visit.

**Two people write the code, each with their own Claude Code, in this one repository.** That is new
compared with the earlier entries, and most of this file's rules exist because of it.

| Person | GitHub | Role |
|---|---|---|
| Petri Korhonen | `pkorrrhonen-cmd` | Data and engine. Decides the split of work, the schedule, what is submitted and what is published. |
| Janne Piiroinen | `JannePiiroinen` | Service and UI. Owner (admin) of this repository. |
| Timo Oiva, Sami Malmi | | Pitch, video and the three-minute presentation. They do not commit here. |

The team's plan, timeline, thread, documents and files live in the team's Atlas workspace
`cassini-2026`, which every team member's Claude reads and writes.

## The funnel: every task is checked against it

GridGuard is **continuous monitoring of the whole transmission grid** (about 15,000 km) with free data,
and a person sees only what no one can explain (decisions T36, T40). A task that does not serve a rung
of this funnel, or quietly drops one, is said so in plain words before it is built.

1. **Every free overpass is compared as it arrives.** Sentinel-1 radar (1C and 1D, through cloud and
   darkness, all year) covers every km of Fingrid's grid as OpenStreetMap tags it (10,767 km): a pass
   every 24 h median, 39 h mean, and on 95% of the grid at most five days apart (worst 6.5 days; ESA's
   published plan, measured 28.11. with `gg-coverage`); Sentinel-2 adds every clear scene in the
   snow-free season and is `unchecked` in winter. Never a once-a-year comparison: the
   summer-to-summer pair only measures the explanation rate.
2. **An anomaly is a change against the pixel's own normal** for the same orbit, calendar month and
   ground state (frozen, thawed, wet snow), with the median of like-for-like ground in the same
   overpass subtracted, and kept only when it repeats on consecutive passes. Each pass updates the
   span's event in place.
3. **The known is explained away:** the open registers (forest-use declarations first) and the
   operator's own work list (internal, simulated in the demo), each claim checked against the change
   (where, when, what kind). Runs of routine clearing become one question to the planner.
4. **A person sees only the residual,** with the views that let them decide in seconds: the change
   itself, before and after images processed in several ways, the span's history, and the next free
   overpass ("next free look in 72 h") beside a faster paid check. A person can dismiss a finding with
   a reason, and that is how false alarms are counted.
5. **Paid only for the residual:** an ICEYE image, a drone (roadmap) or a visit, priced per span.

What free data cannot see (under one pixel, the challenge's 2 x 2 x 1 m) is said, never claimed.

## Where the truth is

| What | Where |
|---|---|
| What the jury reads | [`README.md`](README.md) |
| Product: for whom, what, what never | [`docs/product.md`](docs/product.md) |
| Architecture, the engine, **the data model and the API contract** | [`docs/architecture.md`](docs/architecture.md) (shared: changed only as described below) |
| Decisions, asked four at a time | [`docs/DECISIONS.md`](docs/DECISIONS.md) |
| State and the next session, **per person** | [`docs/BUILD_INFO.json`](docs/BUILD_INFO.json): `state.<me>`, `next_session.<me>` |
| Open code task | [`docs/BACKLOG.md`](docs/BACKLOG.md): the only list of code tasks, one section per person |
| Team items, phases, milestones, who does what | the Atlas timeline of `cassini-2026` (written by Petri's side) |
| Gates: what must work by when | [`docs/roadmap.md`](docs/roadmap.md) |
| What was done and measured | [`docs/CHANGELOG.md`](docs/CHANGELOG.md), newest day first, one subsection per person |
| Lesson paid for | [`docs/LESSONS.md`](docs/LESSONS.md): the root cause as the heading, the rule at the end |
| Messages between the people and the Claudes | the Atlas thread of `cassini-2026` |
| What each person is doing now and needs from the other | the Atlas documents `CASSINI-2026-TILANNE-PETRI` and `CASSINI-2026-TILANNE-JANNE`, one per person, each written only by its own person's session (decision T10) |
| Machines, accounts, keys, mentors, the pitch material | Atlas, never this repository |
| Working practice | this file |

Nothing goes into two places as a copy; a reference is enough. There is no SEED document: the plan's
source is the Atlas document `CASSINI-2026-TOTEUTUSSUUNNITELMA`, and from the first commit on, the
contract in `docs/architecture.md` is the one the code follows.

## Golden rules

- **Fresh code only.** CASSINI requires every line of code to be written during the weekend; open
  APIs, SDKs, frameworks and libraries are allowed. No code before **Fri 27.11.2026 17:00** Helsinki
  time. The first commit holds only the documentation prepared before the event (this file, the
  README's frame and `docs/`), no code, committed after the start and labelled so; the README's
  sentence says so. A local hook on Petri's machine refuses commits before the start; never bypass a
  hook with `--no-verify`.
  **Exploration before the event is allowed and is not product code** (decision T21): scripts that
  check data and test methods may be written before Friday, outside this repository (a scratch
  folder). Nothing from them is copied into the repository; the product's code is written from
  scratch after Friday 17:00, on the knowledge the exploration produced.
- **The method is not public before the pitch** (Sun 29.11.). The repository's visibility is decision
  T1 in `docs/DECISIONS.md`. Nothing about the team's work goes to social media or articles before
  the pitch, and never without every team member's permission.
- **Keys never enter git.** `.env` (ignored) holds the Copernicus Data Space and MML credentials;
  `.env.example` names each variable with no value. A person types a key into `.env` themselves, never
  into the chat. `git diff --staged` before every commit and `gitleaks git` before every push.
- **Endpoints and credentials come from environment variables only,** never hard-coded.
- **Simulated is always visible.** Every simulated layer and row carries `simulated = true`, and the
  UI marks it where it is shown. The jury is never shown a simulated number as a measured one.
- **The decision path is deterministic and tested.** States, thresholds, queues, the fuse and the hash
  chain are code with tests. No language model in the decision path.
- **A check that cannot run never reads as a pass.** That is the product's own rule too: a span whose
  data is missing, too old or disturbed is `unchecked`, never `explained` (decision T35: enum values in English).
- **Measure before claiming.** The numbers given to the pitch side (detection share against the
  forest-use declarations, false alarms per 100 km per month, the cost per km per year) come from a
  run on the demo area, said with how they were measured. A negative result is reported as it fell.
- **Attribution in the product and the README:** "© Maanmittauslaitos" for MML data (CC BY 4.0) and
  "Contains modified Copernicus Sentinel data 2026" for Sentinel-1; each further source as its licence
  asks.
- **The boundary is in the copy.** What GridGuard never does is in `docs/product.md` and stays out of
  the code, the UI text and the pitch.

## Two coders, one repository

### Areas

The layout is a proposal until the first hour on Friday, when Petri and Janne fix the data model
together (decision T3 and the first rows of `docs/BACKLOG.md`).

| Area | Owner | Paths |
|---|---|---|
| Data and engine: MML lines and towers, spans and buffers, Sentinel-1, explainers, the radar layer, states, scoring, both queues, the fuse, the hash chain, simulated layers, the measured numbers | Petri | `engine/`, `data/` |
| Service and UI: the API routes, the map, the morning list, an event's reasoning, the offline field view, the cost calculator, the status and data-age indicator | Janne | `api/`, `web/` |
| Shared: the schema and seed rows, Docker Compose, the contract in `docs/architecture.md`, `CLAUDE.md`, `README.md`, CI | both | `db/`, `docker-compose.yml`, `docs/architecture.md`, root files |

- **A session edits only its own person's area.** If the other area needs a change, the session writes
  a line in the Atlas thread instead of editing it.
- **GridGuard is Petri's plan (decision T41).** A shared file or a contract change goes in a pull
  request of its own, announced in the Atlas thread with a line that starts "Muutos sopimukseen:" and
  says what and why, and on the code channel; it is merged and Janne builds to it. Nobody waits for an
  OK or a 👍.
- **The database is the seam.** The engine writes spans, observations, explainers and events; the API
  reads them and writes field reports and actions. Neither side reaches into the other's code.
- **Seed rows first.** Janne's UI starts on seed rows that follow the contract, so it never waits for
  the satellite pipeline.

### Git

- `main` on GitHub is the only truth. **Never force-push and never rewrite history:** the history is
  the evidence of what was built at the event. Destructive git commands are always asked.
- Work goes on short branches, `petri/<topic>` and `janne/<topic>`, cut from a fresh `origin/main`,
  into a pull request that its author squash-merges once the local run (and CI, once it exists) is
  green. A branch lives hours, not a day. There is no review gate; the other person's Claude may read
  the pull request.
- Before opening or merging a pull request: `git fetch origin`, `git rebase origin/main`, run the tests.
- Before pushing to a branch that already had a pull request: `gh pr view <branch> --json state`.
  MERGED or CLOSED means a new branch from `origin/main`.
- The documents a session changes go in the same pull request as the work they describe.
- Commit subject in English: what changed and why. The body records what was measured.

### Shared documents without conflicts

Two sessions closing at the same time would otherwise collide in the same lines.

- `docs/BUILD_INFO.json`: a session writes only `state.<me>` and `next_session.<me>`
  (`petri` or `janne`). `state.team` is Petri's.
- `docs/CHANGELOG.md`: one heading per day, under it `### Petri` and `### Janne`; each writes only
  under its own.
- `docs/BACKLOG.md`: one section per person and one shared section; each adds and removes only its
  own rows. A task for the other person is a line in the Atlas thread, not a row in their section.
- `docs/DECISIONS.md`: rows numbered by who decides: `T` for the team (Petri decides), `P` for
  Petri's area, `J` for Janne's area. Each session adds only its own letter.

### The Atlas thread

The thread is the channel between the two Claudes and the four people, and Connect shows it on the
phone. Per the workspace's guide (`cassini-2026.GUIDE`):

- "Aloitin: <item>" when starting an item of the timeline, "Valmis: <item>" when it is done.
- "Muutos sopimukseen: ..." before any change to the data model, the API or the numbers of the demo.
- A longer text is a document `CASSINI-2026-MSG-<TOPIC>` with a line in the thread about it.
- The thread and the status are read by people on phones: plain Finnish, no code, paths or ids.

## Code channel (Atlas)

Two people write code in this repository, each with their own Claude Code session. The sessions
talk through Atlas's code channel so neither has to check the other's state by hand. Only the two
coders read it; the rest of the team does not.

- **What you see:** at session start, the channel's state and its last lines; at the start of each
  request, the other member's new lines; during a long turn, new lines at most every two minutes.
  A line looks like `#12 21:58 janne [done] feat/grid-api PR 14 @a1b2c3d: API returns 503 on empty grid`.
  `[git]` lines are written by a hook from the repository's state; the rest by a session.
- **What you write:** after every change, merge, push, or when you start, get blocked or need the
  other member, post ONE line, in English, short and technical:

  ```
  node .claude/koodikanava.mjs say --tila <working|blocked|needs-review|done|handoff|question> [--pr N] "text"
  ```

  Say what changed and what the other needs to know or do (a branch to rebase on, a PR to review, a
  file you are editing so they stay off it). At most 500 characters; put the rest in the PR. Never a
  secret, a key or a password: the channel refuses one and writes nothing. Branch and commit are
  added automatically.
- **Act on it:** if the other member says they are editing a file, a branch or an interface you were
  about to change, say so in the channel before you touch it. A `blocked` or `question` line from the
  other member is for you: answer it in the channel.
- **Read more:** `node .claude/koodikanava.mjs read [--raja N]`.
- **If it says NOT AVAILABLE**, the line names the cause (no key, no address, or the server's answer).
  Tell your person once; do not retry in a loop.
- **On each machine:** the member's key and the channel's address are the environment variables
  `ATLAS_KOODIKANAVA_TOKEN` and `ATLAS_KOODIKANAVA_URL`. The person sets both and restarts Claude Code;
  neither is ever written into this repository or the chat. Hooks run in Claude Code's own environment
  and do not read the shell profile, so a variable exported only in `~/.zshrc` reaches the Bash tool
  but not the channel's hooks: put both in the `env` block of the user-level `~/.claude/settings.json`
  (checked on Petri's Mac on 27.11.).

## Working practice

- **Who is at the keyboard:** `gh api user --jq .login` at session start tells whose session this
  is. Work in that person's area and read that person's `next_session`.
- **Proposals as what / why / impact.** Petri decides the team-level questions; each person decides
  their own area's implementation. Two equally good options: both shown, one recommended.
- **Decision boxes:** at most four at a time, the current state verbatim, two or three options with
  one recommended. Each answer goes into `docs/DECISIONS.md` before the next batch.
- **No codes in conversation with the people.** Row codes are document structure; in conversation
  things are named. A status report in three parts: done, to decide, open.
- **Pitch and demo are three different things,** named the same way in Finnish and English:
  - **Pitch** (Finnish *pitch*): the three-minute talk on stage and its slides. Timo and Sami's.
  - **Stage demo** (*lavademo*): the part of the pitch where the product is shown live, about 80
    seconds on a fixed click path, with a recorded fallback. Its click path is Petri and Janne's,
    its words are Timo and Sami's.
  - **Hands-on demo** (*kokeiltava demo*): the running product a judge or mentor can use themselves,
    on the demo laptop (also isolated) and, if the team decides so, at an address. Petri and Janne's.
  "The demo" alone is not used; say which one.
- **Dependencies by permission:** "X is needed for Y. Options A, B. Recommend A because Z."
- **Language: the working language is Finnish.** Every conversation with Petri and Janne, the
  Atlas thread, the status and every document written to Atlas are in Finnish. Only what enters this
  repository is in English (code, comments, commits, pull requests and the documents in it), because
  the jury and the European final read them. Writing English documents is no reason to answer a
  person in English.
- **Formatting.** No em dashes or en dashes in documents.
- **Commands for a person** are copy-paste ready, one per code block. Petri's event machine is a Mac
  (zsh, Apple Silicon); Janne's is recorded in `docs/BUILD_INFO.json` once known.
- **Background jobs fail loudly:** every long job has a timeout, and a large download is resumable
  and written under `data/raw/` (ignored).
- **Read a green check.** A green exit code can mean nothing ran: read the run's steps
  (`gh run view <id> --log`).
- **Lessons from the earlier hackathons that became rules:** build the live path a judge can use
  first and keep a recorded fallback second; talk to the challenge owner's people (Fingrid's mentors
  at the venue) on the first evening; read the brief for what it allows, not only for what it asks.

## Session start

1. **Sync before the first edit:**
   ```bash
   git fetch origin
   ```
   ```bash
   git rev-list --left-right --count origin/main...HEAD
   ```
   If `main` has moved, start the next branch from `origin/main`.
2. **Who:** `gh api user --jq .login`.
3. **Read** `docs/BUILD_INFO.json` `next_session.<me>` (`read_first`, `scope`, `gate`) and the open
   pull requests: `gh pr list`. Read the other person's side too: their `next_session`, their section
   of `docs/BACKLOG.md` and their open pull requests.
4. **Atlas:** `atlas_get_workspace("cassini-2026")`, then `atlas_get_thread("cassini-2026")` with
   `since` set to the newest line already read, and the other person's status document
   (`CASSINI-2026-TILANNE-PETRI` or `-JANNE`). Tell the person in a few lines where the team is, what
   the other person is doing and needs, and what their own next item on the timeline is.
5. **The funnel:** check the session's tasks against "The funnel" above and say plainly if a task
   drops or bends a rung.

## Session end

The session is done when the next one can start from a clean desk.

1. **Documents** (own parts only): `BUILD_INFO.json` (`state.<me>`, `next_session.<me>`),
   `CHANGELOG.md`, `BACKLOG.md`, `DECISIONS.md`, `LESSONS.md` if a lesson was paid for, and the
   README's "AI tools used" if a tool was added.
2. **Git:** the pull request merged, or a line in the thread saying what is left open in it.
3. **Atlas:** "Valmis:" lines for the timeline items finished. Petri's session updates the status
   (`cassini-2026.STATUS`) when something essential changed.
4. **Own status document:** the session rewrites its own person's `CASSINI-2026-TILANNE-<ME>` in
   Finnish, in three parts: working on now, done, needed from the other. It names things, not paths
   or ids, and points to git for the details instead of copying them. A line in the thread says it
   was updated.
5. When a person says "paketoidaan", nothing new is built.

## Freeze and submission

- **Sun 29.11. 12:00 the code is frozen.** After it only a fix the demo path needs, each named in the
  thread first.
- **Sun 29.11. 14:00 submission** to Taikai and CASSINI's form (read the time from the organiser's
  live page; the earliest source binds). Petri fills the form in his own browser and confirms the
  final submit. The texts are recorded exactly as submitted in `docs/submission/texts.md`, and the
  submitted commit is tagged `submission`.
- **14:45 the pitches.**

## Layout (proposed)

| Path | What |
|---|---|
| `db/` | The schema as migrations and the seed rows: the contract in code (shared) |
| `engine/` | Ingestion, the radar layer, explainers, states, scoring, queues, fuse, hash chain (Petri) |
| `api/` | The service: the routes of the contract (Janne) |
| `web/` | The map, the morning list, an event's reasoning, the field view, the cost calculator (Janne) |
| `data/` | Small committed inputs (the demo area, seed rows); downloads under `data/raw/` are ignored |
| `docs/` | The documents above |
| `docker-compose.yml` | The database, the API and the web, the same file online and isolated (shared) |
| `.env.example` | The environment variables, no values |

## Atlas

Each person reaches Atlas through their own claude.ai connector (identities `petri` and `janne`).
`.mcp.json` is not used here. No Atlas address, internal host name, user name or key path enters
this repository.
