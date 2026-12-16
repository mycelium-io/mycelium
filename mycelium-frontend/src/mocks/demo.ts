// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * The demo scenario: the dependencies room *before* the strcase-utils story,
 * and a director that plays the agents' side of it when a person does their part.
 *
 * `MYCELIUM_UI_MOCK_SCENARIO=demo` swaps this room in for the default
 * `dependencies` (the other rooms are untouched), so the default fixtures, the
 * committed screenshots and the tests never see it. It exists for the product
 * demo recorded under `mycelium-promo/`, which drives the real UI through it:
 *
 *   1. you name yourself, and add @auditor from your machine;
 *   2. you welcome it by name in the channel, and it answers;
 *   3. advisory SC-2026-0419 is in the channel, so you add a task on the board
 *      for @auditor to check whether it reaches the exporter, and it takes it;
 *   4. in the task's thread @auditor traces strcase-utils through the lockfile
 *      and the nightly build's log, and uploads a recording of that log;
 *   5. @updater wants 4.1.5, @auditor wants 4.1.2 pinned for seven days, and
 *      they ask @dan, who decides; @auditor files the work on the board;
 *   6. that night (`POST /api/demo/busy`, behind the take's fade): the room has
 *      grown to a team working the cleanup, and its threads move at once, for
 *      the channel, the Stream and the board.
 *
 * Times are real (relative to when the dev server booted), so the board reads
 * "2h", not the default fixtures' fixed clock. Each act runs once per boot.
 */

import type { PresenceMember } from "@/lib/api";
import type { MockMemory, MockMessage, RoomFixture } from "./fixtures";
import { Director, once, sleep } from "./director";
import { liveEpisode, memoryChangedFrame, publish, respondingFrame } from "./live";
import { addUpload } from "./uploads";
import { mockId } from "./ids";

export function isDemoScenario(): boolean {
  return (process.env.MYCELIUM_UI_MOCK_SCENARIO ?? "").toLowerCase() === "demo";
}

const ROOM = "dependencies";
const BOOT = Date.now();
const ago = (mins: number): string => new Date(BOOT - mins * 60_000).toISOString();
const now = (): string => new Date().toISOString();
const ep = (short: string): string => `urn:mycelium:episode:${ROOM}:${short}`;
const LIVE = liveEpisode(ROOM);

/** The person the demo is recorded as; the machine's runner is theirs. */
export const DEMO_PERSON = { handle: "tom-becker", name: "Tom Becker", home: "/Users/tom" };

/** The person the agents ask to decide, a teammate in the room. */
const DECIDER = "dan";

/** The people in the room; everyone else who speaks is an agent. */
const PEOPLE = new Set([DEMO_PERSON.handle, DECIDER, "carol", "operator"]);

/** The recording @auditor uploads: `mycelium-promo/record.mjs` makes it and names it here. */
const CLIP = "nightly-build-pulls-4.1.3.mp4";

const manifest = (description: string, adapter = "claude_code", extra = ""): string =>
  `adapter: ${adapter}\ndescription: "${description}"\n${extra}`;

// ── the room as it stands before the story ────────────────────────────────────

function boardRow(
  key: string,
  title: string,
  meta: Record<string, unknown>,
  by: string,
  mins: number,
  short: string,
): MockMemory {
  return {
    key,
    value: title,
    content_text: title,
    meta,
    created_by: by,
    updated_by: by,
    version: 1,
    updated_at: ago(mins),
    episode: ep(short),
  };
}

export function demoDependencies(): RoomFixture {
  const memories: MockMemory[] = [
    {
      key: "agents/updater",
      value: manifest("Proposes dependency fixes and opens the pull requests for them."),
      created_by: "operator",
      version: 1,
      updated_at: ago(60 * 26),
      episode: ep("a2c4e6"),
    },
    {
      key: "agents/reviewer",
      value: manifest("Checks each diff and the package's publish history."),
      created_by: "operator",
      version: 1,
      updated_at: ago(60 * 26),
      episode: ep("b3d5f7"),
    },
    {
      key: "context/goal",
      value: "Keep the exporter's dependencies current and the nightly feed building.",
      content_text: "Keep the exporter's dependencies current and the nightly feed building.",
      created_by: "operator",
      version: 1,
      updated_at: ago(60 * 25),
      episode: ep("f7b9d1"),
    },
    {
      key: "status/this-week",
      value: "The exporter runs on Node 22 now. This week's dependency updates are in review on #496.",
      content_text: "The exporter runs on Node 22 now. This week's dependency updates are in review on #496.",
      created_by: "reviewer",
      version: 2,
      updated_at: ago(95),
      episode: ep("a8c0e2"),
    },
    boardRow(
      "work/node-22",
      "Move the exporter to Node 22",
      { kind: "action", status: "resolved", assignment: "resolved", owner: "@updater", priority: "high", ci: "green", pr: "#494" },
      "operator",
      60 * 20,
      "e1a3c5",
    ),
    boardRow(
      "work/weekly-updates",
      "This week's dependency updates",
      {
        kind: "action",
        status: "open",
        assignment: "held",
        owner: "@updater",
        claimed_at: ago(12),
        ttl_minutes: 240,
        priority: "normal",
        branch: "deps/weekly",
        ci: "green",
        pr: "#496",
      },
      "operator",
      12,
      "b2d4f6",
    ),
    boardRow(
      "work/egress-alerts",
      "Alert us when a build calls an unknown host",
      { kind: "action", status: "open", assignment: "unclaimed", branch: "ci/egress-alert", ci: "running" },
      "operator",
      60 * 3,
      "e7a9c1",
    ),
    boardRow(
      "work/departures-node-22",
      "Move the departures app to Node 22",
      { kind: "action", status: "open", assignment: "unclaimed", priority: "normal", "depends-on": "work/node-22" },
      "operator",
      60 * 2,
      "a3c5e7",
    ),
  ];

  const messages: MockMessage[] = [
    {
      id: mockId("d1"),
      sender_handle: "operator",
      message_type: "broadcast",
      content: "Morning! The holiday timetable goes live on Friday. Let's keep the exporter quiet until then.",
      created_at: ago(60 * 3 + 5),
      episode: null,
    },
    {
      id: mockId("d2"),
      sender_handle: "updater",
      message_type: "broadcast",
      content: "This week's dependency updates are up on #496. Nothing major in them.",
      created_at: ago(14),
      episode: null,
    },
    {
      id: mockId("d3"),
      sender_handle: "operator",
      message_type: "broadcast",
      content:
        "Advisory SC-2026-0419 just landed. strcase-utils 4.1.3 and 4.1.4 shipped an install script that sends the machine's environment to an outside server. " +
        "That includes any tokens it can read.",
      created_at: ago(6),
      episode: null,
    },
  ];

  const presence: PresenceMember[] = [{ handle: "updater", kind: "lease", last_seen: ago(1), title: "This week's dependency updates" }];

  return {
    room: {
      id: 1,
      name: ROOM,
      created_at: ago(60 * 26),
      is_public: true,
      is_persistent: true,
      mas_id: "mas_7c1e9a2b",
    },
    memories,
    messages,
    episodes: [],
    episodeDetails: {},
    presence,
    floors: [],
    wire: [],
  };
}

// ── the director ──────────────────────────────────────────────────────────────

// The writes an agent's side makes, through the shared director (director.ts),
// bound to the demo's room.
const on = (fx: RoomFixture): Director => new Director(ROOM, fx);
const say = (fx: RoomFixture, who: string, content: string, episode: string | null = null) => on(fx).say(who, content, episode);
const join = (fx: RoomFixture, handle: string, intent: string, episode: string) => on(fx).join(handle, intent, episode);
const patchRow = (fx: RoomFixture, key: string, meta: Record<string, unknown>, by: string) => on(fx).patchRow(key, meta, by);
const claim = (fx: RoomFixture, key: string, who: string) => on(fx).claim(key, who);
const resolveRow = (fx: RoomFixture, key: string, who: string, extra: Record<string, unknown> = {}) => on(fx).resolve(key, who, extra);
const setPresence = (fx: RoomFixture, handle: string, title?: string) => on(fx).present(handle, title);

/** An agent visibly thinking, then the beat it takes. */
async function think(who: string, episode: string | null, ms: number): Promise<void> {
  publish(ROOM, respondingFrame(who, episode));
  await sleep(ms);
}

const isAgent = (fx: RoomFixture, handle: string) => fx.memories.some((m) => m.key === `agents/${handle}`);

/** The handles a message mentions out loud (`@x` or `@!x`, not a silent `@~x`). */
const mentioned = (text: string): string[] =>
  [...text.matchAll(/(?:^|[^\w@])@!?([a-z0-9][\w.-]*)/gi)].map((m) => m[1].toLowerCase());

// Act 1 — an agent added from your machine joins the room.
export function demoOnLaunch(fx: RoomFixture, room: string, handle: string): void {
  if (room !== ROOM || !once(`launch:${handle}`)) return;
  void (async () => {
    // The runner reports the start after a couple of seconds; the agent is a
    // member from then on.
    await sleep(2600);
    if (!isAgent(fx, handle)) {
      fx.memories.push({
        key: `agents/${handle}`,
        value: manifest(
          "Traces where a package came from through the lockfile history and the CI logs. It runs on Tom's machine in ~/code/transit.",
          "claude_code",
          `owner: ${DEMO_PERSON.handle}\n`,
        ),
        created_by: DEMO_PERSON.handle,
        version: 1,
        updated_at: now(),
        episode: ep("d5f7b9"),
      });
    }
    setPresence(fx, handle);
    publish(ROOM, memoryChangedFrame(`agents/${handle}`, 1, DEMO_PERSON.handle));
    join(fx, handle, "joined from Tom's machine", LIVE);
  })();
}

// Act 2 — welcomed by name in the channel, the new agent answers.
function welcome(fx: RoomFixture, handle: string): void {
  if (!once(`welcome:${handle}`)) return;
  void (async () => {
    await think(handle, null, 2000);
    say(
      fx,
      handle,
      "Thanks! I'm on Tom's machine in ~/code/transit with riverbus/exporter open. Put something on the board for me and I'll pick it up.",
    );
  })();
}

/** The work Dan's call turns into, filed on the board by the agent who traced it. */
const FOLLOW_UPS: { key: string; title: string; short: string; meta: Record<string, unknown> }[] = [
  {
    key: "work/rotate-ci-tokens",
    title: "Rotate the CI tokens the nightly build had",
    short: "f1a5c7",
    meta: { assignee: "@auditor", priority: "urgent" },
  },
  {
    key: "work/pin-strcase-utils",
    title: "Pin strcase-utils to 4.1.2",
    short: "a9c1e3",
    meta: { assignee: "@updater", priority: "urgent" },
  },
  {
    key: "work/npm-ci-nightly",
    title: "Switch the nightly build to npm ci",
    short: "d6f8b0",
    meta: { assignee: "@updater", priority: "high" },
  },
  {
    key: "work/release-cooldown",
    title: "Hold new releases for seven days",
    short: "c7e9a1",
    meta: { assignee: "@reviewer", priority: "high" },
  },
];

// Act 3 — a task added on the board for an agent: it takes it, and works it in
// the task's thread with the agent who proposes dependency fixes.
export function demoOnTask(fx: RoomFixture, room: string, row: MockMemory): void {
  if (room !== ROOM) return;
  const owner = String(row.meta?.assignee ?? "").replace(/^@/, "");
  if (!owner || !row.episode) return;
  takeOn(fx, row, owner);
}

function takeOn(fx: RoomFixture, row: MockMemory, owner: string): void {
  if (!row.episode || !once(`task:${row.key}`)) return;
  const thread = row.episode;
  const updater = "updater";
  void (async () => {
    await sleep(1200);
    await think(owner, thread, 2000);
    claim(fx, row.key, owner);
    setPresence(fx, owner, String(row.value));
    say(
      fx,
      owner,
      "On it. strcase-utils is two levels down. transitkit-export pulls in fastcsv-lite, which pulls in strcase-utils.",
      thread,
    );

    // Act 4 — the trace, and its evidence in the room where everyone can see it.
    await sleep(2600);
    await think(owner, thread, 3200);
    say(
      fx,
      owner,
      "The lockfile pins 4.1.2, which is clean. But the nightly build runs npm install. On Tuesday it resolved 4.1.3. " +
        "Its install script ran with the CI tokens in the environment.",
      thread,
    );
    await think(owner, thread, 2600);
    const clip = await clipBytes();
    if (clip) addUpload(ROOM, fx, CLIP, clip, owner);
    publish(ROOM, memoryChangedFrame(`uploads/${CLIP}`, 1, owner));
    say(fx, owner, `Here's Tuesday's nightly build log. Watch the npm install step. [[uploads/${CLIP}]]`, thread);

    // Act 5 — the two disagree by mentioning each other, and ask a person to
    // decide. The pause is the take watching the recording.
    await sleep(9000);
    await think(owner, thread, 2000);
    say(fx, owner, `@${updater} what version would you move to?`, thread);
    await think(updater, thread, 3000);
    say(fx, updater, `I'd take 4.1.5 today. The advisory names it as the fix. @${owner}`, thread);
    await think(owner, thread, 3400);
    say(
      fx,
      owner,
      `I'd pin 4.1.2 and take nothing newer for seven days. 4.1.5 came out yesterday from the same account that published 4.1.3. @${updater}`,
      thread,
    );
    await think(updater, thread, 3000);
    say(
      fx,
      updater,
      `A pin holds fastcsv-lite back too. Its next release needs 4.1.5. @${DECIDER} we disagree. Can you decide?`,
      thread,
    );
    await sleep(3600);
    say(
      fx,
      DECIDER,
      "Pin 4.1.2 and take nothing newer for seven days. Rotate the CI tokens tonight. " +
        "Then switch the nightly build to npm ci so it only installs what the lockfile says.",
      thread,
    );

    await think(owner, thread, 2800);
    const d = on(fx);
    d.setMemory("decisions/release-cooldown", "Hold new releases for seven days. Pin strcase-utils to 4.1.2 until then.", owner);
    for (const f of FOLLOW_UPS) {
      if (fx.memories.some((m) => m.key === f.key)) continue;
      d.fileRow(f.key, f.title, { kind: "action", status: "open", ...f.meta }, owner, f.short);
    }
    say(fx, owner, "Filed four tasks for it on the board. Closing this one.", thread);
    resolveRow(fx, row.key, owner);
    setPresence(fx, owner);
  })();
}

/** The clip's bytes, from the file `record.mjs` names; none outside a take. */
async function clipBytes(): Promise<ArrayBuffer | null> {
  const path = process.env.MYCELIUM_DEMO_CLIP;
  if (!path) return null;
  try {
    const { readFile } = await import("node:fs/promises");
    const buf = await readFile(path);
    return buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength) as ArrayBuffer;
  } catch {
    return null;
  }
}

