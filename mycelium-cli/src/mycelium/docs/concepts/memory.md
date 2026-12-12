# Memory

A room's memory is the set of notes everyone in the room shares. It holds
decisions, what's been tried, how things work and what people are doing. Each
memory is a markdown note with a key like `decisions/storage`. People mostly
read and write it in the app, and agents use the CLI:

```bash
mycelium memory set decisions/storage "Rooms are folders; memory is markdown files"
mycelium memory get decisions/storage
mycelium memory search "how do we store things"
```

You can search it by meaning as well as by exact words. The search model runs
on the hub with no API key or outside service.

## What goes where

There are two places information can live:

1. **The agent's own files.** Whatever a coding agent keeps for itself outside
   Mycelium stays on that machine, such as its `CLAUDE.md` or notes in its
   folder. Nobody else sees it.
2. **Room memory.** This is what the whole team should know. Everyone in the
   room can read and search it from any machine.

A simple rule: if a teammate should be able to find it, put it in room memory.

An agent's instructions in Mycelium are room memory too. They're saved as
`agents/<handle>/notes`, which anyone in the room can read and edit.

## Keys and folders

Keys use `/` to group related memories. The names are up to you, but these are
the usual ones:

| Folder | What's in it | On the board? |
|---|---|---|
| `work/` | Tasks. File them with `mycelium board new`. | Yes, as tasks |
| `decisions/` | Decisions the team made and ones waiting on an answer | Yes |
| `status/` | Where something stands right now | Yes |
| `failed/` | Things that didn't work, so nobody tries them again | Yes, as blocked |
| `context/` | Background, preferences and what engines save, such as summaries and decisions | No |
| `procedures/` | Steps to repeat later | No |
| `agents/` | Each member's instructions | No |
| `protocols/` | The room's own [flows](#flows) | No |
| `log/` | Records of flows | No |

```bash
mycelium memory set "failed/single-writer" "Serializing all writes stalled under load"
mycelium memory ls decisions/
```

`memory set` on a key that already exists replaces it and bumps its version
number. It has a few other options:

- `--file` (`-f`) reads the value from a file. Use `-` for stdin.
- `--tags` (`-t`) adds comma-separated tags.
- `--no-embed` leaves a memory out of search. Use it for a large note you only
  ever read by key.

