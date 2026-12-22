// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * The shot manifest: the contract between "what states the mock can render" and
 * "what images we publish". Each entry names a route in `pnpm dev:mock`, the
 * theme + viewport to capture it at, and a selector to wait on before the shot
 * (deterministic fixtures mean we gate on an element, never a timeout).
 *
 * Adding a shot is a manifest edit here plus, if the state doesn't exist yet, a
 * fixture in `src/mocks/fixtures.ts`. `targets.ts` decides where each shot lands.
 */

import { themeFiles, type ThemeFile } from "./themes.ts";

export type Theme = "dark" | "light";

export interface Viewport {
  width: number;
  height: number;
  /** Device scale factor. 2 gives retina-crisp PNGs for @2x assets. */
  scale: number;
}

export const VIEWPORTS: Record<string, Viewport> = {
  // The product shell is a full-screen app; the viewport is the frame.
  desktop: { width: 1440, height: 900, scale: 2 },
  wide: { width: 1920, height: 1080, scale: 2 },
};

export interface Shot {
  /** Stable id; also the base filename (`<id>.png`, `<id>@2x.png`). */
  id: string;
  /** Route under the mock server, e.g. `/room/dependencies`. */
  route: string;
  theme: Theme;
  viewport: keyof typeof VIEWPORTS;
  /**
   * CSS selector to await before capturing. Defaults to the app-shell ready
   * hook (`[data-app-shell="ready"]`). Override for states that need a specific
   * panel mounted (e.g. an open memory detail).
   */
  waitFor?: string;
  /**
   * Optional selector to clip the screenshot to. Omit to capture the full
   * viewport (the shell fills it).
   */
  clip?: string;
  /**
   * A region of the frame to keep, in CSS pixels, cut from the full-density
   * capture: for a page that shows one part of the app at a size it can be
   * read, where no single element holds that part.
   */
  crop?: { x: number; y: number; width: number; height: number };
  /**
   * Buttons to click (by accessible name) after the page settles and before the
   * shot — how we reach a view/rail that's behind a tab (Negotiate, Network) or
   * inspector rail (Memory) rather than a distinct route.
   */
  steps?: string[];
  /**
   * shotkit actions run after `steps`, verbatim (`click:<selector>`,
   * `typekeys:<text>`, ...), for a state a click by name can't reach: a
   * dialog filled in, a list opened.
   */
  actions?: string[];
  /**
   * A first visit: nobody has said who they are, so the app asks. Every other
   * shot is taken as Beth (@operator), the person in the mock rooms.
   */
  fresh?: boolean;
  /** Shown in this custom theme instead of `theme`, which is then its mode. */
  custom?: ThemeFile["theme"];
  /** One-line note on what this shot is meant to show. */
  caption: string;
}