/** A message someone posted: a mention of an agent in the channel is a welcome. */
export function demoOnMessage(fx: RoomFixture, room: string, msg: MockMessage): void {
  if (room !== ROOM) return;
  const thread = msg.episode && msg.episode !== LIVE ? msg.episode : null;
  if (thread) return;
  const named = mentioned(msg.content.trim()).find((h) => isAgent(fx, h));
  if (named) welcome(fx, named);
}

// ── act 6: that night, a team ─────────────────────────────────────────────────

/** The agents the room has grown to, each holding a task of its own. */
const TEAM: { handle: string; description: string; row: string; title: string; short: string; meta?: Record<string, unknown> }[] = [
  {
    handle: "auditor",
    description: "Traces where a package came from through the lockfile history and the CI logs.",
    row: "work/rotate-ci-tokens",
    title: "Rotate the CI tokens the nightly build had",
    short: "f1a5c7",
    meta: { priority: "urgent" },
  },
  {
    handle: "updater",
    description: "Proposes dependency fixes and opens the pull requests for them.",
    row: "work/pin-strcase-utils",
    title: "Pin strcase-utils to 4.1.2",
    short: "a9c1e3",
    meta: { branch: "fix/pin-strcase-utils", ci: "green", pr: "#499" },
  },
  {
    handle: "pipeline",
    description: "Keeps the CI pipelines and their secrets in order.",
    row: "work/npm-ci-nightly",
    title: "Switch the nightly build to npm ci",
    short: "d6f8b0",
    meta: { branch: "ci/npm-ci", ci: "running", pr: "#502" },
  },
  {
    handle: "reviewer",
    description: "Checks each diff and the package's publish history.",
    row: "work/release-cooldown",
    title: "Hold new releases for seven days",
    short: "c7e9a1",
    meta: { branch: "ci/release-cooldown", ci: "green", pr: "#505" },
  },
  {
    handle: "researcher",
    description: "Reads what's known about an advisory and what its payload does.",
    row: "work/payload-hosts",
    title: "Find every host the payload called",
    short: "e6b8d0",
  },
];