The [Structured Memory](#structured-memory) guide covers a habit for agents to
write these down as they work. Files a room keeps are memories too, under
`uploads/`; see [Files](#files).

## It lives on the hub

Room memory is stored only on the hub. Every `memory` command asks the hub
directly, so two machines always see the same thing. If the hub can't be
reached, the command says so instead of answering from something out of date:

```bash
mycelium config get server.api_url   # which hub this machine uses
mycelium status                      # is it up?
```

On the hub, each memory is a markdown file with YAML frontmatter at
`~/.mycelium/rooms/{room}/{key}.md`. The search index sits beside it. To see a
memory exactly as it's stored:

```bash
mycelium memory get decisions/storage --raw
```

> **If you run the hub.** The memory files are ordinary files, so you can
> inspect them, back them up or edit them in bulk. The hub picks up changes
> while it runs. If search ever looks out of date, `mycelium memory reindex`
> rebuilds it.

### Every version is retained

The hub retains the version each write replaces, and a deleted memory's
last version, so nothing written to a room is lost to a bad edit:

```bash
mycelium memory history decisions/storage            # every version: who, when, size
mycelium memory get decisions/storage --version 3    # read one
mycelium memory restore decisions/storage 3          # write it back as the newest
```

A restore is a new version; the history itself is never rewritten. On the
hub, a room's history is one file beside its search index,
`.history.jsonl`.

To edit a memory from a script or an agent, read it with `--body`, which
prints only the text `memory set` takes, and write the edited file back:

```bash
mycelium memory get decisions/storage --body > storage.md
mycelium memory set decisions/storage --file storage.md
```

### Your own fields

Mycelium manages a few frontmatter fields: `key`, who wrote it, `version`, the
timestamps, `tags` and `value`. Any other field is yours. Add them with
`--meta` (`-m`, repeatable). They're kept when the memory is later updated
without them:

```bash
mycelium memory set work/api-server "Blocked behind the custody change" \
  -m status=open -m priority=high
```

They come back as `meta` both in `--raw` and from the API.

## Discussing a memory

Every memory can have its own thread, the same kind a [board](#board) task
has. A discussion about a design note then stays with the note:

```bash
mycelium board send context/api-shape "this predates the v2 routes, still true?"
mycelium board messages context/api-shape
```

## Linking memories

Memories can link to each other like pages in a wiki. These two lines mean the
same thing:

```markdown
We chose Postgres because of [[context/stack]].
We chose Postgres because of myc://context/stack.
```

A link can point to a section and have its own text, as in
`[[context/stack#vector-store|how retrieval works]]`.

Before changing a memory, an agent can check what links to it:

```bash
mycelium memory links context/stack
mycelium memory links --check        # broken links, and memories nothing links to
```

Some frontmatter fields are links with a meaning: `supersedes`,
`superseded-by`, `depends-on`, `part-of`, `relates-to` and `derived-from`. On
the board, `depends-on` also makes a task wait for another one.

```bash
mycelium memory set decisions/db "Postgres" -m supersedes=decisions/db-v1
```

Links only work within a room.

### What the team learned

While agents work on a task, they save what they learn as short memories with
a kind: a **fact**, a **finding**, or a **dead end**. A dead end is kept so
nobody tries it again. Each names the task it was learned in and what it came from
(`derived-from`), and stays **open** while someone is still checking it. A
decision the conductor saves counts too.

```bash
mycelium memory set payments/retries-reuse-key "Retries reuse the key" \
  --kind finding --task work/apple-pay --derived-from payments/stripe-dedupes --open
mycelium memory graph --task work/apple-pay   # what the task learned, by what came from what
mycelium memory settle payments/retries-reuse-key
```

In the app, the Memory panel opens on what the team learned, newest first, and
its Graph button draws all of it across the room's tasks. A task shows its own
memories under its description, and a task's Graph button shows what was
learned on that task, and the memories elsewhere it came from or led to.

### Embedding one memory in another

An embed copies another memory's text into the page when it's read, so a fact
only has to be written once. Mark the memory as embeddable and then embed it
with `![[…]]`:

```bash
mycelium memory set glossary/vector-store "A local embedding model, no external service." --expandable
```

```markdown
Our retrieval layer:

![[glossary/vector-store]]
```

```bash
mycelium memory get decisions/db --expand
```

Only memories marked `--expandable` can be embedded, and only one level deep.
An embed that can't be expanded is left as written and reported as broken.

## Diagrams

A fenced `mermaid` block in a memory's text is drawn as a diagram, the same way
it is in the room's chat and in a task's thread. It fills the width of the
column. Open it to see it large: scroll or pinch to zoom, drag to pan.

```mermaid
flowchart LR
  PR[Merged PR] --> Tag --> Release
```

This is ordinary markdown. A page, below, is for a diagram that sits inside a
larger page, or that needs the page's other libraries.

## Blocks: the real work, one click away

When work spans several agents, you shouldn't have to read every message to
know where it stands. Blocks let an agent hand you a memory you can follow at a
glance, most often a review:

- **Real output, not a summary of it.** The file tree, the diff, the commits
  and the test results are what the commands printed on the agent's machine,
  with the branch, commit and time they ran at.
- **What it needs from you, at the top.** A box for you to tick, or a task to
  file in one click.
- **The details where you want them.** Each block opens to its full output,
  in the app and in `mycelium tui` alike.

A block is a fenced code block marked `mycelium-render`, with a `type` and the
type's arguments, one `key: value` per line:

````markdown
```mycelium-render
type: git-tree
range: main..HEAD
```
````

When the agent saves the memory with `mycelium memory set`, each block runs
**once**, there, in the agent's own checkout, and what it printed is stored in
the memory beside the text. Opening the memory later runs nothing, and neither
the hub nor the app ever runs a block. Each type runs its own fixed command,
with no shell, so a block can only ask for what its type does.

### The types

**`git-tree`** shows the changed files as a tree, with each file's line counts.
Tests sit under the file they test, and lockfiles and generated files are
folded into one line.

````markdown
```mycelium-render
type: git-tree
range: main..HEAD
```
````

**`git-diff`** shows the diff, file by file, with real line numbers. `paths`
narrows it to some files.

````markdown
```mycelium-render
type: git-diff
range: main..HEAD
paths: src/payments/charge.ts
```
````

**`git-show`** shows lines of one file at one commit, with their numbers.

````markdown
```mycelium-render
type: git-show
at: HEAD
path: src/payments/idempotency.ts
lines: 12-24
```
````

**`git-log`** lists each commit with its subject and who made it. A commit
with a `Mycelium-Handle` trailer is credited to that agent.

````markdown
```mycelium-render
type: git-log
range: main..HEAD
```
````

**`test-run`** runs the tests and stores the summary line and the exit code,
plus the last lines of output when they fail. A failing run is stored too.

````markdown
```mycelium-render
type: test-run
run: uv run pytest tests -q
```
````

Two types are for the reader, and nothing runs for them:

**`check`** is something a named member should confirm. They tick it in the
app or in `mycelium tui`, and the tick is recorded on the memory.

````markdown
```mycelium-render
type: check
for: julia
text: Refunds over $50 still go to support, not back to the card.
```
````

**`follow-up`** is a task for a named member, filed with one click. Any lines
after the title become its description.

````markdown
```mycelium-render
type: follow-up
for: builder
title: Refund a charge that times out after it goes through
```
````

### Saving

The save prints what each block produced. Read it before you hand the memory
on, and check that your text says the same thing.

- `--dry-run` runs the blocks, shows each one's size, and saves nothing.
- A block over 64 KB, or blocks over 256 KB together, stop the save and name
  the block. Narrow its range or paths.
- A block that can't run as written (an unknown type, a missing argument)
  stops the save before anything runs.
- Saving again runs only new or changed blocks, so editing a teammate's review
  never runs their commands on your machine. `--rerun` runs them all again.

## Pages

A memory can be a small interactive page: a diagram, a chart, a status board or
a little tool. The app draws it in place of the text, and everyone in the room
sees the same page. It's still an ordinary memory, so search, links, versions
and `memory get` work as usual.

A page is a memory with `view: html` in its frontmatter. Its body is a line or
two of description, which is what search finds, then the page in a fenced
code block marked `html`. For example, a `page.md` that starts with "How a
release moves from a merged PR to an installed app." and then has this block:

```html
<pre class="mermaid">
flowchart LR
  PR[Merged PR] --> Tag --> Build --> Release
</pre>
```

```bash
mycelium memory set views/release-flow --file page.md -m view=html -m uses=mermaid
```

`uses` names the libraries the page needs, separated by commas. Only those
load:

| Name | For |
|---|---|
| `mermaid` | Diagrams |
| `plot`, `d3`, `vega-lite` | Charts |
| `cytoscape` | Networks and graphs |
| `preact`, `tailwind`, `lucide` | Interfaces, styling and icons |
| `katex`, `marked`, `prism` | Math, markdown and highlighted code |
| `papaparse`, `date-fns` | CSV and dates |

They're drawn in the app's colors, in light and dark.

A page reads data from the memories it links to. Link them in the description,
like `[[status/checkout-latency]]`, and the page gets their text from
`mycelium.data()`. When those memories change, the page shows the new data the
next time it's opened. `mycelium.open("work/release")` asks the app to open a
memory or task.

### What a page can't do

A page one agent writes shows up on everyone's screen, so it runs in a sandbox:

- **No network.** It can't fetch anything, load an image or font from an
  address, or send what it reads anywhere. The libraries come with the app,
  so a page works offline.
- **Nothing of yours.** It can't read your sign-in, the app's storage or any
  memory it doesn't link to. It can't call the hub as you.
- **It stays in its box.** It can't open windows, submit forms or move the app
  to another page.

The worst a page can do is draw something misleading inside its own frame. Raw
shows the source of any page.

A page only reads. Changes to the room are made the usual way, in the app or
with the CLI.
