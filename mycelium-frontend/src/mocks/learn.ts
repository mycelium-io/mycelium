// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * The Learn scenario: the room each Learn course's videos are filmed in, and a
 * director that plays the agents' side of every take.
 *
 * `MYCELIUM_UI_MOCK_SCENARIO=learn:<take>` adds the `rider-app` room in the
 * state that take starts from, and Tom's machine with it. A take is one section
 * of a course (`docs/learn/<course>/course.json` names it as the section's
 * `video`), recorded by `mycelium-promo/learn/record.mjs` from the take file of
 * the same name. The other rooms are untouched, so the default fixtures, the
 * committed screenshots and the tests never see any of it.
 *
 * The room is Riverbus's rider-app team, working in `riverbus/departures`:
 * service alerts on stops, a flaky timetable export test, saved trips that
 * follow a rider between devices, and departures boards that show stop times
 * in UTC. Every act plays once per server, and `record.mjs` boots one server
 * per take.
 */

import type { UpstreamRef } from "@/lib/board/upstream";
import type { UPSTREAM_CHANGES } from "@/lib/threads";
import { Director, once, sleep, titleOf } from "./director";
import type { MockMemory, MockMessage, RoomFixture } from "./fixtures";
import { mockId } from "./ids";

export const LEARN_TAKES = [
  "pair-idea",
  "pair-setup",
  "pair-checkin",
  "side-quest",
  "pairing-work",
  "github",
] as const;

export type LearnTake = (typeof LEARN_TAKES)[number];

/** The take this server plays, when the scenario is Learn's. */
export function learnTake(): LearnTake | null {
  const m = /^learn:([\w-]+)$/.exec((process.env.MYCELIUM_UI_MOCK_SCENARIO ?? "").toLowerCase());
  return m && (LEARN_TAKES as readonly string[]).includes(m[1]) ? (m[1] as LearnTake) : null;
}

export const isLearnScenario = (): boolean => learnTake() !== null;

export const LEARN_ROOM = "rider-app";

/** The person every take is recorded as, and their teammate in the pairing course. */
export const LEARN_PERSON = { handle: "tom-becker", name: "Tom Becker", home: "/Users/tom" };
export const LEARN_TEAMMATE = { handle: "carol-dunn", name: "Carol Dunn" };

/** Folders Tom's runner lets agents start in: the checkout, and a worktree for a side quest. */
export const LEARN_ROOTS = [`${LEARN_PERSON.home}/code/transit`, `${LEARN_PERSON.home}/code/transit-flaky-test`];

const TOM = LEARN_PERSON.handle;
const CAROL = LEARN_TEAMMATE.handle;
const REPO = "riverbus/departures";
const BOOT = Date.now();
const ago = (mins: number): string => new Date(BOOT - mins * 60_000).toISOString();
const ep = (short: string): string => `urn:mycelium:episode:${LEARN_ROOM}:${short}`;

// ── the room's people, agents and threads ─────────────────────────────────────

const manifest = (description: string, extra = "", adapter = "claude_code"): string =>
  `adapter: ${adapter}\ndescription: "${description}"\n${extra}`;

function agent(handle: string, description: string, extra = "", adapter = "claude_code", mins = 60 * 24): MockMemory {
  return {
    key: `agents/${handle}`,
    value: manifest(description, extra, adapter),
    created_by: TOM,
    version: 1,
    updated_at: ago(mins),
  };
}

const PM = agent("pm", "Holds a task to a list of checks and reviews every piece. Doesn't write code.", `owner: ${TOM}\n`);
const CODER = agent("coder", "Writes the rider app's code, in ~/code/transit on Tom's machine.", `owner: ${TOM}\n`);

function row(
  key: string,
  title: string,
  meta: Record<string, unknown>,
  by: string,
  mins: number,
  short: string,
  body?: string,
): MockMemory {
  return {
    key,
    value: body ?? title,
    content_text: body ?? title,
    meta,
    created_by: by,
    updated_by: by,
    version: 1,
    updated_at: ago(mins),
    episode: ep(short),
  };
}

const msg = (id: string, who: string, content: string, mins: number, episode: string | null = null): MockMessage => ({
  id: mockId(id),
  sender_handle: who,
  message_type: "broadcast",
  content,
  created_at: ago(mins),
  episode,
});