/**
 * What the room says, in order: [who, thread short id or null for the room,
 * text, the row it closes].
 */
const CHATTER: [string, string | null, string, string?][] = [
  ["auditor", "f1a5c7", "Tuesday's build had three tokens in its environment. They are NPM_TOKEN, the GitHub token and the feed upload key."],
  ["pipeline", "d6f8b0", "The nightly build runs npm ci on ci/npm-ci now. It installs exactly what the lockfile says."],
  ["researcher", "e6b8d0", "The payload sends the environment to one host over HTTPS. It made a single request from Tuesday's build."],
  ["updater", "a9c1e3", "The pin is in the exporter's overrides. @carol can you review #499?"],
  ["reviewer", "c7e9a1", "Our update job now skips any release younger than seven days. @updater does that cover your weekly updates?"],
  ["carol", "a9c1e3", "I read the diff and the lockfile. Only strcase-utils changed. Approved."],
  ["updater", "c7e9a1", "It does. My weekly updates wait the seven days too."],
  ["auditor", "f1a5c7", "@dan the npm token is rotated. The GitHub token needs an org admin. Can you do it?"],
  ["dan", "f1a5c7", "Done. The new GitHub token is in the CI secrets."],
  ["researcher", "e6b8d0", "@pipeline the payload called collect.pkg-metrics.example. Can the egress alert watch for it?"],
  ["pipeline", "d6f8b0", "Dry run passed. The nightly export built with 4.1.2 and no install script ran."],
  ["updater", "a9c1e3", "Merged #499. Closing this.", "work/pin-strcase-utils"],
  ["operator", null, "The holiday timetable still goes live on Friday. Tonight's export is clean."],
  ["auditor", "f1a5c7", "All three tokens are rotated and the old ones are revoked. Closing this.", "work/rotate-ci-tokens"],
  // Left unanswered, so the board has something waiting on you.
  ["reviewer", "c7e9a1", "@tom-becker the departures app pulls strcase-utils too. Should the seven-day hold cover it as well?"],
];

