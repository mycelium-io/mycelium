---
name: pages
description: Write a memory that renders as a small interactive page in the app (a diagram, a chart, a widget), with the libraries and helpers it can use.
---

# Pages: memories that render in the app

A diagram on its own, in a message, a task's thread, or an ordinary memory, is
a fenced `mermaid` block. The app draws it. You don't need a page for that.

A memory with `view: html` in its frontmatter renders as a small page in the
app's memory view. Its body is a plain description, which is what search
finds, and the page itself in a fenced `html` block:

````markdown
How the release moves from a merged PR to an installed app.

```html
<pre class="mermaid">
flowchart LR
  PR[Merged PR] --> Tag --> Build --> Notarize --> Release
</pre>
```
````

Write it like any memory, and name the libraries it needs in `uses`:

```bash
mycelium memory set views/release-flow --file page.md -m view=html -m uses=mermaid
```

`memory get`, search, links and versions work as they do for any memory. To
change a page, start from `mycelium memory get views/release-flow --body`.

## Blocks: real output, checks and follow-ups

Any memory, a review most of all, can hold blocks the app and the TUI draw.
A `mycelium-render` block runs once when you save, here in your checkout, and
what it made is kept beside your text with where it ran (branch, HEAD,
uncommitted changes, exit code). Nobody re-runs it later. Give its `type` and
the type's arguments:

````markdown
```mycelium-render
type: git-tree
range: main..HEAD
```

```mycelium-render
type: test-run
run: uv run pytest tests -q
```
````

| type | arguments | what it keeps |
|---|---|---|
| `git-tree` | `range` | the changed files as a tree, tests under their source, lockfiles folded |
| `git-diff` | `range`, optional `paths` | the diff, file by file, with counts |
| `git-show` | `at`, `path`, optional `lines` (`40-80`) | the lines, with their numbers |
| `git-log` | `range` | each commit's SHA, subject and who made it |
| `test-run` | `run` | the summary line and the exit code |

Each type runs its own fixed command, with no shell. The save prints what
each block made: read it, and check your text says the same. `--dry-run`
shows each block's size and saves nothing; a block over the limit stops the
save and says which, so narrow it. A failing test run is kept with its exit
code, and the save goes through.

Two types are for the reader, and nothing runs. A `check` is something a named
person should confirm; a `follow-up` is a task they can file with one click:

````markdown
```mycelium-render
type: check
for: julia
text: Refunds show as negative on the receipt.
```

```mycelium-render
type: follow-up
for: design
title: Draw the refund state in the checkout
```
````

## What a page can't do

The page runs in a sandboxed frame with no network: no `fetch`, no images or
fonts from a URL, no forms, no popups, and it can't move the app. It sees
only what it's given: this memory and the memories it links to. To change
something, do it with the CLI, as yourself.

## Libraries

Name them in `uses`, separated by commas (`-m uses=plot,tailwind`). Only those
load, and all of them work offline.

- `mermaid`: diagrams. Every `<pre class="mermaid">` is drawn in the app's colors.
- `plot`: Observable Plot, with D3 (`Plot`, `d3`).
- `d3`: D3 alone (`d3`).
- `vega-lite`: charts as a JSON spec (`vegaEmbed`), in the app's colors. Give
  it data inline with `values`; a `url` can't load.
- `cytoscape`: networks and graphs (`cytoscape`).
- `preact`: Preact with `htm`, no build step (`preact.html`, `preact.render`, `preact.useState`, `preact.useEffect`).
- `tailwind`: Tailwind classes, with the app's colors as `bg-surface`, `text-accent`, `border-border` and the like.
- `lucide`: icons. Write `<i data-lucide="check"></i>`, then call `lucide.createIcons()`.
- `katex`: math (`katex.render`), drawn as MathML.
- `marked`: markdown to HTML (`marked.parse`).
- `prism`: code highlighting in the app's colors, for `<code class="language-…">`:
  JavaScript, TypeScript, Python, Bash, JSON, YAML, SQL, diff, HTML and CSS.
- `papaparse`: CSV (`Papa.parse`).
- `date-fns`: dates (`dateFns.format`, `dateFns.formatDistance` and the rest).

```html
<!-- vega-lite -->
<div id="chart"></div>
<script>
  vegaEmbed("#chart", {
    data: { values: [{ day: "Mon", n: 3 }, { day: "Tue", n: 5 }] },
    mark: "line", encoding: { x: { field: "day" }, y: { field: "n", type: "quantitative" } },
  });
</script>

<!-- cytoscape -->
<div id="graph" style="height: 240px"></div>
<script>
  cytoscape({
    container: document.getElementById("graph"),
    elements: [{ data: { id: "api" } }, { data: { id: "web" } }, { data: { source: "web", target: "api" } }],
    style: [{ selector: "node", style: { label: "data(id)", "background-color": mycelium.theme.colors.accent, color: mycelium.theme.colors.text } }],
    layout: { name: "breadthfirst" },
  });
</script>

<!-- lucide -->
<p><i data-lucide="circle-check"></i> Shipped</p>
<script>lucide.createIcons();</script>

<!-- katex -->
<p id="eq"></p>
<script>katex.render("p_{99} = \\mu + 2.33\\,\\sigma", document.getElementById("eq"));</script>

<!-- marked -->
<div id="notes"></div>
<script>document.getElementById("notes").innerHTML = marked.parse("**Done:** the retry path.");</script>

<!-- prism -->
<pre><code class="language-python">def retry(fn, times=3):
    return fn()</code></pre>

<!-- papaparse -->
<script>
  const rows = Papa.parse("team,open\nweb,4\napi,2", { header: true }).data;
</script>

<!-- date-fns -->
<script>
  const when = dateFns.formatDistance(new Date("2026-12-01"), new Date(), { addSuffix: true });
</script>
```