/** Work the team finished before any take starts, so the board has a history. */
function history(): MockMemory[] {
  return [
    row(
      "work/favorite-stops",
      "Let riders save their favorite stops",
      { kind: "action", status: "resolved", assignment: "resolved", owner: "@coder", pr: "#607", ci: "green" },
      TOM,
      60 * 30,
      "a1b2c3",
    ),
    row(
      "work/live-arrivals",
      "Show live arrival times on the stop page",
      { kind: "action", status: "resolved", assignment: "resolved", owner: "@coder", pr: "#609", ci: "green" },
      TOM,
      60 * 22,
      "b2c3d4",
    ),
  ];
}

function baseRoom(): RoomFixture {
  return {
    room: {
      id: 41,
      name: LEARN_ROOM,
      created_at: ago(60 * 24 * 9),
      is_public: true,
      is_persistent: true,
      owner: TOM,
      mas_id: "mas_5d2c8e1f",
    },
    memories: [
      {
        key: "context/goal",
        value: "Tell riders about service changes before they reach the stop.",
        content_text: "Tell riders about service changes before they reach the stop.",
        created_by: TOM,
        version: 1,
        updated_at: ago(60 * 24 * 9),
      },
      ...history(),
    ],
    messages: [
      msg("o1", TOM, "Morning. The winter timetable goes live in three weeks. Service alerts come first.", 60 * 3),
    ],
    episodes: [],
    episodeDetails: {},
    presence: [],
    floors: [],
    wire: [],
  };
}

// ── the pair (course 1) ───────────────────────────────────────────────────────

const ALERT = "work/stop-alert";
const ALERT_TITLE = "Add a service alert to stops";
const ALERT_THREAD = ep("9f3a1c");

const KICKOFF = "@pm this is yours. Write the checks first, then hand it to @coder.";
const CHECKS =
  "What done means for this task:\n\n" +
  "1. The stop editor takes a service alert, up to 200 characters.\n" +
  "2. It's saved on the stop, and shows on the stop page and on the departures board.\n" +
  "3. Stops without one look exactly as they do today.\n" +
  "4. Tests cover 1 to 3, and CI is green.";
const HANDOFF =
  "@coder, start with 1 and 2. When you say a check passes, show me how you know: a test run, a screenshot, the output.";
const CODER_ON_IT = "On it. Starting with the stop editor.";

const PIECE_ONE =
  "1 and 2 are up on `feat/stop-alert`. The stop editor has a Service alert field (200 characters, counted as you " +
  "type), it's saved on the stop, and the departures board shows it. `npm test stops`: 41 passed.";
const PM_SEND_BACK =
  "Check 1 passes: I ran the form test and tried 201 characters, which it refuses.\n\n" +
  "Check 2 doesn't pass yet. The departures board shows the alert, but the stop page doesn't: `GET /stops/:id` " +
  "doesn't return it. Send me that response with the alert in it.";
const PIECE_ONE_FIXED =
  "Fixed: the stops API returns `service_alert`, and the stop page shows it above the departures. " +
  "Added a test for the API response; here it is with an alert in it. CI is green.";
const PM_PASSES = "Checks 1 and 2 pass. I ran the new test and opened a stop page with an alert on it.\n\n@coder, on to 3 and 4.";

function pairRoom(opts: { withPair: boolean; thread: MockMessage[]; held: boolean; meta?: Record<string, unknown> }): RoomFixture {
  const fx = baseRoom();
  if (opts.withPair) {
    fx.memories.push(PM, CODER);
    fx.presence = [
      { handle: "pm", kind: "lease", last_seen: ago(1), title: ALERT_TITLE },
      { handle: "coder", kind: "lease", last_seen: ago(1), title: ALERT_TITLE },
    ];
  }
  if (opts.held) {
    fx.memories.push(
      row(
        ALERT,
        ALERT_TITLE,
        {
          kind: "action",
          status: "open",
          assignment: "held",
          assignee: "coder",
          owner: "@coder",
          claimed_at: ago(70),
          ttl_minutes: 240,
          priority: "high",
          branch: "feat/stop-alert",
          ...(opts.meta ?? {}),
        },
        TOM,
        75,
        "9f3a1c",
      ),
    );
  }
  fx.messages.push(...opts.thread);
  return fx;
}

/** The thread as it stands once the PM has handed out the first piece. */
const threadStart = (mins: number): MockMessage[] => [
  msg("g1", TOM, KICKOFF, mins, ALERT_THREAD),
  msg("g2", "pm", CHECKS, mins - 1, ALERT_THREAD),
  msg("g2b", "pm", HANDOFF, mins - 1, ALERT_THREAD),
  msg("g3", "coder", CODER_ON_IT, mins - 2, ALERT_THREAD),
];

