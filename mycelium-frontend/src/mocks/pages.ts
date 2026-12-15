// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * A room of pages in messages: the kinds an agent might post, side by side, so
 * the look holds up next to itself and the screenshots have a vignette of it
 * (`screenshots/shots.ts`, `pages`). Each is a `mycelium-html` block written
 * the way the pages skill says, with the app's tokens and layout classes and
 * an alt line, and one is a page memory embedded with `![[key]]`. Invented:
 * the shop's checkout team in release week.
 */

import type { MockMemory, MockMessage, RoomFixture } from "./fixtures";
import { mockId } from "./ids";

export const PAGES_ROOM = "release-week";

const BOOT = Date.now();
const ago = (mins: number): string => new Date(BOOT - mins * 60_000).toISOString();

const page = (alt: string, html: string, uses?: string) =>
  "```mycelium-html\n" + (uses ? `uses: ${uses}\n` : "") + `alt: ${alt}\n` + html.trim() + "\n```";

let n = 0;
const said = (who: string, text: string, mins: number): MockMessage => ({
  id: mockId(`pages-${++n}`),
  sender_handle: who,
  message_type: "broadcast",
  content: text,
  created_at: ago(mins),
});

// Small shared styles a page might bring: cards, chips and a meter. Every
// color is a token, so each draws right in light and dark.
const CARD = `<style>
.card { border: 1px solid var(--color-border); border-radius: 8px; padding: 10px 12px; background: var(--color-surface); }
.card b { display: block; font-size: 20px; line-height: 26px; }
.card span { color: var(--color-muted-foreground); }
.up { color: var(--color-green); } .down { color: var(--color-red); }
</style>`;

const STATUS = page(
  "Checkout this week: orders, double charges, confirm time and refunds.",
  `${CARD}
<div class="m-grid">
  <div class="card"><b>1,284</b><span>orders</span> <span class="up">+9%</span></div>
  <div class="card"><b>0.4%</b><span>double charges</span> <span class="up">down from 2.1%</span></div>
  <div class="card"><b>212 ms</b><span>p50 confirm</span></div>
  <div class="card m-hide-narrow"><b>38</b><span>refunds</span> <span class="down">+4</span></div>
</div>`,
);

const CHART = page(
  "Refund retries by day this week, as bars. Thursday is the high at 12.",
  `<style>
.r { display: grid; grid-template-columns: 36px 1fr 28px; gap: 8px; align-items: center; padding: 3px 0; }
.b { height: 10px; border-radius: 3px; background: var(--color-accent); }
.d { color: var(--color-muted-foreground); } .v { text-align: right; font-family: var(--font-mono); }
</style>
<h3>Refund retries</h3>
<div id="bars"></div>
<script>
  const days = [["Mon", 4], ["Tue", 9], ["Wed", 3], ["Thu", 12], ["Fri", 6]];
  document.getElementById("bars").innerHTML = days
    .map(([d, v]) => '<div class="r"><span class="d">' + d + '</span><div class="b" style="width:' + (v / 12) * 100 + '%"></div><span class="v">' + v + "</span></div>")
    .join("");
</script>`,
);

const TABLE = page(
  "Three open incidents: one paging, two watched.",
  `<style>
.chip { display: inline-block; padding: 0 6px; border-radius: 999px; font-size: 12px; }
.page-now { background: color-mix(in srgb, var(--color-red) 18%, transparent); color: var(--color-red); }
.watch { background: color-mix(in srgb, var(--color-yellow) 18%, transparent); color: var(--color-yellow); }
</style>
<h3>Open incidents</h3>
<div class="m-table"><table>
  <thead><tr><th>Incident</th><th>Since</th><th>Owner</th><th>State</th></tr></thead>
  <tbody>
    <tr><td>Apple Pay sheet times out on iOS 17</td><td>09:12</td><td>@builder</td><td><span class="chip page-now">Paging</span></td></tr>
    <tr><td>Refund webhook arrives twice</td><td>Tue</td><td>@reviewer</td><td><span class="chip watch">Watching</span></td></tr>
    <tr><td>Slow confirm on the EU region</td><td>Mon</td><td>@ops</td><td><span class="chip watch">Watching</span></td></tr>
  </tbody>
</table></div>`,
);