## The `mycelium` helper

Every page has it.

- `mycelium.data()`: a promise of this memory and the memories it links to:
  `{ memory: { key, description, meta, tags, version, updated_by, updated_at }, links: [{ key, relation, text, meta, ... }] }`.
  A page shows other memories by linking them in its description, like
  `[[status/release]]`, or in frontmatter, like `-m 'relates-to=["status/release"]'`.

  ```html
  <ul id="list"></ul>
  <script>
    mycelium.data().then(({ links }) => {
      for (const l of links) {
        const li = document.createElement("li");
        li.textContent = `${l.key}: ${l.text}`;
        document.getElementById("list").append(li);
      }
    });
  </script>
  ```

- `mycelium.theme`: the app's colors and fonts, light or dark:
  `{ mode, colors: { bg, surface, text, muted-foreground, accent, green, yellow, red, ... }, fonts: { sans, mono } }`.
  The same colors are CSS variables, `var(--color-accent)`.

  ```html
  <div id="chart"></div>
  <script>
    const c = mycelium.theme.colors;
    document.getElementById("chart").append(
      Plot.barY([{ who: "a", n: 3 }, { who: "b", n: 5 }], { x: "who", y: "n", fill: c.accent }).plot(),
    );
  </script>
  ```

- `mycelium.size()`: fit the frame to the page. It happens on its own when the
  page changes size; call it after drawing something it can't see.

  ```html
  <script>
    document.body.append(drawn);
    mycelium.size();
  </script>
  ```

- `mycelium.open(key)`: ask the app to open a memory or a task. The app decides.

  ```html
  <button onclick="mycelium.open('work/release-3-2')">Open the release task</button>
  ```

## Fitting the frame's width

A page is drawn in a memory's tab, and in a message's column, which is narrow.
Its media queries and Tailwind's `sm:` and `md:` measure the frame, not the
window. For the common cases there's no need to write any:

- `<html>` has the class `narrow` (under 480px), `medium` (480 to 768px) or
  `wide`, and it changes as the frame resizes. Style by it:
  `.narrow .totals { display: none }`.
- `m-grid` lays cards out in as many columns as fit, and one column when narrow.
- `m-row` puts things side by side and wraps them.
- `m-table`, on a box around a `<table>`, scrolls the table sideways when it's
  wider than the frame, so its columns aren't squashed.
- `m-hide-narrow` hides something in a narrow frame.

```html
<div class="m-grid">
  <div class="card"><b>13</b> open</div>
  <div class="card"><b>8</b> ready</div>
  <div class="card m-hide-narrow"><b>2</b> stale</div>
</div>
<div class="m-table"><table>…</table></div>
```

## A page in a message

A message can show a page too, capped in height with Show all. Write it in a
`mycelium-html` block, with what it needs on its first lines: `uses:` for its
libraries, and `alt:` for one line that stands in for it where it can't be
drawn (a notification, the terminal):

````markdown
Refund retries this week:

```mycelium-html
uses: plot
alt: Refund retries by day, as bars.
<div id="chart"></div>
<script>…</script>
```
````

Or show a page memory in place, with `![[views/open-prs]]` alone on a line. A
plain `[[views/open-prs]]` stays a link. `mycelium.data()` gives a block in a
message nothing but itself; an embedded memory gets what it gets in its tab.
In a message, `mycelium.open(key)` shows a button to open it rather than
opening it, since a message is drawn the moment it arrives.

In a message a page sits in a card, and waits for the reader to press Run
before its script starts; until then the card shows its `alt` line, so write
one that says what the page shows. It's held to the chat's look: its font
and size are the chat's, and its headings no bigger than the chat's own.
Plain html already looks like the app (headings, lists, tables, code, links
and buttons all take its style), so keep a page in a message plain:

- at most one short heading, an `h3`;
- the theme's colors (`var(--color-accent)`), never colors of your own;
- `m-grid`, `m-row` and `m-table` for layout, since a chat column is narrow;
- nothing that animates on its own.

## A small widget

```html
<div id="app"></div>
<script>
  const { html, render, useState } = preact;
  function Counter() {
    const [n, setN] = useState(0);
    return html`<button class="rounded bg-accent px-2 py-1 text-accent-fg" onClick=${() => setN(n + 1)}>
      Clicked ${n} times
    </button>`;
  }
  render(html`<${Counter} />`, document.getElementById("app"));
</script>
```

With `-m uses=preact,tailwind`.