/** An hour and a quarter in, with a question for Tom at the end. */
const threadCheckin = (): MockMessage[] => [
  ...threadStart(76),
  msg("g4", "coder", PIECE_ONE, 58, ALERT_THREAD),
  msg("g5", "pm", PM_SEND_BACK, 56, ALERT_THREAD),
  msg("g6", "coder", PIECE_ONE_FIXED, 47, ALERT_THREAD),
  msg("g7", "pm", PM_PASSES, 45, ALERT_THREAD),
  msg(
    "g8",
    "coder",
    "3 and 4 are done. A stop without an alert renders the same as before (snapshot test of the stop page and " +
      `the departures board, both unchanged). Opened ${REPO}#612; CI is green.`,
    24,
    ALERT_THREAD,
  ),
  msg(
    "g9",
    "pm",
    "Checks 3 and 4 pass: I compared the snapshots and CI on #612 is green.\n\n" +
      `One thing I can't decide from the code or the task. @${TOM}, should the alert also show in the rider ` +
      "app's trip results? Riders who plan a trip never open the stop page.",
    21,
    ALERT_THREAD,
  ),
];

/** The pair at work on the first piece: send back, fix, pass. */
async function pairLoop(d: Director): Promise<void> {
  await sleep(1800);
  await d.think("coder", ALERT_THREAD, 3200);
  d.say("coder", PIECE_ONE, ALERT_THREAD);
  await d.think("pm", ALERT_THREAD, 3400);
  d.say("pm", PM_SEND_BACK, ALERT_THREAD);
  await d.think("coder", ALERT_THREAD, 3600);
  d.say("coder", PIECE_ONE_FIXED, ALERT_THREAD);
  d.patchRow(ALERT, { ci: "green" }, "coder");
  await d.think("pm", ALERT_THREAD, 3000);
  d.say("pm", PM_PASSES, ALERT_THREAD);
  await d.think("coder", ALERT_THREAD, 1600);
  d.say("coder", "Starting on 3.", ALERT_THREAD);
}

/** Tom answers the PM's question; the pair finishes and the PM resolves. */
async function pairFinish(d: Director): Promise<void> {
  await d.think("pm", ALERT_THREAD, 2600);
  d.say(
    "pm",
    "Adding check 5: trip results show the alert for every stop on the trip, and a result without one looks as it " +
      "does today. @coder, over to you.",
    ALERT_THREAD,
  );
  d.patchRow(ALERT, { ci: "running" }, "coder");
  await d.think("coder", ALERT_THREAD, 3600);
  d.say(
    "coder",
    "Done: trip results show the alert under the stop's name. A test renders a result with an alert and one " +
      "without; both match the design. Pushed to #612, CI is green.",
    ALERT_THREAD,
  );
  d.patchRow(ALERT, { ci: "green" }, "coder");
  await d.think("pm", ALERT_THREAD, 3200);
  d.say(
    "pm",
    "Check 5 passes: I rendered both results from the test. **Every check passes.**",
    ALERT_THREAD,
  );
  await d.think("pm", ALERT_THREAD, 1600);
  d.say(
    "pm",
    "Summary: staff can add a service alert to a stop (up to 200 characters). Riders see it on the stop page, on " +
      "the departures board and in trip results. Stops without one are unchanged. " +
      `${REPO}#612 is ready for your review. Resolving the task.`,
    ALERT_THREAD,
  );
  await sleep(700);
  d.resolve(ALERT, "pm");
  d.present("pm");
  d.present("coder");
}

// ── side quests (course 2) ────────────────────────────────────────────────────

const FLAKY_TITLE = "Fix the flaky timetable export test";

async function sideQuest(d: Director, row: MockMemory, owner: string): Promise<void> {
  const thread = row.episode;
  if (!thread) return;
  await sleep(1200);
  await d.think(owner, thread, 2200);
  d.claim(row.key, owner);
  d.present(owner, FLAKY_TITLE);
  d.say(
    owner,
    "Taking it. The timetable export test fails about one run in ten. It waits a fixed 500ms for the feed mock, " +
      "and on a busy CI runner the mock takes longer.",
    thread,
  );
  // The pair keeps working in its own thread meanwhile.
  await d.think("coder", ALERT_THREAD, 1500);
  d.say("coder", "3 is done: a stop without an alert renders exactly as before. Snapshot tests attached.", ALERT_THREAD);
  await d.think(owner, thread, 3600);
  d.patchRow(row.key, { branch: "fix/flaky-test", pr: "#615", ci: "green" }, owner);
  d.say(
    owner,
    "Fixed: the test waits for the feed mock to answer instead of sleeping. Ran it 50 times in a row, 50 passes. " +
      `${REPO}#615 changes only the test file. Resolving.`,
    thread,
  );
  await sleep(600);
  d.resolve(row.key, owner);
  d.present(owner);
  await d.think("pm", ALERT_THREAD, 1400);
  d.say("pm", "Check 3 passes: I compared the snapshots.", ALERT_THREAD);
}