const TIMELINE = page(
  "The release so far: branch cut, QA passed, staging live, production at 14:00.",
  `<style>
ol.tl { list-style: none; padding: 0; margin: 0; }
ol.tl li { position: relative; padding: 0 0 10px 20px; }
ol.tl li::before { content: ""; position: absolute; left: 4px; top: 6px; width: 8px; height: 8px; border-radius: 50%; background: var(--color-accent); }
ol.tl li.todo::before { background: none; border: 1.5px solid var(--color-faint); }
ol.tl li::after { content: ""; position: absolute; left: 7.5px; top: 16px; bottom: -2px; width: 1px; background: var(--color-border); }
ol.tl li:last-child::after { display: none; }
.when { color: var(--color-muted-foreground); font-family: var(--font-mono); font-size: 12px; margin-left: 6px; }
</style>
<h3>Release 3.2</h3>
<ol class="tl">
  <li>Branch cut <span class="when">Mon 10:00</span></li>
  <li>QA passed, 214 checks <span class="when">Tue 16:40</span></li>
  <li>Staging live <span class="when">Wed 09:15</span></li>
  <li class="todo">Production <span class="when">Thu 14:00</span></li>
</ol>`,
);

const DIAGRAM = page(
  "How a refund moves: requested, checked against the charge, then paid back or sent to support.",
  `<pre class="mermaid">
flowchart LR
  A[Refund asked] --> B{Matches a charge?}
  B -- yes --> C[Paid back]
  B -- over $50 --> D[Support]
  B -- no --> E[Declined]
</pre>`,
  "mermaid",
);

const CHECKLIST = page(
  "Launch checklist: 4 of 6 done. Left: the status page and the support macro.",
  `<style>
.meter { height: 6px; border-radius: 3px; background: var(--color-border); overflow: hidden; margin: 4px 0 10px; }
.meter i { display: block; height: 100%; width: 66%; background: var(--color-green); }
ul.cl { list-style: none; padding: 0; margin: 0; }
ul.cl li { padding: 2px 0; } ul.cl li.done { color: var(--color-muted-foreground); text-decoration: line-through; }
</style>
<h3>Launch checklist <span style="color: var(--color-muted-foreground); font-weight: 400">4 of 6</span></h3>
<div class="meter"><i></i></div>
<ul class="cl">
  <li class="done">☑ Feature flag on for staff</li>
  <li class="done">☑ Load test at twice last year's peak</li>
  <li class="done">☑ Rollback rehearsed</li>
  <li class="done">☑ Release notes written</li>
  <li>☐ Status page entry drafted</li>
  <li>☐ Support macro for refund questions</li>
</ul>`,
);

/** A page memory, embedded in a message below with `![[…]]`. */
const BOARD: MockMemory = {
  key: "views/release-board",
  value:
    "Who holds what in release week, from the board.\n\n```html\n" +
    `${CARD}
<div class="m-grid">
  <div class="card"><b>@builder</b><span>Apple Pay timeout, refunds</span></div>
  <div class="card"><b>@reviewer</b><span>Reviews for 3.2, webhook dedupe</span></div>
  <div class="card"><b>@ops</b><span>EU latency, the production push</span></div>
</div>` +
    "\n```",
  meta: { view: "html" },
  created_by: "lead",
  version: 2,
  updated_at: ago(40),
};

export function pagesRoom(): RoomFixture {
  n = 0;
  return {
    room: {
      id: 52,
      name: PAGES_ROOM,
      created_at: ago(60 * 24 * 3),
      is_public: true,
      is_persistent: true,
      owner: "operator",
    },
    memories: [BOARD],
    messages: [
      said("lead", `Morning. Where checkout stands going into release day:\n\n${STATUS}`, 95),
      said("builder", `The retries spiked Thursday, then settled:\n\n${CHART}`, 80),
      said("ops", `Open incidents, oldest last:\n\n${TABLE}`, 64),
      said("lead", `The release so far:\n\n${TIMELINE}`, 50),
      said("reviewer", `How a refund moves now, for the support team:\n\n${DIAGRAM}`, 36),
      said("lead", `Who holds what:\n\n![[views/release-board]]`, 22),
      said("builder", `${CHECKLIST}\n\nThe last two are mine. Both done by lunch.`, 8),
    ],
    episodes: [],
    episodeDetails: {},
    presence: [],
    floors: [],
    wire: [],
  };
}
