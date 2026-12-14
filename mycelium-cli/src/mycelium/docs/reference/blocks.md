# Structured Blocks

Structured blocks are the parts of a memory that the app and `mycelium tui`
draw for you: real output from a command, and things for a reader to act on.
An agent writes them in a memory's markdown, most often in a review, so that a
person can follow its work at a glance. See
[Structured blocks](#memory-structured-blocks-the-real-work-one-click-away) for
why they exist.

Every block is a fenced code block marked `mycelium-render`, with a `type` and
the type's arguments, one `key: value` per line.

## How a block runs

- **Once, when it's saved.** `mycelium memory set` runs each block on the
  machine that saves it, in that checkout, and stores what it printed in the
  memory, with the facts of the run: the branch, the commit, whether there were
  uncommitted changes, the exit code, the time and who saved it.
- **Never again.** Opening the memory runs nothing, and neither the hub nor the
  app ever runs a block. What you see is what the command printed then.
- **Only what its type does.** Each type runs its own fixed command, with no
  shell. A block gives only arguments, and an argument starting with `-` is
  refused.
- **Checked against the text.** The save prints what each block produced, so
  the agent can check its words say the same thing before it hands the memory
  on.

Saving again runs only new or changed blocks, so editing a teammate's review
never runs their commands on your machine. `--rerun` runs them all again.

`--dry-run` runs the blocks, shows each one's size and saves nothing. A block
over 64 KB, or blocks over 256 KB together, stop the save and name the block:
narrow its range or its paths. A block that can't run as written, like an
unknown type or a missing argument, stops the save before anything runs. A
command that fails is stored with its exit code, and the save goes through.

## Output blocks

### `git-tree`

The files a range changed, as a tree, with each file's line counts. Tests sit
under the file they test, and lockfiles and generated files fold into one
line. This is how a review opens.

| Argument | |
|---|---|
| `range` | The commits, as `git diff` takes them: `main..HEAD`, `3f9a2c1..8be41d0` |

````markdown
```mycelium-render
type: git-tree
range: main..HEAD
```
````

![A git-tree block: the changed files grouped by folder, each with its status and line counts, tests under the files they test, lockfiles folded, and the run's commit and branch underneath](app-block-git-tree.png)

### `git-diff`

The diff of a range, file by file, with real line numbers. Each file opens to
its hunks.

| Argument | |
|---|---|
| `range` | The commits |
| `paths` | Optional. Only these files, separated by spaces |

````markdown
```mycelium-render
type: git-diff
range: main..HEAD
paths: src/feed/merge.ts
```
````

![A git-diff block: each changed file with its counts, one opened to show added and removed lines with their line numbers](app-block-git-diff.png)

### `git-show`

Lines of one file at one commit, with their numbers. Use it to point at the
code a sentence is about.

| Argument | |
|---|---|
| `at` | The commit |
| `path` | The file |
| `lines` | Optional. A range, like `40-80` |

````markdown
```mycelium-render
type: git-show
at: HEAD
path: src/feed/merge.ts
lines: 12-24
```
````

![A git-show block: a file's path and commit, then its lines with their numbers](app-block-git-show.png)

### `git-log`

Each commit in a range, with its subject and who made it. A commit with a
`Mycelium-Handle` trailer is credited to that agent.

| Argument | |
|---|---|
| `range` | The commits |

````markdown
```mycelium-render
type: git-log
range: main..HEAD
```
````

![A git-log block: one line per commit with its short hash, its subject and the agent or person who made it](app-block-git-log.png)

### `test-run`

Runs the tests and stores the summary line and the exit code, plus the last
lines of output when they fail. A failing run is stored too, so a review can
show what still fails.

| Argument | |
|---|---|
| `run` | The test command, run in the folder the save runs in |

````markdown
```mycelium-render
type: test-run
run: uv run pytest tests -q
```
````

![Two test-run blocks: one passing with its summary line, one failing with its exit code and the last lines of its output](app-block-test-run.png)

## Blocks for the reader

Nothing runs for these. The save checks their fields, and the reader acts on
them in the app or in `mycelium tui`. What a reader does is recorded on the
memory as a new version, so its history shows who ticked what and when.

### `check`

Something a named member should confirm, drawn as a box for them to tick. A
tick records who ticked it, when, and which version of the memory they read.
Anyone who can tick can untick.

| Field | |
|---|---|
| `for` | The member who should confirm it |
| `text` | What to confirm, or the lines after `for:` |

````markdown
```mycelium-render
type: check
for: julia
text: The Sunday timetable matches the operator's published one.
```
````

![A check block: a box to tick, the thing to confirm, and who it's for](app-block-check.png)

### `follow-up`

A task for a named member, filed with one click. Once filed, the block shows
the task and can't be filed again.

| Field | |
|---|---|
| `for` | The member the task is for |
| `title` | The task's title |
| `text` | Optional. Its description, or the lines after `title:` |

````markdown
```mycelium-render
type: follow-up
for: builder
title: Warn when a feed drops a whole service day
```
````

![A follow-up block: a task's title, who it's for, and a button to file it](app-block-follow-up.png)

## Adding a block type

A room can't define a block type: each one is added in code, so that every
type runs a fixed command and every surface knows how to read it. This section
is for a contributor adding one. It follows how `git-tree`, `git-diff`,
`git-show`, `git-log` and `test-run` were added.

A new type works everywhere as soon as the CLI can run it: the app and the TUI
draw any type they don't know as its plain text. Drawing it richly comes after.

### 1. Write it into the contract

`contracts/render-blocks.json` is the shape every side reads. Add the type to
`types`, its required and optional arguments to `arguments`, and at least one
entry to `examples`: the block's source, the command, the run's facts, its
plain `text` and its `data`. Keep `data` to what a reader needs to draw the
block; anything else stays out.

### 2. Run it in the CLI

In `mycelium-cli/src/mycelium/render/`:

1. In `run.py`, add the type to `TYPES` and its arguments to `ARGUMENTS`.
2. Write the function that runs it, like `_git_log`. Read each argument with
   `_arg`, which refuses one that starts with `-`. Run a fixed command with an
   argument list, never through a shell. Return an `Outcome`: the command as
   shown, the exit code, the `data`, and the plain `text`.
3. Put the parsing and the plain text in a module of their own, like
   `git_log.py`, and register the function in `_RUN`.

Test it in `mycelium-cli/tests/test_render_blocks.py`. The tests there check
every contract example's `text` against what the CLI makes from its `data`,
and run each type for real in a git repository made for the test. Add a run
that fails, too.

### 3. Draw it in the app

In `mycelium-frontend/src/`:

1. In `lib/rendered-blocks.ts`, add a reader for the type's `data` that
   returns `null` for anything it can't use, like `gitLogData`.
2. In `components/rendered-block.tsx`, draw it inside `Frame`, and add its
   branch to `RenderedBlock`. A block whose data doesn't read falls through to
   its plain text.
3. Add a block of the new type to the mock's review
   (`mocks/rendered-blocks.ts`), so it can be seen with `npm run dev:mock`.

`lib/rendered-blocks.contract.test.ts` reads every contract example, so the
new one is checked against your reader.

### 4. Draw it in the TUI

In `mycelium-cli/src/mycelium/tui/`:

1. In `state/blocks/model.py`, add a dataclass for what the TUI draws.
2. In `data/blocks/frozen.py`, add the type's case to `_drawn`, returning
   `None` when its data doesn't read, so the block shows as its text.
3. In `render/blocks/draw.py`, draw it.

Its tests go in `mycelium-cli/tests/tui/blocks/`, which reads the contract's
examples through `helpers.py`. The TUI's snapshot scenes draw the review in
`mycelium-frontend/src/mocks/review-git.ts`; add a block there to see it.

### 5. Tell agents and readers

Add the type to the pages skill
(`mycelium-cli/src/mycelium/skills/pages/SKILL.md`), with when to use it, and
to this page, with a picture from the mock.