const BASE: Shot[] = [
  {
    id: "home",
    route: "/",
    theme: "dark",
    viewport: "desktop",
    waitFor: "text=Recent",
    caption: "Home: where you start, and the rooms you were last in.",
  },
  {
    id: "room-channel",
    route: "/room/dependencies",
    theme: "dark",
    viewport: "desktop",
    caption: "The room channel: people and agents in one conversation, with the work narrated as it happens.",
  },
  {
    id: "room-board",
    route: "/room/dependencies",
    theme: "dark",
    viewport: "desktop",
    steps: ["Board"],
    // The board and what's waiting on you are two reads; shoot both answered.
    actions: ["wait-text:Waiting on you", "wait-text:1 of 5 done"],
    caption: "The board: what's waiting on you, each epic as a path of its parts, and what's up next.",
  },
  {
    id: "board-epic",
    route: "/room/dependencies",
    theme: "dark",
    viewport: "desktop",
    steps: ["Board"],
    actions: ["wait-text:1 of 5 done"],
    clip: 'css=section[aria-label="In this room"]',
    caption: "An epic on the board: its parts in order, numbered by step, with who has each and the last thing said in its thread.",
  },
  {
    id: "room-start",
    route: "/room/dependencies",
    theme: "dark",
    viewport: "desktop",
    actions: [
      // The composer's + opens a menu of what a room holds (#1044).
      'click:button[aria-label="Add to the room"]',
      'click:css=button:has-text("Task or flow…")',
      'click:css=:is(dialog[open], [role="dialog"]) button[aria-pressed]:has-text("Review")',
      'click:css=:is(dialog[open], [role="dialog"]) input',
      "typekeys:Switch the departures build to npm ci",
      'click:css=:is(dialog[open], [role="dialog"]) textarea',
      "typekeys:The same change as the exporter's nightly build. Install only what the lockfile names.",
      "click:text=Choose one agent",
      'click:css=:is(dialog[open], [role="dialog"]) li button:has-text("updater")',
      "click:text=Choose one agent",
      'click:css=:is(dialog[open], [role="dialog"]) li button:has-text("reviewer")',
      "sleep:400",
    ],
    caption: "Starting work from the room: a task, and the flow to run on it, picked by what you want.",
  },
  {
    id: "room-empty",
    route: "/room/scratch",
    theme: "dark",
    viewport: "desktop",
    caption: "A fresh, empty room — the starting state.",
  },
  {
    id: "room-memory",
    route: "/room/dependencies",
    theme: "dark",
    viewport: "desktop",
    // Memory sits under Members in the rail; folding Members gives it the rail.
    actions: ['click:role=button[name="Collapse Members"]', "sleep:600"],
    caption: "The memory rail: namespaced markdown files with versions and contributors.",
  },
  {
    id: "room-pages",
    route: "/room/release-week",
    theme: "dark",
    viewport: "desktop",
    // The pages' own words are inside their frames, out of wait-text's reach:
    // wait for the frames, then for what they draw.
    // The pointer leaves the last message so its hover bar isn't in the shot.
    actions: [
      "wait:[data-page-frame] iframe",
      "sleep:2500",
      'hover:role=button[name="Collapse Members"]',
      "sleep:400",
    ],
    caption: "Pages in messages: a status grid, a chart, a table, a timeline, a diagram, an embedded page memory and a checklist, each in its card on the chat's own type.",
  },
  {
    id: "room-zen",
    route: "/room/dependencies/zen",
    theme: "dark",
    viewport: "desktop",
    // Zen has no app shell, so it waits for its composer, then for the chat's
    // way in to settle. The pointer rests on the composer, so no message's bar is up.
    waitFor: "textarea[placeholder^='Message']",
    actions: ["sleep:1500", "hover:textarea[placeholder^='Message']", "sleep:300"],
    caption: "Zen mode: the room as just its chat and composer, full screen.",
  },
  {
    id: "room-stream",
    route: "/room/dependencies",
    theme: "dark",
    viewport: "desktop",
    steps: ["Stream"],
    caption: "The stream: everything happening in the room, line by line, one lane per thread.",
  },

  // ── The docs' concept and guide pages ────────────────────────────────────
  {
    id: "thread-flow",
    route: "/room/dependencies",
    theme: "dark",
    viewport: "desktop",
    steps: ["Board"],
    actions: [
      'click:[data-board-row="work/rotate-ci-tokens"]',
      "sleep:1200",
      'click:css=button[aria-expanded]:has-text("Flow")',
      "sleep:800",
    ],
    caption: "A flow at the top of a task's thread: the steps, the one it's on, and who has the floor.",
  },
  {
    id: "machines",
    route: "/machines",
    theme: "dark",
    viewport: "desktop",
    waitFor: "text=Agents on this machine",
    caption: "The Machines page: each of your machines, its agent CLIs, its agents, and what to fix.",
  },
  {
    id: "metrics-usage",
    route: "/metrics",
    theme: "dark",
    viewport: "desktop",
    waitFor: "text=Is the board keeping up?",
    caption: "The Metrics page's Usage tab: what gets filed, what gets done, and how work is started.",
  },

  // ── The docs walkthrough ("Your first room"), one shot per step ──────────
  {
    id: "walk-name",
    route: "/",
    theme: "dark",
    viewport: "desktop",
    fresh: true,
    waitFor: "text=What should we call you?",
    actions: ['click:css=:is(dialog[open], [role="dialog"]) input', "typekeys:Beth Mercer", "sleep:300"],
    caption: "The first thing the app asks: your name.",
  },
  {
    id: "walk-add-agent",
    route: "/room/scratch",
    theme: "dark",
    viewport: "desktop",
    actions: [
      // The rail stacks Members over Memory, each with an Add; Members' is first.
      'click:role=button[name="Add"] >> nth=0',
      'click:css=:is(dialog[open], [role="dialog"]) button:has-text("implementer")',
      "fill:#member-handle=builder",
      "sleep:400",
    ],
    caption: "Adding an agent: a coding agent on your machine, started from a role.",
  },
  {
    id: "walk-task",
    route: "/room/dependencies",
    theme: "dark",
    viewport: "desktop",
    actions: [
      'click:role=textbox[name=/Message/]',
      "typekeys:/task Switch the departures build to npm ci @updater ",
      "sleep:400",
    ],
    caption: "Handing an agent a task from the message box.",
  },
  {
    id: "walk-thread",
    route: "/room/dependencies",
    theme: "dark",
    viewport: "desktop",
    steps: ["Board"],
    // By the row's key: its title also appears in what another part waits on.
    actions: [
      'click:[data-board-row="work/rotate-ci-tokens"]',
      "sleep:1200",
    ],
    caption: "A task's own thread: the agents talk it through here, not in the room.",
  },
  {
    id: "mention",
    route: "/room/dependencies",
    theme: "dark",
    viewport: "desktop",
    actions: [
      'click:role=textbox[name=/Message/]',
      "typekeys:Can you take the token rotation? @",
      "sleep:600",
    ],
    caption: "Asking an agent: @ lists the room's members, and the hints name @~ and @!.",
  },

  // ── The verifier (docs/verifier.html and its engine page), in both themes ──
  // Scrolled to rather than opened with ?focus=, which selects the message and
  // tints it. "It's fine" changes the mock's state, so each theme's run of these
  // needs a fresh mock server: `pnpm screenshots verifier-…` (dark), then again
  // for the `-light` ids.
  ...(["dark", "light"] as const).flatMap((theme): Shot[] => {
    const at = (id: string) => `css=[data-event-id]:has([data-verifier-flag="${id}"])`;
    const t = theme === "dark" ? "" : "-light";
    // Bring the flagged message into view, then move the pointer off it so its
    // hover toolbar isn't in the shot.
    const show = (id: string) => [`scroll:css=[data-verifier-flag="${id}"]`, "hover:text=Recently updated", "sleep:300"];
    return [
      {
        id: `verifier-line${t}`,
        route: "/room/dependencies",
        theme,
        viewport: "desktop",
        waitFor: '[data-verifier-flag="vf1"]',
        actions: show("vf1"),
        clip: at("vf1"),
        caption: "A claim the records can't back: the line under the message, its words underlined.",
      },
      {
        id: `verifier-line-sure${t}`,
        route: "/room/dependencies",
        theme,
        viewport: "desktop",
        waitFor: '[data-verifier-flag="vf3"]',
        actions: show("vf3"),
        clip: at("vf3"),
        caption: "A claim the records contradict: the darker line, which says when.",
      },
      {
        id: `verifier-show-why${t}`,
        route: "/room/dependencies",
        theme,
        viewport: "desktop",
        waitFor: '[data-verifier-flag="vf3"]',
        actions: [...show("vf3"), 'click:[data-verifier-flag="vf3"] >> text=Show why', "sleep:400"],
        clip: 'css=[data-slot="popover-content"]',
        caption: "Show why: the failure, what the agent said, and what the verifier looked at.",
      },
      {
        id: `verifier-fine${t}`,
        route: "/room/dependencies",
        theme,
        viewport: "desktop",
        waitFor: '[data-verifier-flag="vf1"]',
        actions: [
          ...show("vf1"),
          'click:[data-verifier-flag="vf1"] >> text=It\'s fine',
          'wait-hidden:[data-verifier-flag="vf1"]',
          // The click leaves the row's hover state on, so its toolbar stays up
          // after the pointer leaves; it isn't what this shot is about.
          "hover:text=Recently updated",
          `eval:document.querySelectorAll('[aria-label="Message actions"]').forEach((e) => e.remove())`,
          "sleep:300",
        ],
        clip: 'css=[data-event-id]:has-text("#502 is approved and green")',
        caption: "After It's fine: the line and the underline are gone, for everyone in the room.",
      },
      {
        id: `verifier-settings${t}`,
        route: "/settings/hub",
        theme,
        viewport: "desktop",
        waitFor: "text=Learn from your team",
        actions: ['scroll:css=section:has-text("Checks what agents say")', "sleep:300"],
        clip: 'css=section:has-text("Checks what agents say")',
        caption: "The Verifier section in Hub settings: on or off, the rooms it checks, and Learn.",
      },
      {
        id: `verifier-channel${t}`,
        route: "/room/dependencies",
        theme,
        viewport: "desktop",
        waitFor: '[data-verifier-flag="vf3"]',
        actions: show("vf3"),
        caption: "The verifier's lines in the room's chat, among everything else.",
      },
    ];
  }),
];