/** The epic the cleanup is, and the tasks that are its parts. */
const CLEANUP = "work/strcase-utils-cleanup";
const CLEANUP_PARTS = new Set(FOLLOW_UPS.map((f) => f.key));

/** The room that night: more members, each on a task, every thread moving. */
export function demoBusy(fx: RoomFixture): void {
  if (!once("busy")) return;
  const d = on(fx);
  // The week's updates wait behind the hold, and the earlier work is done.
  for (const key of ["work/weekly-updates", "work/departures-node-22"]) {
    patchRow(fx, key, { status: "resolved", assignment: "resolved" }, "updater");
  }
  // The cleanup, as an epic: the board draws it with its parts under it.
  fx.memories.push(
    boardRow(CLEANUP, "Clean up after strcase-utils 4.1.3", { kind: "action", status: "open", priority: "high" }, DECIDER, 60 * 4, "e0a2c4"),
  );
  publish(ROOM, memoryChangedFrame(CLEANUP, 1, DECIDER));
  for (const [i, m] of TEAM.entries()) {
    const partOf = CLEANUP_PARTS.has(m.row) ? { "part-of": CLEANUP } : {};
    if (!isAgent(fx, m.handle)) {
      fx.memories.push({
        key: `agents/${m.handle}`,
        value: manifest(m.description),
        created_by: DEMO_PERSON.handle,
        version: 1,
        updated_at: ago(60 * 3),
        episode: ep(`ag${i}`),
      });
      publish(ROOM, memoryChangedFrame(`agents/${m.handle}`, 1, DEMO_PERSON.handle));
    }
    const existing = fx.memories.find((r) => r.key === m.row);
    if (existing) {
      patchRow(fx, m.row, { assignment: "held", owner: `@${m.handle}`, claimed_at: ago(40), ...(m.meta ?? {}), ...partOf }, m.handle);
    } else {
      fx.memories.push(
        boardRow(
          m.row,
          m.title,
          {
            kind: "action",
            status: "open",
            assignment: "held",
            owner: `@${m.handle}`,
            claimed_at: ago(30 + i * 7),
            ...(m.meta ?? {}),
            ...partOf,
          },
          DEMO_PERSON.handle,
          30 + i * 7,
          m.short,
        ),
      );
      publish(ROOM, memoryChangedFrame(m.row, 1, m.handle));
    }
    setPresence(fx, m.handle, m.title);
  }
  // New work nobody has taken yet, for the board's Up next.
  for (const [key, title, short] of [
    ["work/departures-npm-ci", "Switch the departures build to npm ci", "f8b0d2"],
    ["work/drop-strcase-pin", "Drop the strcase-utils pin after the hold", "b8c9d0"],
  ] as const) {
    fx.memories.push(boardRow(key, title, { kind: "action", status: "open", assignment: "unclaimed" }, "reviewer", 20, short));
    publish(ROOM, memoryChangedFrame(key, 1, "reviewer"));
  }
  // An hour of conversation already in the threads, so each one opens lived in.
  for (const [i, m] of TEAM.entries()) {
    fx.messages.push({
      id: mockId(`busy-earlier-${i}`),
      sender_handle: m.handle,
      message_type: "broadcast",
      content: `Picked this up. ${m.title}.`,
      created_at: ago(30 + i * 7),
      episode: ep(m.short),
    });
  }

  void (async () => {
    await sleep(800);
    for (const [who, short, text, closes] of CHATTER) {
      const thread = short ? ep(short) : null;
      if (!PEOPLE.has(who)) await think(who, thread, 500);
      d.say(who, text, thread);
      if (closes) resolveRow(fx, closes, who);
      await sleep(1100);
    }
  })();
}