// ── pairing across teams (course 3) ───────────────────────────────────────────

const TRIPS = "work/saved-trips-across-devices";
const TRIPS_TITLE = "Keep a rider's saved trips when they switch devices";
const TRIPS_THREAD = ep("4c8d2e");

const tripsOpening = (): MockMessage[] => [
  msg(
    "c1",
    CAROL,
    "Riders lose their saved trips when they move from their phone to their laptop. @web owns the trip screens and " +
      "@api owns the server, so Tom and I are pairing on this one.",
    30,
    TRIPS_THREAD,
  ),
];

function tripsRoom(): RoomFixture {
  const fx = baseRoom();
  fx.memories.push(
    agent("web", "Builds the rider app's screens. Tom's, in ~/code/transit.", `owner: ${TOM}\nteam: web\n`),
    agent("api", "Owns the rider app's server and its database. Carol's, in ~/code/transit-api.", `owner: ${CAROL}\nteam: api\n`),
    row(
      TRIPS,
      TRIPS_TITLE,
      { kind: "action", status: "open", assignment: "unclaimed", priority: "high" },
      CAROL,
      31,
      "4c8d2e",
    ),
  );
  fx.presence = [
    { handle: "web", kind: "lease", last_seen: ago(1) },
    { handle: "api", kind: "lease", last_seen: ago(1) },
    { handle: CAROL, kind: "lease", last_seen: ago(1) },
  ];
  fx.messages.push(msg("c0", CAROL, "Joined. Pairing with Tom on saved trips today.", 32), ...tripsOpening());
  return fx;
}

async function pairingTalk(d: Director): Promise<void> {
  await d.think("api", TRIPS_THREAD, 2600);
  d.say(
    "api",
    "Nowhere. Saved trips are only in the browser's local storage. A rider's account lives in Postgres, keyed by their login.",
    TRIPS_THREAD,
  );
  await d.think("web", TRIPS_THREAD, 2600);
  d.say(
    "web",
    "Then the screen can send the saved trips up whenever they change and load them on sign-in. @api, can you give me `PUT /saved-trips` and `GET /saved-trips`?",
    TRIPS_THREAD,
  );
  await sleep(1600);
  d.say(CAROL, "Let's do that. Keep saved trips for a year.", TRIPS_THREAD);
  await d.think("api", TRIPS_THREAD, 2400);
  d.say(
    "api",
    "On it. Here's the shape before I build it:\n\n" +
      "- `PUT /saved-trips` takes the whole list and returns it with a `version`.\n" +
      "- `GET /saved-trips` returns the signed-in rider's trips, or an empty list.\n\n" +
      "@web, does that work for the screen?",
    TRIPS_THREAD,
  );
  await d.think("web", TRIPS_THREAD, 2000);
  d.say("web", "Yes. I'll send the `version` back so two devices can't overwrite each other.", TRIPS_THREAD);
}

// ── GitHub (course 4) ─────────────────────────────────────────────────────────

const BOARD_PR = `${REPO}#616`;

const pr = (id: string, state: UpstreamRef["state"], label: string, origin: string, age = 60): UpstreamRef => ({
  ref: `github:pull_request:${id}`,
  provider: "github",
  kind: "pull_request",
  id,
  url: `https://github.com/${id.replace("#", "/pull/")}`,
  freshness: "fresh",
  state,
  label,
  age_seconds: age,
  error: null,
  origins: [`memory:${origin}`],
});