export const SHOTS: Shot[] = [
  ...BASE,
  // ── The home page's steps, mycelium-io.github.io ─────────────────────────
  // Each shows the part of the app its step is about, cropped so it reads at
  // the size the page shows it. Four are crops of shots above.
  ...(
    [
      // From the role picker down: the role, the handle, its notes, and the
      // machine, agent CLI and folder it starts with.
      ["home-add-agent", "walk-add-agent", { x: 384, y: 205, width: 672, height: 570 }],
      ["home-room", "room-channel", { x: 257, y: 292, width: 843, height: 420 }],
      // Ends before the thread's last message, which carries a verifier line.
      // Starts just inside the pane, past its accent edge and the tab's underline.
      ["home-thread", "walk-thread", { x: 712, y: 101, width: 388, height: 499 }],
      // The @ list and the message under it, short of the channel behind.
      ["home-mention", "mention", { x: 257, y: 466, width: 450, height: 362 }],
    ] as const
  ).map(([id, from, crop]) => {
    const base = BASE.find((s) => s.id === from);
    if (!base) throw new Error(`home shot ${id} crops ${from}, which isn't a shot`);
    return { ...base, id, crop };
  }),
  {
    id: "home-memory",
    route: "/room/dependencies",
    theme: "dark",
    viewport: "desktop",
    actions: ["click:text=context >> nth=0", "sleep:500", "click:text=Where dependencies stands", "sleep:1200"],
    // The memory as it reads in its pane, with what it links to: its key, its
    // text and its links.
    crop: { x: 712, y: 68, width: 388, height: 380 },
    caption: "One of the room's memories, rendered, with the memories it links to.",
  },
  // ── The README's feature table ───────────────────────────────────────────
  // Each sits in half the page's width, so it's cropped to the one part its
  // row is about.
  {
    id: "readme-memory",
    route: "/room/dependencies",
    theme: "dark",
    viewport: "desktop",
    actions: ["click:text=context >> nth=0", "sleep:500", "click:text=Where dependencies stands", "sleep:1200"],
    // The memory's pane: its key, its text and what it links to.
    crop: { x: 711, y: 36, width: 389, height: 412 },
    caption: "One of the room's memories, rendered, with the memories it links to.",
  },
  ...(
    [
      // The @ list over a message to the room, down to the composer's hints.
      ["readme-mention", "mention", { x: 257, y: 528, width: 822, height: 343 }],
      // Waiting on you, then a task split into steps.
      ["readme-board", "room-board", { x: 237, y: 36, width: 863, height: 494 }],
      // A task's thread with its flow on top: the steps, the turns and the floor.
      ["readme-flow", "thread-flow", { x: 711, y: 36, width: 389, height: 600 }],
      // The agents on one computer, below the list of what to fix.
      ["readme-machines", "machines", { x: 405, y: 515, width: 866, height: 300 }],
    ] as const
  ).map(([id, from, crop]) => {
    const base = BASE.find((s) => s.id === from);
    if (!base) throw new Error(`README shot ${id} crops ${from}, which isn't a shot`);
    return { ...base, id, crop };
  }),
  // ── The themes repo: the room's channel in each of its themes ────────────
  ...themeFiles().map(
    ({ file, theme }): Shot => ({
      id: `theme-${file}`,
      route: "/room/dependencies",
      theme: theme.mode,
      viewport: "desktop",
      custom: theme,
      caption: `The room's channel in ${theme.name}.`,
    }),
  ),
];