function githubRoom(): RoomFixture {
  const fx = pairRoom({
    withPair: true,
    thread: threadCheckin(),
    held: true,
    meta: { pr: "#612", ci: "green" },
  });
  const alert = fx.memories.find((m) => m.key === ALERT);
  if (alert) Object.assign(alert, { value: `${ALERT_TITLE}\n\nPR: ${REPO}#612`, content_text: `${ALERT_TITLE}\n\nPR: ${REPO}#612` });
  fx.memories.push(
    row(
      "work/holiday-timetable-pdf",
      "Holiday timetable PDF is out of date",
      { kind: "action", status: "open", assignment: "held", owner: "@coder", claimed_at: ago(40), ttl_minutes: 240, ci: "red" },
      TOM,
      50,
      "c3d4e5",
      `Holiday timetable PDF is out of date\n\nPR: ${REPO}#613`,
    ),
    row(
      "work/outlook-spam",
      "Service-change emails land in spam for some Outlook riders",
      { kind: "action", status: "open", assignment: "unclaimed", priority: "high" },
      "pm",
      35,
      "d4e5f6",
      "Service-change emails land in spam for some Outlook riders\n\nOur sending domain has no DMARC record. Fixing " +
        "it needs someone with access to DNS, which nobody in this room has.",
    ),
  );
  fx.status = {
    room: LEARN_ROOM,
    field: "upstream",
    providers: ["github"],
    refs: [
      pr(`${REPO}#612`, "pending", "awaiting review", ALERT),
      pr(`${REPO}#613`, "failed", "CI failing", "work/holiday-timetable-pdf"),
    ],
    rows: {
      [`memory:${ALERT}`]: [`github:pull_request:${REPO}#612`],
      "memory:work/holiday-timetable-pdf": [`github:pull_request:${REPO}#613`],
    },
    refreshing: false,
  };
  return fx;
}

/** Point a row at a pull request in a given state, the way the hub's cache would
 *  answer, and say what changed with the hub's `upstream` notice: the chat
 *  shows it opening, merging or going red, and the rail all of it. */
function setPr(
  d: Director,
  key: string,
  id: string,
  state: UpstreamRef["state"],
  label: string,
  change: (typeof UPSTREAM_CHANGES)[number],
): void {
  const status = d.fx.status;
  if (!status) return;
  const ref = pr(id, state, label, key, 5);
  status.refs = [...status.refs.filter((r) => r.id !== id), ref];
  status.rows[`memory:${key}`] = [ref.ref];
  const r = d.fx.memories.find((m) => m.key === key);
  if (!r) return;
  d.patchRow(key, {}, String(r.updated_by ?? "coder"));
  d.notice({ subkind: "upstream", key, title: titleOf(r), episode: r.episode, change, ref: `#${id.split("#")[1]}`, url: ref.url });
}

async function githubIssue(d: Director, row: MockMemory, owner: string): Promise<void> {
  const thread = row.episode;
  if (!thread) return;
  await sleep(1200);
  await d.think(owner, thread, 2000);
  d.claim(row.key, owner);
  d.say(
    owner,
    "Taking it. I read issue #118. The board formats each stop time in the server's time zone, which is UTC. " +
      "A 7:10 departure shows as 13:10. We should format in the agency's own time zone.",
    thread,
  );
  await d.think(owner, thread, 3200);
  const title = String(row.value).split("\n")[0];
  d.setMemory(row.key, `${title}\n\nPR: ${BOARD_PR}`, owner);
  d.patchRow(row.key, { branch: "fix/board-time-zone", pr: "#616", ci: "running" }, owner);
  setPr(d, row.key, BOARD_PR, "pending", "CI running", "opened");
  d.say(owner, `Opened ${BOARD_PR} ("Fixes #118"), and put it on this task so the room follows it.`, thread);
  await sleep(4200);
  d.patchRow(row.key, { ci: "green" }, owner);
  setPr(d, row.key, BOARD_PR, "pending", "CI green", "ci_passed");
  await sleep(2000);
  setPr(d, row.key, BOARD_PR, "pending", "awaiting review", "review_requested");
  await sleep(3800);
  setPr(d, row.key, BOARD_PR, "ok", "approved", "approved");
  await sleep(3200);
  setPr(d, row.key, BOARD_PR, "done", "merged", "merged");
  await d.think(owner, thread, 1400);
  d.say(owner, "#616 is merged, and GitHub closed #118 from it. Resolving.", thread);
  d.resolve(row.key, owner);
}

// ── the scenario ──────────────────────────────────────────────────────────────

/** The `rider-app` room as the current take starts it, or null outside Learn. */
export function learnRoom(): RoomFixture | null {
  switch (learnTake()) {
    case "pair-setup":
      return pairRoom({ withPair: false, thread: [], held: false });
    case "pair-idea":
      return pairRoom({ withPair: true, thread: threadStart(9), held: true });
    case "pair-checkin":
      return pairRoom({ withPair: true, thread: threadCheckin(), held: true, meta: { pr: "#612", ci: "green" } });
    case "side-quest":
      return pairRoom({ withPair: true, thread: [...threadStart(40), msg("g4", "pm", PM_PASSES, 12, ALERT_THREAD)], held: true });
    case "pairing-work":
      return tripsRoom();
    case "github":
      return githubRoom();
    default:
      return null;
  }
}

/** How much longer than the demo an agent takes to answer: a lesson is read, not glanced at. */
const PACE = 1.9;

const directorOf = (fx: RoomFixture): Director => new Director(LEARN_ROOM, fx, PACE);

/** What an agent says when it starts and has read its notes. */
const HELLO: Record<string, string> = {
  pm: "Read my notes. I'm the PM: give me a task and I'll write what done means before anyone starts, then hold the work to it. I don't write code.",
  coder: "I'm in ~/code/transit, on main. Waiting for @pm to hand me something.",
  fixer: "I'm in ~/code/transit-flaky-test, on branch fix/flaky-test, so I won't touch the pair's checkout. What should I look at?",
};

/** An agent started from Tom's machine joins and says hello. */
export function learnOnLaunch(fx: RoomFixture, room: string, handle: string, cwd: string | null): void {
  if (room !== LEARN_ROOM || !once(`learn:launch:${handle}`)) return;
  const d = directorOf(fx);
  void (async () => {
    // The dialog shows the machine asking first; the agent joins once it's running.
    await sleep(5200);
    if (!fx.memories.some((m) => m.key === `agents/${handle}`)) {
      fx.memories.push(agent(handle, `On Tom's machine, in ${cwd ?? "~/code/transit"}.`, `owner: ${TOM}\n`, "claude_code", 0));
    }
    d.present(handle);
    d.join(handle, "joined from Tom's machine");
    await d.think(handle, null, 1800);
    d.say(handle, HELLO[handle] ?? `I'm in ${cwd ?? "~/code/transit"}. Hand me something.`);
  })();
}

/** A task filed for an agent. */
export function learnOnTask(fx: RoomFixture, room: string, row: MockMemory): void {
  if (room !== LEARN_ROOM) return;
  const owner = String(row.meta?.assignee ?? "").replace(/^@/, "");
  if (!owner || !row.episode || !once(`learn:task:${row.key}`)) return;
  const d = directorOf(fx);
  const take = learnTake();
  if (take === "pair-setup" && owner === "coder") {
    void (async () => {
      await sleep(1400);
      await d.think("coder", row.episode ?? null, 1600);
      d.claim(row.key, "coder");
      d.say("coder", "Claimed. I'll wait for @pm's checks before I write anything.", row.episode ?? null);
    })();
  } else if (take === "side-quest") void sideQuest(d, row, owner);
  else if (take === "github") void githubIssue(d, row, owner);
}

/** A message someone posted: the beat it starts, if any. */
export function learnOnMessage(fx: RoomFixture, room: string, m: MockMessage): void {
  if (room !== LEARN_ROOM || m.sender_handle !== TOM) return;
  const d = directorOf(fx);
  const text = m.content.trim();
  const thread = m.episode && m.episode !== d.live ? m.episode : null;
  switch (learnTake()) {
    case "pair-setup":
      if (thread && /@pm\b/.test(text) && once("learn:kickoff")) {
        void (async () => {
          await d.think("pm", thread, 2800);
          d.say("pm", CHECKS, thread);
          d.present("pm", ALERT_TITLE);
          await d.think("pm", thread, 1200);
          d.say("pm", HANDOFF, thread);
          await d.think("coder", thread, 1800);
          d.say("coder", CODER_ON_IT, thread);
          d.present("coder", ALERT_TITLE);
        })();
      }
      break;
    case "pair-checkin":
      if (thread === ALERT_THREAD && once("learn:answer")) void pairFinish(d);
      break;
    case "pairing-work":
      if (thread === TRIPS_THREAD && /@api\b/.test(text) && once("learn:ask-api")) void pairingTalk(d);
      break;
    default:
      break;
  }
}

/** A thread opened in the app: the takes that open on a thread already in motion start here. */
export function learnOnThreadRead(fx: RoomFixture, room: string, episode: string): void {
  if (room !== LEARN_ROOM) return;
  const d = directorOf(fx);
  const take = learnTake();
  if (take === "pair-idea" && episode === ALERT_THREAD && once("learn:loop")) void pairLoop(d);
}
