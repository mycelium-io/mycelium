// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * Canonical mock data for the UI's fake-backend mode.
 *
 * These fixtures mirror the shapes the real backend serves (see
 * `src/lib/api.ts`), so with `MYCELIUM_UI_MOCK=1` the *real* UI renders every
 * surface — populated, in-progress, and empty — with no LLM and no backend
 * server. This is the frontend analogue of the backend/CLI fake
 * stacks: one place to reach any state, for design + visual work.
 *
 * Every room is Riverbus at work, a regional bus company's small software team,
 * so a screenshot reads as something a team actually does rather than as our
 * own vocabulary:
 *   - `dependencies` — a rich, converged room: the poisoned strcase-utils
 *     update, a decision the conductor brokered, flows running in task
 *     threads, pull requests with CI;
 *   - `backups`      — an in-progress negotiation over how the nightly backups
 *     are checked (nothing compiled yet), with a bridged A2A agent;
 *   - `timetable`    — the room under load: a dozen people and three dozen
 *     agents each working one rider-app or departures-board ticket;
 *   - `scratch`      — a brand-new empty room (empty states).
 */

import type {
  A2aBridgeState,
  EpisodeDetail,
  EpisodeSummary,
  MyceliumMessage,
  MemoryGraph,
  MemoryGraphEdge,
  MemoryGraphNode,
  PresenceMember,
  RoomFloor,
  RoomSubscription,
  Schedule,
  Subagent,
  VerifierFlag,
} from "@/lib/api";
import type { RoomStatus } from "@/lib/board/upstream";
import { demoDependencies, isDemoScenario } from "./demo";
import { mockId } from "./ids";
import { LEARN_ROOM, learnRoom } from "./learn";
import { PAGES_ROOM, pagesRoom } from "./pages";
import { PATTERN_ROOMS } from "./patterns";
import { reviewMemory } from "./rendered-blocks";
import { reviewMemories } from "./review-blocks";

// A fixed "now" so relative timestamps render deterministically. Callers
// offset from this; nothing here calls Date.now(), so snapshots stay stable.
const NOW = Date.parse("2026-08-28T17:30:00Z");
/** The fixtures' "now", for a mock route that answers against the real clock. */
export const MOCK_NOW = NOW;
const iso = (minsAgo: number): string => new Date(NOW - minsAgo * 60_000).toISOString();

export interface MockRoom {
  id: number;
  name: string;
  created_at: string;
  is_public: boolean;
  is_persistent: boolean;
  mas_id?: string | null;
  owner?: string | null;
  members?: string[];
  /** The room's display title, once someone gives it one. */
  title?: string | null;
  /** The pattern a room was loaded from, and the task its flow runs in. */
  pattern?: string | null;
  pattern_task?: string | null;
}

export interface MockMemory {
  key: string;
  /** Prose (most memories) or an object — the store's *structured value*
   *  shape, which `MemoryCreate.value` as an object round-trips to; the
   *  board projects a row's typed fields straight from it. Object-valued
   *  memories must also set `content_text` for search and previews. */
  value: string | Record<string, unknown>;
  /** Frontmatter the store doesn't own, read back from `MemoryRead.meta`. This
   *  is where a lease lands and where a board action writes, so a row's fields
   *  can come from here rather than from a structured value. */
  meta?: Record<string, unknown> | null;
  content_text?: string;
  created_by: string;
  updated_by?: string;
  version: number;
  updated_at?: string;
  room_name?: string;
  tags?: string[];
  expandable?: boolean;
  /** The episode URN binding this row to the thread its coordination happens in
   *  (`MemoryRead.episode`). Store-owned rather than part of `meta`, so a write
   *  carries it forward rather than replacing it — the board folds the bound
   *  episode into this row instead of drawing a second one beside it. */
  episode?: string | null;
}

export interface MockMessage {
  id: string;
  sender_handle: string;
  message_type: string;
  content: string;
  created_at: string;
  recipient_handle?: string | null;
  episode?: string | null;
  /** A structured line a surface draws instead of the prose (a conductor post's). */
  metadata?: Record<string, unknown> | null;
  /** Who its sender interrupted with it after sending it (`MessageRead.interrupted`). */
  interrupted?: { by: string; handle: string; at: string }[] | null;
  /** The emoji on it and who put each on (`MessageRead.reactions`). */
  reactions?: { emoji: string; by: string[] }[];
}

/** A subscription as the hub sends it (`WakeSubscriptionRead`): the app reads
 *  only `RoomSubscription`'s fields, but the hub always sends these too. */
export interface MockSubscription extends RoomSubscription {
  parts: boolean;
  task: string | null;
  created_at: string;
}

export interface RoomFixture {
  room: MockRoom;
  memories: MockMemory[];
  messages: MockMessage[];
  episodes: EpisodeSummary[];
  episodeDetails: Record<string, EpisodeDetail>;
  /** Live presence set, served at GET /sessions/members. A resident agent
   *  (one whose handle appears here) projects a board row; with no agents
   *  running there is otherwise no presence, so the board's resident rows come
   *  from here. */
  presence?: PresenceMember[];
  /** Floors held in the room's threads right now, served beside presence. */
  floors?: RoomFloor[];
  /** What the room's agents subscribed to, served beside presence. */
  subscriptions?: MockSubscription[];
  /** The room's agents' subagents, served at GET /subagents. */
  subagents?: Subagent[];
  /** The room's link graph (#599/#611) — undefined means "no link index yet",
   *  the same degrade-to-empty case the real backend serves for an unlinked room. */
  links?: MemoryGraph;
  // Wire frames served at GET /messages/wire, which the channel and Stream read.
  // Shaped like the persister's bus frames (a bare `{header, payload}` envelope
  // under `content`, plus the flat fields the channel and Stream read).
  wire?: Record<string, unknown>[];
  /** The room's A2A bridge, served at GET /a2a/state. Undefined means "no
   *  bridge" — the handler answers with an empty one, like the backend. */
  a2a?: A2aBridgeState;
  /** Resolved upstream state, served at GET /status. Keyed by the board row ids
   *  that mention each reference, exactly as the hub returns it, so the mock
   *  exercises the same attach path the real one does. */
  status?: RoomStatus;
  /** The room's schedules, served at GET /schedules; runs and edits are
   *  session-local, like the rest of the mock's writes. */
  schedules?: Schedule[];
  /** The verifier's lines, served at GET /verifier/flags; *It's fine* is
   *  session-local. */
  verifierFlags?: VerifierFlag[];
}

/**
 * Builds a `MemoryGraph` from a room's memories plus a hand-authored edge list,
 * deriving each node's `inbound`/`outbound` the same way the backend does
 * (`app/services/links.py:graph`): `outbound` counts every parsed link from that
 * memory, `inbound` counts only the edges that actually resolved — so a memory
 * that is only the *target* of a broken link still reads as a root (inbound=0,
 * outbound=0 → orphan; inbound=0, outbound>0 → root).
 */
function buildMockGraph(
  memories: MockMemory[],
  edges: MemoryGraphEdge[],
): MemoryGraph {
  const outbound = new Map<string, number>();
  const inbound = new Map<string, number>();
  for (const edge of edges) {
    outbound.set(edge.source, (outbound.get(edge.source) ?? 0) + 1);
    if (edge.resolved) inbound.set(edge.target, (inbound.get(edge.target) ?? 0) + 1);
  }
  const nodes: MemoryGraphNode[] = memories.map((m) => ({
    key: m.key,
    expandable: false,
    outbound: outbound.get(m.key) ?? 0,
    inbound: inbound.get(m.key) ?? 0,
  }));
  // The hub always sends `relation` and `error`, null when an edge has none,
  // so the hand-written edges only need to name them when they're set.
  const full = edges.map((e) => ({ ...e, relation: e.relation ?? null, error: e.error ?? null }));
  return { nodes, edges: full };
}

// ── agent manifests (YAML strings — the UI parses description/adapter) ─────────

const agentManifest = (description: string, adapter = "claude_code", owner?: string): string =>
  `adapter: ${adapter}\ndescription: "${description}"\n` + (owner ? `owner: ${owner}\n` : "");

/** An external A2A agent's manifest: the card the hub resolved plus what it
 *  advertises, the fields the roster and the room's connection settings read. */
const a2aManifest = (description: string, card: string, skills: string[]): string =>
  `adapter: a2a\ndescription: "${description}"\n` +
  `a2a_card: ${card}\na2a_endpoint: ${card}/a2a\n` +
  `a2a_skills: [${skills.join(", ")}]\n`;

// ── dependencies: the rich, converged room ────────────────────────────────────
//
// Riverbus's dependencies room, the week advisory SC-2026-0419 lands: strcase-utils
// 4.1.3 and 4.1.4 shipped an install script that sends the machine's environment,
// tokens included, to an outside server. It reaches the timetable exporter two
// levels down (transitkit-export -> fastcsv-lite -> strcase-utils). The lockfile
// pins 4.1.2, but the nightly build runs `npm install` and resolved 4.1.3 on
// Tuesday, so its CI tokens are out. Beth (@operator) runs the room. @auditor
// traces it through the lockfile history and the CI logs, @researcher reads
// what's known about the payload, @updater proposes and writes the fixes, and
// @reviewer checks each diff and the package's publish history.

const depsEpisode = (shortId: string): string =>
  `urn:mycelium:episode:dependencies:${shortId}`;

// The rotation-night call the conductor brokered. It is an *orphan* episode — no
// board row is bound to it — because a task's thread is the task's own, not the
// conversation that produced it. The two tasks it compiled each carry their own
// thread below; this URN stays the negotiation's record (Episodes rail, message feed).
const DEPS_EPISODE = depsEpisode("e4f1a2");
// The room's own channel. A message with no thread lands here, and a ping about
// a thread is raised here — which is why the ping's own episode is this one and
// the thread it names is in its payload.
const DEPS_LIVE = depsEpisode("live");
// The "rotate the CI tokens" task's own thread: where updater and reviewer stage
// that one row, and what the pings below point at. Its own episode, minted when
// the row was, not the negotiation's.
const ROTATE_THREAD = depsEpisode("f1a5c7");
// The "drop the strcase-utils pin" task's thread.
const DROP_PIN_THREAD = depsEpisode("d2b8e0");
// The "switch the nightly build to npm ci" task's thread, where the release flow runs.
const NPM_CI_THREAD = depsEpisode("d6f8b0");

// The one call the conductor brokered: when the CI tokens get rotated. Beth
// wanted it done this afternoon; updater wanted it after the last deploy of the
// day, since rotating mid-afternoon breaks every build that's running, and
// countered tonight at 22:00. They settled on tonight at 22:00. A short,
// ordinary decision, not a set piece.
//
// The *chat* is the source. Each reply is a channel broadcast (`say`), and the
// conductor reads it and emits the structured messages it implies. So one move drives
// three things — the broadcast, the coordination_tick it interprets that from,
// and the raw message behind it — and they can't disagree. `ask`
// is the conductor's prompt that precedes a reply (it addresses one at a time).
const DEPS_CONSENSUS = { rotate: "friday 22:00" };
interface DepsMove {
  round: number;
  who: string;
  action: string;
  offer: Record<string, string>;
  say: string;
  ask?: string;
}
const depsMoves: DepsMove[] = [
  { round: 1, who: "operator", action: "propose", offer: { rotate: "friday 15:00" },
    ask: "when do the ci tokens get rotated? this afternoon, or tonight? @operator?",
    say: "this afternoon. those tokens have been out since tuesday." },
  { round: 1, who: "updater", action: "counter", offer: { rotate: "friday 22:00" },
    ask: "@updater, workable?",
    say: "this afternoon breaks every build that's running. the last deploy finishes at 21:30. tonight at 22:00, and the nightly export picks up the new tokens." },
  { round: 2, who: "operator", action: "accept", offer: DEPS_CONSENSUS,
    ask: "the offer on the table is tonight at 22:00. accept?",
    say: "yes, as long as it's done before the nightly export runs." },
  { round: 2, who: "updater", action: "accept", offer: DEPS_CONSENSUS,
    say: "agreed." },
];

const depsMessageChain: MyceliumMessage[] = [
  ...depsMoves.map((m, i) => ({
    header: {
      protocol: "ioc",
      kind: "exchange",
      subkind: "tick",
      participants: { actors: [{ id: "conductor", role: "mediator" }, { id: m.who, role: "agent" }] },
      message: { id: `m${i + 1}`, parents: i ? [`m${i}`] : [], episode: DEPS_EPISODE },
      context: { topic: "urn:mycelium:topic:dependencies" },
    },
    payload: { type: m.action, data: { round: m.round, offer: m.offer } },
  })),
  {
    header: {
      protocol: "ioc",
      kind: "commit",
      subkind: "converged",
      participants: {
        actors: [
          { id: "conductor", role: "mediator" },
          { id: "operator", role: "human" },
          { id: "updater", role: "agent" },
        ],
      },
      message: { id: `m${depsMoves.length + 1}`, parents: [`m${depsMoves.length}`], episode: DEPS_EPISODE },
      context: { topic: "urn:mycelium:topic:dependencies" },
    },
    payload: {
      type: "consensus",
      data: { assignments: DEPS_CONSENSUS },
    },
  },
];

// The mediated negotiation as it appears on the wire: for each move, the
// conductor's optional prompt and the agent's reply (both chat broadcasts, shown
// in the channel), then the coordination_tick the conductor emits from that reply
// (in the wire history, filtered out of the channel). Interleaved and
// timestamped so the transcript reads in order — the chat drives the messages.
const depsNegotiation: MockMessage[] = (() => {
  const out: MockMessage[] = [];
  let at = 46; // minutes ago; ticks down as the exchange proceeds
  const step = () => iso((at -= 0.2));
  depsMoves.forEach((m, i) => {
    if (m.ask) {
      out.push({ id: mockId(`neg-ask-${i}`), sender_handle: "conductor", message_type: "broadcast", content: m.ask, created_at: step() });
    }
    out.push({ id: mockId(`neg-say-${i}`), sender_handle: m.who, message_type: "broadcast", content: m.say, created_at: step() });
    out.push({
      id: mockId(`tick-${i + 1}`),
      sender_handle: "conductor",
      message_type: "coordination_tick",
      content: JSON.stringify({ round: m.round, participant_id: m.who, action: m.action, current_offer: m.offer, episode: DEPS_EPISODE }),
      created_at: step(),
      episode: DEPS_EPISODE,
    });
  });
  return out;
})();

// The message chain as persister bus frames: bare `{header, payload}` under content,
// with the flat sender_handle/message_type/created_at the channel and Stream read.
const depsWireFrames: Record<string, unknown>[] = depsMessageChain.map((env, i) => ({
  message_type: `envelope_${env.header.kind}`,
  sender_handle: env.header.participants?.actors?.[0]?.id ?? "conductor",
  created_at: iso(44 - i),
  content: env,
}));

/**
 * A thread's activity as the room hears it: a **ping**, and only a ping.
 *
 * The shape the backend raises (`room_channels.raise_ping`) — an exchange
 * envelope in `live` naming the thread that moved, who wrote and which message,
 * carrying no prose, so there is nothing here to echo even by accident.
 *
 * A ping is a control frame: it belongs to the wire feed, not the message
 * list. The conversational read drops it; the transcript replay is where it
 * survives a reload.
 */
function depsPing(
  message: string,
  sender: string,
  minutesAgo: number,
  episode: string = ROTATE_THREAD,
): Record<string, unknown> {
  return {
    id: mockId(`ping-${message}`),
    sender_handle: "system",
    message_type: "envelope_exchange",
    created_at: iso(minutesAgo),
    room_name: "dependencies",
    episode: DEPS_LIVE,
    content: {
      envelope: {
        header: {
          kind: "exchange",
          message: { id: mockId(`ping-${message}`), parents: [], episode: DEPS_LIVE },
          participants: { actors: [{ id: "system", role: "coordinator" }] },
        },
        payload: { type: "ping", data: { episode, sender, message: mockId(message) } },
      },
    },
  };
}

/**
 * A board event as the room hears it: a **notice** — a task filed, claimed,
 * handed back or resolved.
 *
 * The mirror of {@link depsPing} — an exchange envelope in `live` naming the
 * task the event was about (key, title, thread to open, who moved it), so the
 * board's changes read as something the room *did*, in sequence with the chat,
 * rather than appearing silently on another tab. ``kind`` rides on a ``filed``
 * notice so the line reads "New decision", not always "New task".
 */
function depsNotice(
  subkind: string,
  key: string,
  title: string,
  episode: string,
  by: string,
  minutesAgo: number,
  kind?: string,
  assignee?: string,
): Record<string, unknown> {
  const id = mockId(`notice-${subkind}-${key}`);
  return {
    id,
    sender_handle: "system",
    message_type: "envelope_exchange",
    created_at: iso(minutesAgo),
    room_name: "dependencies",
    episode: DEPS_LIVE,
    content: {
      envelope: {
        header: {
          kind: "exchange",
          message: { id, parents: [], episode: DEPS_LIVE },
          participants: { actors: [{ id: "system", role: "coordinator" }] },
        },
        payload: {
          type: "notice",
          data: { subkind, key, title, episode, by, ...(kind ? { kind } : {}), ...(assignee ? { for: assignee } : {}) },
        },
      },
    },
  };
}

const depsEpisodeSummary: EpisodeSummary = {
  short_id: "e4f1a2",
  episode: DEPS_EPISODE,
  topic: "urn:mycelium:topic:dependencies",
  outcome: "converged",
  subkind: "converged",
  participants: ["operator", "updater", "conductor"],
  assignments: { rotate: "friday 22:00" },
  tasks: ["work/rotate-ci-tokens", "work/drop-strcase-pin"],
  message_count: 3,
  updated_at: iso(42),
  updated_by: "conductor",
};

// A run the conductor is walking right now inside the "rotate the CI tokens"
// task's thread: updater asked to rotate the deploy key along with the rest,
// Beth blocked it, and it is back with updater. Its record is an episode of its
// own, nested in the thread (``within``) and reading the same slice (``episode``):
// the task stays one row and one thread.
const depsGatedEpisode: EpisodeSummary = {
  short_id: "f10a2c",
  episode: ROTATE_THREAD,
  topic: "urn:mycelium:topic:dependencies",
  outcome: "open",
  subkind: null,
  participants: ["updater", "operator", "conductor"],
  assignments: null,
  tasks: [],
  message_count: 5,
  updated_at: iso(2),
  updated_by: "conductor",
  within: ROTATE_THREAD,
  current_step: "propose",
  flow: {
    name: "gated",
    description: "A proposer proposes, a guardian approves or blocks; a block sends it back.",
    roles: ["proposer", "guardian"],
    max_steps: 6,
    bound: { proposer: "updater", guardian: "operator" },
    cast: ["updater", "operator"],
    ask: "rotate every token the nightly build had tonight, the deploy key included",
    steps: [
      { id: "propose", to: "proposer", next: "review", prompt: "{ask}\n\nState exactly what you intend to do." },
      { id: "review", to: "guardian", next: { accept: "approved", reject: "propose", default: "propose" }, prompt: "A proposal is on the table:\n\n{reply}\n\nApprove it or block it." },
      { id: "approved", end: "resolved" },
    ],
  },
  trace: [
    { step: "propose", turn: 1, asked: ["updater"], stances: { updater: null }, stance: null, next: "review", at: iso(6) },
    { step: "review", turn: 2, asked: ["operator"], stances: { operator: "reject" }, stance: "reject", next: "propose", at: iso(3) },
  ],
};

// The other two built-in flows, and one a room wrote for itself, so the pane
// has every shape a flow can take: a fan-out in progress, a round-robin that
// finished, and a long branching one deep in its loops.
const depsFanOutEpisode: EpisodeSummary = {
  short_id: "a2b3c4",
  episode: DROP_PIN_THREAD,
  topic: "urn:mycelium:topic:dependencies",
  outcome: "open",
  subkind: null,
  participants: ["operator", "updater", "reviewer", "conductor"],
  assignments: null,
  tasks: [],
  message_count: 4,
  updated_at: iso(4),
  updated_by: "conductor",
  within: DROP_PIN_THREAD,
  current_step: "combine",
  flow: {
    name: "fan-out",
    description: "A lead asks every worker at once, then combines what came back.",
    roles: ["lead"],
    max_steps: 6,
    bound: { lead: "operator" },
    cast: ["operator", "updater", "reviewer"],
    ask: "plan the end of the hold: who checks the next strcase-utils release and how",
    steps: [
      { id: "gather", to: "workers", next: "combine", prompt: "{ask}\n\nAnswer with what you can contribute, what you would need, and any blocker you see." },
      { id: "combine", to: "lead", next: "done", prompt: "You asked the team: {ask}\n\nThey answered:\n{replies}\n\nCombine those into one plan." },
      { id: "done", end: "resolved" },
    ],
  },
  trace: [
    { step: "gather", turn: 1, asked: ["updater", "reviewer"], stances: { updater: null, reviewer: null }, stance: null, next: "combine", at: iso(5) },
  ],
};

// An earlier run in the rotation thread, finished: the pane shows the latest run
// and reaches this one from its record.
const depsRoundRobinEpisode: EpisodeSummary = {
  short_id: "c7d8e9",
  episode: ROTATE_THREAD,
  topic: "urn:mycelium:topic:dependencies",
  outcome: "resolved",
  subkind: null,
  participants: ["updater", "reviewer", "operator", "conductor"],
  assignments: null,
  tasks: [],
  message_count: 8,
  updated_at: iso(40),
  updated_by: "conductor",
  within: ROTATE_THREAD,
  current_step: null,
  flow: {
    name: "round-robin",
    description: "Every member speaks in turn, for a fixed number of rounds.",
    roles: [],
    max_steps: 12,
    bound: {},
    cast: ["updater", "reviewer", "operator"],
    ask: "should the nightly export keep running until the tokens are rotated, and with which tokens",
    steps: [
      { id: "round", to: "each", rounds: 2, next: "done", prompt: "Round {round} of {rounds}.\n\nThe question: {ask}" },
      { id: "done", end: "resolved" },
    ],
  },
  trace: [
    { step: "round", turn: 1, asked: ["updater", "reviewer", "operator"], stances: { updater: null, reviewer: null, operator: null }, stance: null, next: "round", at: iso(44) },
    { step: "round", turn: 2, asked: ["updater", "reviewer", "operator"], stances: { updater: "accept", reviewer: "accept", operator: "accept" }, stance: "accept", next: "done", at: iso(41) },
  ],
};

// A flow the room wrote for itself: ship the npm ci switch as one change, with a
// security review, test builds and a sign-off, any of which can send it back.
const depsReleaseEpisode: EpisodeSummary = {
  short_id: "d4e5f6",
  episode: NPM_CI_THREAD,
  topic: "urn:mycelium:topic:dependencies",
  outcome: "open",
  subkind: null,
  participants: ["updater", "reviewer", "operator", "conductor"],
  assignments: null,
  tasks: [],
  message_count: 14,
  updated_at: iso(1),
  updated_by: "conductor",
  within: NPM_CI_THREAD,
  current_step: "security",
  flow: {
    name: "release",
    description: "Plan with the team, pass a security review, run test builds, get sign-off; any block sends it back.",
    roles: ["lead", "guardian", "human", "tester"],
    max_steps: 24,
    bound: { lead: "updater", guardian: "reviewer", human: "operator", tester: "updater" },
    cast: ["updater", "reviewer", "operator"],
    ask: "ship the npm ci switch as one change",
    steps: [
      { id: "triage", to: "lead", next: "plan", prompt: "{ask}\n\nSay what has to be true before this ships." },
      { id: "plan", to: "each", next: "combine", prompt: "{ask}\n\nWhat is your part, and what do you need?" },
      { id: "combine", to: "lead", next: "security", prompt: "The team said:\n{replies}\n\nCombine into one plan." },
      { id: "security", to: "guardian", next: { accept: "test-builds", reject: "revise", silent: "escalate", default: "revise" }, prompt: "Review the plan for anything that could pull a package the lockfile doesn't name or leak a token:\n{reply}" },
      { id: "revise", to: "lead", next: "security", prompt: "The review found a problem:\n{reply}\n\nFix the plan." },
      { id: "escalate", to: "human", next: { accept: "test-builds", reject: "abandoned", default: "escalate" }, prompt: "The review didn't answer. Go ahead anyway?" },
      { id: "test-builds", to: "tester", next: { accept: "signoff", reject: "rollback" }, prompt: "Run the nightly build ten times on the build server and report." },
      { id: "signoff", to: "guardian", next: { accept: "shipped", reject: "rollback" }, prompt: "The test builds passed. Sign off?" },
      { id: "rollback", to: "tester", next: "revise", prompt: "Switch the nightly build back to its last config and say what you saw." },
      { id: "shipped", end: "resolved" },
      { id: "abandoned", end: "rejected" },
    ],
  },
  trace: [
    { step: "triage", turn: 1, asked: ["updater"], stances: { updater: null }, stance: null, next: "plan", at: iso(30) },
    { step: "plan", turn: 2, asked: ["updater", "reviewer", "operator"], stances: { updater: null, reviewer: null, operator: null }, stance: null, next: "combine", at: iso(27) },
    { step: "combine", turn: 3, asked: ["updater"], stances: { updater: null }, stance: null, next: "security", at: iso(24) },
    { step: "security", turn: 4, asked: ["reviewer"], stances: { reviewer: "reject" }, stance: "reject", next: "revise", at: iso(21) },
    { step: "revise", turn: 5, asked: ["updater"], stances: { updater: null }, stance: null, next: "security", at: iso(18) },
    { step: "security", turn: 6, asked: ["reviewer"], stances: { reviewer: null }, stance: "silent", next: "escalate", at: iso(15) },
    { step: "escalate", turn: 7, asked: ["operator"], stances: { operator: "accept" }, stance: "accept", next: "test-builds", at: iso(12) },
    { step: "test-builds", turn: 8, asked: ["updater"], stances: { updater: "reject" }, stance: "reject", next: "rollback", at: iso(9) },
    { step: "rollback", turn: 9, asked: ["updater"], stances: { updater: null }, stance: null, next: "revise", at: iso(6) },
    { step: "revise", turn: 10, asked: ["updater"], stances: { updater: null }, stance: null, next: "security", at: iso(3) },
  ],
};

// Coordination-state memories the board projects into rows. Every one is what
// the docs promise a task is: a markdown file with frontmatter — prose in the
// body (`value`), the row's typed fields in `meta`. The board reads status,
// owner, priority, ci, pr, branch, blocks and choices from that frontmatter, the
// same keys a `memory set --meta` writes. And every row carries its own
// `episode`: a thread is per-item, minted when the row is, so each has one to
// open whether or not anyone has spoken in it yet. Together they give the board
// something in every attention filter (needs-you, in-flight, resolved) and a
// column for every inferred field, without any in-app demo layer.
const depsBoardRows: MockMemory[] = [
  // The epic: a task with parts. Each part names it with `part-of`, and the
  // board draws it as a path, ordered by the parts' `depends-on`.
  {
    key: "work/strcase-utils-cleanup",
    value:
      "Clean up after strcase-utils 4.1.3\n\n" +
      "Get the poisoned strcase-utils out of every build, and close what it exposed " +
      "before the next nightly export.",
    meta: { kind: "action", status: "open", assignee: "@updater", priority: "high" },
    content_text: "Get strcase-utils 4.1.3 out of every build and close what it exposed.",
    created_by: "operator",
    updated_by: "operator",
    version: 1,
    updated_at: iso(60 * 25),
    episode: depsEpisode("e0a2c4"),
  },
  // What the rotation-night agreement compiled into. Two tasks from one negotiation
  // are two tasks with two threads, not two rows sharing the conversation that
  // produced them — so each carries its own episode, not the negotiation's.
  {
    key: "work/rotate-ci-tokens",
    value:
      "Rotate the CI tokens the nightly build had\n\n" +
      "NPM_TOKEN, the GitHub token and the feed upload key were all in the nightly build's " +
      "environment on Tuesday. Rotate them tonight at 22:00, after the last deploy. " +
      "Waiting on the npm ci switch (#502), so the new tokens don't leak the same way.",
    meta: {
      "part-of": "work/strcase-utils-cleanup",
      "depends-on": ["work/npm-ci-nightly", "work/review-ignore-scripts", "failed/dry-run-nightly"],
      kind: "action",
      status: "open",
      assignee: "@updater",
      priority: "high",
      issue: "#502",
    },
    content_text: "Rotate the CI tokens the nightly build had, tonight at 22:00. Waiting on the npm ci switch.",
    created_by: "conductor",
    updated_by: "conductor",
    version: 1,
    updated_at: iso(40),
    episode: ROTATE_THREAD,
  },
  {
    key: "work/drop-strcase-pin",
    value: "Drop the strcase-utils pin after the hold",
    meta: { "depends-on": ["work/rotate-ci-tokens"], kind: "action", status: "open", assignee: "@updater", issue: "#499" },
    content_text: "Drop the 4.1.2 pin once a clean release has been out for seven days.",
    created_by: "conductor",
    updated_by: "conductor",
    version: 1,
    updated_at: iso(40),
    episode: DROP_PIN_THREAD,
  },
  {
    key: "decisions/strcase-utils-version",
    value: "Take strcase-utils 4.1.5, or stay on 4.1.2 for seven days?",
    meta: {
      status: "open",
      kind: "decision",
      owner: null,
      priority: "urgent",
      choices: ["take 4.1.5", "stay on 4.1.2"],
      asked_by: "@auditor",
      ttl_minutes: 120,
    },
    content_text: "Updater wants 4.1.5, the release the advisory names as the fix. Auditor wants to stay pinned to 4.1.2 and take nothing newer for seven days. Nobody's called it yet.",
    created_by: "auditor",
    updated_by: "auditor",
    version: 1,
    updated_at: iso(6),
    episode: depsEpisode("a1c3e5"),
  },
  {
    key: "failed/dry-run-nightly",
    value: "Dry-run the nightly build with npm ci",
    meta: {
      "part-of": "work/strcase-utils-cleanup",
      "depends-on": ["work/npm-ci-nightly"],
      status: "blocked",
      kind: "blocked",
      owner: "@operator",
      priority: "high",
      blocked_by: ["#502"],
      issue: "#502",
    },
    content_text: "Can't dry-run the nightly build until the npm ci PR is on the build server (#502).",
    created_by: "operator",
    updated_by: "operator",
    version: 1,
    updated_at: iso(40),
    episode: depsEpisode("b4d6f8"),
  },
  {
    key: "work/review-ignore-scripts",
    value: "Review the install-script block (PR #504)",
    meta: { "part-of": "work/strcase-utils-cleanup", "depends-on": ["work/pin-strcase-utils"],
      status: "in_review",
      kind: "review",
      owner: "@reviewer",
      priority: "high",
      pr: "#504",
      ci: "green",
      branch: "fix/ignore-scripts",
      ttl_minutes: 720,
    },
    content_text: "PR #504 on fix/ignore-scripts. CI is green. It wants a review.",
    created_by: "updater",
    updated_by: "updater",
    version: 1,
    updated_at: iso(12),
    episode: depsEpisode("c5e7a9"),
  },
  {
    key: "work/npm-ci-nightly",
    value: "Switch the nightly build to npm ci",
    meta: { "part-of": "work/strcase-utils-cleanup", "depends-on": ["work/pin-strcase-utils"],
      status: "in_progress",
      kind: "action",
      owner: "@updater",
      priority: "high",
      branch: "ci/npm-ci",
      pr: "#502",
      ci: "green",
      blocks: ["Rotate the CI tokens the nightly build had"],
    },
    content_text: "Switching the nightly build from npm install to npm ci on ci/npm-ci. PR #502. CI is green.",
    created_by: "updater",
    updated_by: "updater",
    version: 2,
    updated_at: iso(12),
    episode: NPM_CI_THREAD,
  },
  {
    key: "work/egress-alerts",
    value: "Alert us when a build calls an unknown host",
    meta: { "depends-on": ["work/pin-strcase-utils"],
      status: "in_progress",
      kind: "action",
      owner: "@operator",
      priority: "normal",
      branch: "ci/egress-alert",
      ci: "running",
    },
    content_text: "A message to the room when a build connects to a host that isn't on the allow list. On ci/egress-alert. CI is running.",
    created_by: "operator",
    updated_by: "operator",
    version: 1,
    updated_at: iso(3),
    episode: depsEpisode("e7a9c1"),
  },
  {
    key: "failed/departures-npm-install",
    value: "The departures build runs npm install too",
    meta: {
      status: "in_review",
      kind: "concern",
      owner: "@updater",
      priority: "normal",
      ci: "red",
      branch: "ci/departures-npm-ci",
      ttl_minutes: 1440,
    },
    content_text: "riverbus/departures runs npm install on every build, so it could pull a bad release too. The fix is on ci/departures-npm-ci. CI is red.",
    created_by: "updater",
    updated_by: "updater",
    version: 1,
    updated_at: iso(55),
    episode: depsEpisode("f8b0d2"),
  },
  {
    key: "work/pin-strcase-utils",
    value: "Pin strcase-utils to 4.1.2",
    meta: {
      "part-of": "work/strcase-utils-cleanup",
      status: "resolved",
      kind: "action",
      owner: "@updater",
      priority: "urgent",
      pr: "#499",
      ci: "green",
      ttl_minutes: 1440,
    },
    content_text: "strcase-utils is pinned to 4.1.2 in the exporter's overrides (PR #499).",
    created_by: "updater",
    updated_by: "updater",
    version: 2,
    updated_at: iso(62),
    episode: depsEpisode("a9c1e3"),
  },
  {
    key: "decisions/keep-nightly-export",
    value: "Keep the nightly export running during the cleanup",
    meta: {
      status: "resolved",
      kind: "concern",
      owner: "@operator",
      priority: "normal",
      issue: "#468",
      promoted: true,
      ttl_minutes: 1440,
    },
    content_text: "We keep the nightly timetable export running through the cleanup, so trip planners get Saturday's feed. It runs with no publish tokens until they're rotated.",
    created_by: "operator",
    updated_by: "operator",
    version: 1,
    updated_at: iso(200),
    episode: depsEpisode("b0d2f4"),
  },
];

const dependencies: RoomFixture = {
  room: {
    id: 1,
    name: "dependencies",
    created_at: iso(60 * 26),
    is_public: true,
    is_persistent: true,
    mas_id: "mas_7c1e9a2b",
  },
  memories: [
    // A thread started from a message (h6), not a task: no board row, just the
    // conversation, under the message in the channel.
    {
      key: "threads/which-hosts-may-a-build-call",
      value: "Which hosts may a build call?",
      meta: { from: mockId("h6") },
      created_by: "reviewer",
      version: 1,
      updated_at: iso(70),
      episode: depsEpisode("e7a1c3"),
    },
    {
      key: "agents/updater",
      value: agentManifest("Proposes dependency fixes and opens the pull requests for them."),
      created_by: "operator",
      version: 1,
      updated_at: iso(60 * 20),
      episode: depsEpisode("a2c4e6"),
    },
    {
      key: "agents/reviewer",
      value: agentManifest("Checks each diff and the package's publish history."),
      created_by: "operator",
      version: 1,
      updated_at: iso(60 * 20),
      episode: depsEpisode("b3d5f7"),
    },
    {
      key: "agents/auditor",
      value: agentManifest("Traces where a package came from through the lockfile history and the CI logs."),
      created_by: "operator",
      version: 1,
      updated_at: iso(60 * 20),
      episode: depsEpisode("d5f7b9"),
    },
    {
      key: "agents/researcher",
      value: agentManifest("Reads what's known about an advisory and what its payload does."),
      created_by: "operator",
      version: 1,
      updated_at: iso(60 * 20),
      episode: depsEpisode("e6b8d0"),
    },
    {
      key: "agents/conductor",
      value: agentManifest("Runs a flow in a task's thread, like helping members agree.", "engine"),
      created_by: "operator",
      version: 1,
      updated_at: iso(60 * 20),
      episode: depsEpisode("c4e6a8"),
    },
    {
      key: "decisions/release-cooldown",
      value: "Hold new releases for seven days unless an advisory names the fix. Pin strcase-utils to 4.1.2 until then, and rotate the CI tokens tonight at 22:00.",
      content_text: "Hold new releases for seven days unless an advisory names the fix. Pin strcase-utils to 4.1.2 until then, and rotate the CI tokens tonight at 22:00.",
      created_by: "conductor",
      version: 3,
      updated_at: iso(41),
      episode: depsEpisode("e6a8c0"),
    },
    {
      key: "context/goal",
      value: "Get strcase-utils 4.1.3 out of every build and rotate every token it could have read.",
      content_text: "Get strcase-utils 4.1.3 out of every build and rotate every token it could have read.",
      created_by: "operator",
      version: 1,
      updated_at: iso(60 * 25),
      episode: depsEpisode("f7b9d1"),
    },
    {
      key: "status/this-week",
      value: "strcase-utils is pinned to 4.1.2. The npm ci switch is built and waiting on a dry run. The tokens get rotated tonight at 22:00.",
      content_text: "strcase-utils is pinned to 4.1.2. The npm ci switch is built and waiting on a dry run. The tokens get rotated tonight at 22:00.",
      created_by: "updater",
      version: 2,
      updated_at: iso(120),
      episode: depsEpisode("a8c0e2"),
    },
    {
      key: "context/briefing",
      value:
        "# Where dependencies stands\n\n" +
        "**Decision.** New releases wait seven days unless an advisory names the fix. The CI tokens get rotated tonight at 22:00, after the last deploy.\n\n" +
        "**Status.** strcase-utils is pinned to 4.1.2. The npm ci switch is built and waiting on a dry run. The install-script block is in review.\n\n" +
        "**Goal.** Get strcase-utils 4.1.3 out of every build and rotate every token it could have read.\n\n" +
        "_Owners._ @updater writes the fixes. @reviewer checks each diff. @auditor traces what ran where.",
      content_text:
        "Dependencies briefing. strcase-utils is pinned to 4.1.2. The tokens get rotated tonight. The install-script block is in review.\n\n" +
        "The goal this all serves, embedded verbatim:\n\n![[context/goal]]",
      created_by: "operator",
      version: 1,
      updated_at: iso(38),
      episode: depsEpisode("b9d1f3"),
    },
    // A review with frozen `mycelium-render` blocks (`rendered-blocks.ts`).
    reviewMemory(iso(12)),
    ...depsBoardRows,
    ...reviewMemories(iso),
    // Files put in the room (uploads.ts stores each from its text). The hub
    // writes a `.md` file under a `.markdown` key.
    {
      key: "uploads/sc-2026-0419.json",
      value:
        '{\n  "id": "SC-2026-0419",\n  "package": "strcase-utils",\n  "affected": ["4.1.3", "4.1.4"],\n  "fixed": "4.1.5",\n  "summary": "An install script sends the environment to an outside host."\n}\n',
      meta: { filename: "sc-2026-0419.json" },
      created_by: "researcher",
      version: 1,
      updated_at: iso(95),
    },
    {
      key: "uploads/nightly-installs.csv",
      value: "build,date,command,strcase-utils\n2291,2026-08-24,npm install,4.1.2\n2292,2026-08-25,npm install,4.1.3\n2293,2026-08-26,npm install,4.1.3\n2294,2026-08-27,npm install,4.1.2\n",
      meta: { filename: "nightly-installs.csv" },
      created_by: "auditor",
      version: 1,
      updated_at: iso(64),
    },
    {
      key: "uploads/token-rotation-plan.markdown",
      value:
        "# Token rotation plan\n\n- Revoke NPM_TOKEN and issue a new one with publish rights only.\n- Replace the GitHub token the nightly build uses.\n- Replace the feed upload key and check trip planners still pull the feed.\n",
      meta: { filename: "token-rotation-plan.md" },
      created_by: "updater",
      version: 1,
      updated_at: iso(22),
    },
  ],
  // The channel is the room's whole history, so every row on the board is a thing
  // it once filed: the chat lines below set up each filing, and the task-created
  // notices in the envelope feed are the filings themselves. Read top to bottom it is
  // one arc — set up the room, pin strcase-utils, build the npm ci switch, broker
  // rotation night, file what it breaks into, then chase the install scripts.
  messages: [
    // ── what the room read up on before it started (two days ago): the Links
    //    view's web links and `scheme:id` references ──
    { id: mockId("k1"), sender_handle: "researcher", message_type: "broadcast", content: "worth reading before we start. [SC-2026-0419](https://advisories.example/SC-2026-0419) and https://docs.npmjs.com/cli/commands/npm-ci", created_at: iso(60 * 50) },
    { id: mockId("k2"), sender_handle: "operator", message_type: "broadcast", content: "the feed trip planners read is gtfs:summer-26@v3, and the advisory's ticket is tracker:1187.", created_at: iso(60 * 49) },
    { id: mockId("k3"), sender_handle: "auditor", message_type: "broadcast", content: "the bad installs look like tracker:1229. same cause as [Pin transitive dependencies with overrides](https://github.com/riverbus/departures/pull/412).", created_at: iso(60 * 48) },
    { id: mockId("k4"), sender_handle: "operator", message_type: "broadcast", content: "the feed is gtfs:summer-26@v4 now. still tracking tracker:1229.", created_at: iso(60 * 47) },
    // ── setting the room up, and the early work (a day ago) ──
    { id: mockId("h1"), sender_handle: "operator", message_type: "broadcast", content: "SC-2026-0419 says strcase-utils 4.1.3 and 4.1.4 send the build's environment to an outside server. the exporter pulls it in through fastcsv-lite. @updater @auditor can you take the fix and the trace?", created_at: iso(60 * 25) },
    { id: mockId("h2"), sender_handle: "updater", message_type: "broadcast", content: "on it. pinning strcase-utils to 4.1.2 first, so nothing resolves 4.1.3 while we work.", created_at: iso(1440) },
    { id: mockId("h3"), sender_handle: "updater", message_type: "broadcast", content: "the pin is merged (#499). starting on the npm ci switch.", created_at: iso(1400), reactions: [{ emoji: "🎉", by: ["operator", "reviewer"] }, { emoji: "🚀", by: ["reviewer"] }] },
    // ── the npm ci switch gets built, and the work hanging off it ──
    { id: mockId("h4"), sender_handle: "updater", message_type: "broadcast", content: "the nightly build passes with npm ci on my machine. #502 is approved and green, so it can go to the build server.", created_at: iso(140) },
    { id: mockId("h5"), sender_handle: "reviewer", message_type: "broadcast", content: "i'll check it. i need it on the build server to see what it actually fetches.", created_at: iso(130) },
    { id: mockId("h6"), sender_handle: "operator", message_type: "broadcast", content: "adding an alert for when a build calls a host we don't know, so we hear about the next one before an advisory does.", created_at: iso(95) },
    // The thread started from h6, in its own episode: it reads under h6 as one line.
    { id: mockId("t6a"), sender_handle: "reviewer", message_type: "broadcast", content: "what counts as unknown? the build talks to the registry and github all night.", created_at: iso(90), episode: depsEpisode("e7a1c3") },
    { id: mockId("t6b"), sender_handle: "updater", message_type: "broadcast", content: "anything off the allow list. that's the registry, github and our feed bucket.", created_at: iso(80), episode: depsEpisode("e7a1c3") },
    { id: mockId("t6c"), sender_handle: "operator", message_type: "broadcast", content: "good. send it to the room and to my phone, not email.", created_at: iso(70), episode: depsEpisode("e7a1c3") },
    { id: mockId("h7"), sender_handle: "updater", message_type: "broadcast", content: "the departures build runs npm install too. filing it, i'll switch it after the exporter.", created_at: iso(58) },
    // Updater's subagents posting as themselves.
    { id: mockId("s1"), sender_handle: "updater:tests", message_type: "broadcast", content: "install tests pass on the build server. 41 of 41 pass, the 4.1.3 case included.", created_at: iso(3) },
    { id: mockId("s2"), sender_handle: "updater:review", message_type: "broadcast", content: "#504's allow list looks right. one gap is a package added after the list. it still runs its script. adding a test for it.", created_at: iso(1) },
    // Updater forgets #499 merged yesterday (h3): the verifier's darker line.
    { id: mockId("h7b"), sender_handle: "updater", message_type: "broadcast", content: "the npm ci switch sits on top of #499, which still needs a review before it can merge.", created_at: iso(55) },
    // ── the dry-run-first correction ──
    { id: mockId("q1"), sender_handle: "reviewer", message_type: "broadcast", content: "can we switch the nightly build to npm ci before a dry run? it passes on updater's machine.", created_at: iso(52) },
    { id: mockId("q2"), sender_handle: "operator", message_type: "broadcast", content: "no. a laptop has a warm cache and no tokens. if the nightly breaks, trip planners get no feed on saturday. dry run first.", created_at: iso(51) },
    { id: mockId("q3"), sender_handle: "reviewer", message_type: "broadcast", content: "fair. i'll dry-run it on the build server and keep it switched off until then.", created_at: iso(50) },
    // ── the rotation-night call ──
    { id: mockId("a1"), sender_handle: "operator", message_type: "broadcast", content: "@conductor round-robin @~operator @~updater: we need a time to rotate the ci tokens.", created_at: iso(48) },
    { id: mockId("a2"), sender_handle: "operator", message_type: "coordination_join", content: JSON.stringify({ handle: "operator", intent: "rotated as soon as possible", episode: DEPS_EPISODE }), created_at: iso(47), episode: DEPS_EPISODE },
    { id: mockId("a3"), sender_handle: "updater", message_type: "coordination_join", content: JSON.stringify({ handle: "updater", intent: "no running builds broken", episode: DEPS_EPISODE }), created_at: iso(47), episode: DEPS_EPISODE },
    // The conductor brokers a couple of short rounds. Each reply is a chat
    // broadcast; the conductor reads it and emits a coordination_tick
    // from it. The chat is the source (see depsMoves).
    ...depsNegotiation,
    { id: mockId("a6"), sender_handle: "conductor", message_type: "coordination_consensus", content: JSON.stringify({ assignments: { rotate: "friday 22:00" }, episode: DEPS_EPISODE }), created_at: iso(41), episode: DEPS_EPISODE },
    // The room files the work the call breaks into. The two task-created notices
    // land right after this line (see the envelope feed below), so the chat reads
    // "here is the work" → the tasks, in sequence.
    { id: mockId("file1"), sender_handle: "conductor", message_type: "broadcast", content: "settled. the ci tokens get rotated tonight at 22:00. filing the work now.", created_at: iso(40) },
    { id: mockId("a7"), sender_handle: "auditor", message_type: "broadcast", content: "the pin has held a full day. 312 installs, none resolved 4.1.3.", created_at: iso(30) },
    // ── follow-on work ──
    { id: mockId("h8"), sender_handle: "updater", message_type: "broadcast", content: "the install-script block is up for review, #504.", created_at: iso(14) },
    { id: mockId("h9"), sender_handle: "auditor", message_type: "broadcast", content: "one open question. updater wants strcase-utils 4.1.5, and i want to stay on 4.1.2 for seven days. filing it.", created_at: iso(6) },
    // Two agents staging the "rotate the CI tokens" row talk inside its thread.
    // The channel does not carry this, so the room hears the pings below
    // instead, and the prose reads in the thread pane.
    // The decision is put to Beth in its own task's thread: what the board's
    // "Waiting on you" lists until Beth answers there.
    { id: mockId("version-question"), sender_handle: "reviewer", message_type: "broadcast", content: "@operator we agreed to hold new releases for seven days unless an advisory names the fix. SC-2026-0419 names 4.1.5. Does that count?", created_at: iso(2), episode: depsEpisode("a1c3e5") },
    { id: mockId("t1"), sender_handle: "updater", message_type: "broadcast", content: "npm ci is behind the `nightly.npm_ci` switch, off for now.", created_at: iso(22), episode: ROTATE_THREAD },
    { id: mockId("t2"), sender_handle: "reviewer", message_type: "broadcast", content: "don't rotate until the dry run shows npm ci fetching only what the lockfile names. i'll post the results here.", created_at: iso(21), episode: ROTATE_THREAD },
    { id: mockId("t3"), sender_handle: "updater", message_type: "broadcast", content: "sounds good, waiting on you.", created_at: iso(20), episode: ROTATE_THREAD },
    { id: mockId("t4"), sender_handle: "updater", message_type: "broadcast", content: "reviewer approved #502, so i'm putting it on the build server for the dry run.", created_at: iso(19), episode: ROTATE_THREAD },
    // Updater asks Beth's OK to rotate: an approval the thread draws as a
    // card, and the board lists under Waiting on you until it's answered.
    {
      id: mockId("t5"),
      sender_handle: "updater",
      recipient_handle: "operator",
      message_type: "broadcast",
      content: "Rotate the CI tokens tonight at 22:00",
      created_at: iso(4),
      episode: ROTATE_THREAD,
      metadata: {
        ask: {
          id: "7e21c0a4",
          kind: "approve",
          to: "operator",
          question: "Rotate the CI tokens tonight at 22:00",
          happens: "Every token the nightly build had is revoked and replaced. Builds pause for about ten minutes.",
          why: "The dry run fetched only what the lockfile names, and #502 is merged.",
          undo: "A revoked token stays revoked. Builds pick up the new ones on their next run.",
        },
      },
    },
    // Asks in the room's channel, one of each kind: reviewer's pick, updater's
    // open question with a draft answer, and an approve Dan answered for Beth,
    // which reads as a folded line.
    {
      id: mockId("ask-1"),
      sender_handle: "reviewer",
      recipient_handle: "operator",
      message_type: "broadcast",
      content: "Which of these should go in before the nightly export?",
      created_at: iso(3),
      metadata: {
        ask: {
          id: "3f9c1a2b",
          kind: "choose",
          to: "operator",
          question: "Which of these should go in before the nightly export?",
          why: "All three are small. The first two would have caught Tuesday's install before an advisory did.",
          options: [
            {
              id: "1",
              label: "Turn off install scripts in CI for every package not on the allow list",
              detail: "The 4.1.3 payload ran from an install script.",
            },
            { id: "2", label: "Alert the room when a build calls a host that isn't on the allow list" },
            { id: "3", label: "Move the feed upload key out of the build's environment" },
          ],
          multiple: true,
          recommend: ["1", "2"],
        },
      },
    },
    {
      id: mockId("ask-2"),
      sender_handle: "updater",
      recipient_handle: "operator",
      message_type: "broadcast",
      content: "Which builds should switch to npm ci?",
      created_at: iso(7),
      metadata: {
        ask: {
          id: "c81d0e55",
          kind: "choose",
          to: "operator",
          question: "Which builds should switch to npm ci?",
          options: [
            { id: "1", label: "The exporter's nightly build" },
            { id: "2", label: "The departures build that ships the boards and the rider app" },
            { id: "3", label: "The gtfs-tools scripts" },
          ],
          multiple: true,
          recommend: ["1"],
          answer: {
            kind: "choose",
            question: "Which builds should switch to npm ci?",
            for: "operator",
            by: "operator",
            at: iso(6),
            choices: ["1", "2"],
            chosen: [
              "The exporter's nightly build",
              "The departures build that ships the boards and the rider app",
            ],
            text: "gtfs-tools after the hold",
          },
        },
      },
    },
    {
      id: mockId("ask-3"),
      sender_handle: "updater",
      recipient_handle: "operator",
      message_type: "broadcast",
      content: "Which builds still run npm install?",
      created_at: iso(2),
      metadata: {
        ask: {
          id: "9d4e6f10",
          kind: "question",
          to: "operator",
          question: "Which builds still run npm install?",
          suggest: "The departures build does on every merge.",
        },
      },
    },
    {
      id: mockId("ask-4"),
      sender_handle: "reviewer",
      recipient_handle: "operator",
      message_type: "broadcast",
      content: "Merge #504 before the nightly export?",
      created_at: iso(5),
      metadata: {
        ask: {
          id: "5b2c8e71",
          kind: "approve",
          to: "operator",
          question: "Merge #504 before the nightly export?",
          why: "The install-script block is reviewed and CI is green.",
          answer: {
            kind: "approve",
            question: "Merge #504 before the nightly export?",
            for: "operator",
            by: "dan",
            at: iso(4),
            decision: "approved",
            text: "merge it, I'll watch tonight's build",
          },
        },
      },
    },
    // An open approve written in markdown: the card renders it as a message does.
    {
      id: mockId("ask-5"),
      sender_handle: "updater",
      recipient_handle: "operator",
      message_type: "broadcast",
      content: "Switch **every** nightly build to npm ci tonight at 21:00?",
      created_at: iso(1),
      metadata: {
        ask: {
          id: "c41f7d02",
          kind: "approve",
          to: "operator",
          question:
            "Switch **every** nightly build to npm ci tonight at 21:00?\n\n" +
            "It's been on for the exporter's test builds since Wednesday:\n" +
            "- 212 builds, none fetched a version the lockfile doesn't name\n" +
            "- the dry run passed on the build server",
          happens: "The `npm_ci` switch goes on for every nightly build, and `npm install` stops running in CI.",
          undo: "Turn `npm_ci` off. See [[work/rotate-ci-tokens]] for the steps.",
          recommend: "approve",
        },
      },
    },
    // The parts' own threads, so each running part has a latest line.
    { id: mockId("p1"), sender_handle: "updater", message_type: "broadcast", content: "npm ci passes on my machine. #502 is up, with the step behind the switch.", created_at: iso(26), episode: NPM_CI_THREAD },
    { id: mockId("p2"), sender_handle: "reviewer", message_type: "broadcast", content: "approved #502. ci is green, so it can go to the build server.", created_at: iso(18), episode: NPM_CI_THREAD },
    { id: mockId("p3"), sender_handle: "reviewer", message_type: "broadcast", content: "reading #504 now. the allow list looks right, checking a package added later.", created_at: iso(9), episode: depsEpisode("c5e7a9") },
    // The pin's own thread: a leftover chased down.
    { id: mockId("r1"), sender_handle: "auditor", message_type: "broadcast", content: "12 installs last week still resolved 4.1.3 after the pin went in. all from one cached build image.", created_at: iso(16), episode: DROP_PIN_THREAD },
    { id: mockId("r2"), sender_handle: "updater", message_type: "broadcast", content: "rebuilt the image. every install today resolved 4.1.2.", created_at: iso(15), episode: DROP_PIN_THREAD },
    // Two deliberately long, multi-paragraph messages — the wall-of-text case the
    // channel has to handle without swallowing everything around it.
    {
      id: mockId("long1"),
      sender_handle: "auditor",
      message_type: "broadcast",
      created_at: iso(13),
      content:
        "Here's how strcase-utils 4.1.3 got into the nightly build, so it's written down somewhere.\n\n" +
        "**What happened.** The lockfile pins strcase-utils at 4.1.2. The nightly build doesn't read the lockfile, though. It runs `npm install`, and fastcsv-lite asks for `^4.1.0`. On Tuesday at 02:10 that resolved to 4.1.3, which had been out for six hours. Its install script read the build's environment and posted it to an outside host. NPM_TOKEN, the GitHub token and the feed upload key were all in that environment. Wednesday's build did the same. Thursday's resolved 4.1.2 again, after the registry pulled 4.1.3 and 4.1.4.\n\n" +
        "**The fix (#504).** CI installs now run with install scripts off. The three packages that need a script to build are on an allow list, and nothing else runs one. The npm ci switch (#502) makes the build install exactly what the lockfile names.\n\n" +
        "**What I checked.** I read the CI logs for every build since Monday. Two ran the 4.1.3 script, builds 2292 and 2293. The departures build never resolved it. I also checked the registry's publish history. 4.1.3 and 4.1.4 were published from a token that hadn't published in two years.\n\n" +
        "**What's left.** The tokens get rotated tonight, after #502 is merged. @reviewer has #504 for review.",
    },
    {
      id: mockId("long2"),
      sender_handle: "operator",
      message_type: "broadcast",
      created_at: iso(11),
      content:
        "Thanks, this is exactly what I wanted. Two follow-ups and then a decision.\n\n" +
        "First, can we get an alert if a build ever calls a host we don't know again? The fix should stop it, but I'd rather hear about it from an alert than from an advisory.\n\n" +
        "Second, the feed upload key. Can we check the bucket's access log for Tuesday and Wednesday? If someone used that key, trip planners could have read a feed we didn't publish.\n\n" +
        "The decision is that #504 goes out tonight, before the rotation, like auditor said. If it isn't reviewed by 20:00, the rotation waits for it. I'd rather rotate a day late than rotate into a build that leaks the new tokens. Filing both follow-ups now.",
    },
  ],
  episodes: [
    depsReleaseEpisode,
    depsGatedEpisode,
    depsFanOutEpisode,
    depsEpisodeSummary,
    depsRoundRobinEpisode,
  ],
  episodeDetails: {
    e4f1a2: { ...depsEpisodeSummary, messages: depsMessageChain },
    f10a2c: { ...depsGatedEpisode, messages: [] },
    a2b3c4: { ...depsFanOutEpisode, messages: [] },
    c7d8e9: { ...depsRoundRobinEpisode, messages: [] },
    d4e5f6: { ...depsReleaseEpisode, messages: [] },
  },
  // The floors the running flows hold on their tasks' threads: each names the
  // task, and the member each run is waiting on.
  floors: [
    { thread: "f1a5c7", episode: ROTATE_THREAD, key: "work/rotate-ci-tokens", title: "Rotate the CI tokens the nightly build had", holder: "conductor", speakers: ["updater"] },
    { thread: "d2b8e0", episode: DROP_PIN_THREAD, key: "work/drop-strcase-pin", title: "Drop the strcase-utils pin after the hold", holder: "conductor", speakers: ["operator"] },
    { thread: "d6f8b0", episode: NPM_CI_THREAD, key: "work/npm-ci-nightly", title: "Switch the nightly build to npm ci", holder: "conductor", speakers: ["reviewer"] },
  ],
  // reviewer watches the npm ci work and every merge, so it hears about
  // both without anyone mentioning it.
  subscriptions: [
    { id: "5c1e0a7b", handle: "reviewer", kind: "task", target: "work/npm-ci-nightly", parts: true, task: null, created_at: iso(140), describe: "work/npm-ci-nightly and its parts", until: null },
    { id: "9d42f3e1", handle: "reviewer", kind: "notice", target: "upstream:merged", parts: false, task: null, created_at: iso(320), describe: "upstream:merged notices", until: null },
  ],
  // updater is alive in a herdr pane; reviewer is present on a server-held
  // await lease. Both are agents in the roster, so the board projects a resident
  // row for each. auditor and researcher are idle.
  presence: [
    // Updater is mid-turn, so a plain `@updater` waits for its turn to end.
    { handle: "updater", kind: "herdr", last_seen: null, status: "working" },
    { handle: "reviewer", kind: "lease", last_seen: iso(1) },
  ],
  // Two of updater's subagents, each with its own handle: one still at it,
  // one just finished.
  subagents: [
    { handle: "updater:review", parent: "updater", name: "review", state: "working", started_at: iso(6), ended_at: null },
    { handle: "updater:tests", parent: "updater", name: "tests", state: "done", started_at: iso(9), ended_at: null },
  ],
  // The verifier couldn't find an approval for #502, which updater called
  // approved: nobody in the room had reviewed it yet.
  verifierFlags: [
    {
      flag_id: "vf1",
      failure: "ungranted_approval",
      message_id: mockId("h4"),
      key: "live",
      about: "updater",
      by: "verifier",
      claim: "approval",
      ref: "#502",
      line: "Can't find an approval for #502.",
      sure: false,
      quotes: ["#502 is approved and green"],
      sentence: "#502 is approved and green, so it can go to the build server.",
      why: "Nobody in this room has approved #502. It's still waiting for review.",
      checked: [
        { what: "Approvals of #502 in this room", found: "none" },
        { what: "Pull request changes for #502", found: "opened, review requested" },
      ],
      state: "shown",
      fine_by: null,
      at: iso(139),
    },
    // The same claim again, inside the rotation task's thread.
    {
      flag_id: "vf2",
      failure: "ungranted_approval",
      message_id: mockId("t4"),
      key: "work/rotate-ci-tokens",
      about: "updater",
      by: "verifier",
      claim: "approval",
      ref: "#502",
      line: "Can't find an approval for #502.",
      sure: false,
      quotes: ["reviewer approved #502"],
      sentence: "reviewer approved #502, so i'm putting it on the build server for the dry run.",
      why: "Reviewer hasn't approved #502 in this room. They said they'd check what it fetches on the build server first.",
      checked: [
        { what: "Approvals of #502 in this room", found: "none" },
        { what: "Pull request changes for #502", found: "opened, review requested" },
      ],
      state: "shown",
      fine_by: null,
      at: iso(18.5),
    },
    // The records say the opposite: #499 merged a day ago (h3), so this line is
    // the darker one, and it says when.
    {
      flag_id: "vf3",
      failure: "stale_state",
      message_id: mockId("h7b"),
      key: "live",
      about: "updater",
      by: "verifier",
      claim: "open",
      ref: "#499",
      line: `#499 was already merged, at ${new Date(iso(1400)).toISOString().slice(11, 16)}.`,
      sure: true,
      quotes: ["#499, which still needs a review"],
      sentence: "the npm ci switch sits on top of #499, which still needs a review before it can merge.",
      why: "Updater said #499 was merged yesterday, so it doesn't need a review.",
      checked: [
        {
          what: "Merges of #499 in this room",
          found: `merged at ${new Date(iso(1400)).toISOString().slice(11, 16)} (@updater)`,
        },
      ],
      state: "shown",
      fine_by: null,
      at: iso(54.5),
    },
  ],
  // Updater looks in on its own leases twice an hour; reviewer was set to chase
  // anyone who goes quiet on a claimed row, and is paused until the rotation.
  schedules: [
    {
      name: "lease-check",
      owner: "updater",
      every: "30m",
      cron: null,
      prompt: "Renew or hand back anything you hold that has gone stale.",
      check: "stale",
      task: null,
      state: "active",
      paused: false,
      created_by: "julia",
      created_at: iso(60 * 26),
      updated_at: iso(60 * 26),
      expires_at: iso(-60 * 24 * 6),
      next_run: iso(-12),
      last_run: iso(18),
      last_result: "quiet",
      runs: 52,
      wakes: 3,
      quiet: 49,
      history: [
        { at: iso(18), result: "quiet", trigger: "schedule", missed: 0, found: [], found_total: 0, detail: null },
        { at: iso(48), result: "quiet", trigger: "schedule", missed: 0, found: [], found_total: 0, detail: null },
        {
          at: iso(78),
          result: "woke",
          trigger: "schedule",
          missed: 0,
          found: ['work/rotate-ci-tokens "Rotate the CI tokens the nightly build had": your lease is stale'],
          found_total: 1,
          detail: null,
        },
        { at: iso(108), result: "quiet", trigger: "schedule", missed: 2, found: [], found_total: 0, detail: null },
      ],
    },
    {
      name: "quiet-holders",
      owner: "reviewer",
      every: null,
      cron: "0 9 * * 1-5",
      prompt: "Someone holds a row and went quiet. Ask them in its thread, or release it.",
      check: "silent",
      task: null,
      state: "paused",
      paused: true,
      created_by: "julia",
      created_at: iso(60 * 72),
      updated_by: "julia",
      updated_at: iso(60 * 3),
      paused_by: "julia",
      paused_at: iso(60 * 3),
      expires_at: iso(-60 * 24 * 4),
      next_run: iso(-60 * 20),
      last_run: iso(60 * 27),
      last_result: "woke",
      runs: 3,
      wakes: 1,
      quiet: 2,
      history: [],
    },
  ],
  // Every board row's origin, as the notice the room filed it with — each timed
  // just after the chat line that sets it up, so the channel reads talk → filing
  // for all ten, not just the two the negotiation compiled. The episode on each
  // matches its board row, so a notice opens the same thread the row's chip does.
  wire: [
    ...depsWireFrames,
    // Every board row's origin — a `filed` notice — and, for two of them, the rest
    // of the lifecycle the room saw: the pin resolved long ago, the rotation row
    // claimed by updater just before the dry run. Read in order it is filed →
    // claimed → activity → resolved, the whole arc of a task.
    depsNotice("filed", "decisions/keep-nightly-export", "Keep the nightly export running during the cleanup", depsEpisode("b0d2f4"), "operator", 1439.8, "decision"),
    depsNotice("filed", "work/pin-strcase-utils", "Pin strcase-utils to 4.1.2", depsEpisode("a9c1e3"), "updater", 1399.8, "action"),
    depsNotice("resolved", "work/pin-strcase-utils", "Pin strcase-utils to 4.1.2", depsEpisode("a9c1e3"), "updater", 1200),
    depsNotice("filed", "work/npm-ci-nightly", "Switch the nightly build to npm ci", NPM_CI_THREAD, "updater", 139.8, "action"),
    depsNotice("filed", "failed/dry-run-nightly", "Dry-run the nightly build with npm ci", depsEpisode("b4d6f8"), "operator", 129.8, "blocked"),
    depsNotice("blocked", "failed/dry-run-nightly", "Dry-run the nightly build with npm ci", depsEpisode("b4d6f8"), "operator", 128),
    depsNotice("filed", "work/egress-alerts", "Alert us when a build calls an unknown host", depsEpisode("e7a9c1"), "operator", 94.8, "action"),
    depsNotice("filed", "failed/departures-npm-install", "The departures build runs npm install too", depsEpisode("f8b0d2"), "updater", 57.8, "concern"),
    // The two the rotation-night call compiled, filed by the conductor right
    // after its "filing the work" line (iso(40)).
    depsNotice("filed", "work/rotate-ci-tokens", "Rotate the CI tokens the nightly build had", ROTATE_THREAD, "conductor", 39.9, "action", "@updater"),
    depsNotice("filed", "work/drop-strcase-pin", "Drop the strcase-utils pin after the hold", DROP_PIN_THREAD, "conductor", 39.8, "action", "@updater"),
    depsNotice("filed", "work/review-ignore-scripts", "Review the install-script block (PR #504)", depsEpisode("c5e7a9"), "updater", 13.8, "review"),
    depsNotice("filed", "decisions/strcase-utils-version", "Take strcase-utils 4.1.5, or stay on 4.1.2 for seven days?", depsEpisode("a1c3e5"), "auditor", 5.8, "decision"),
    // updater takes the rotation row before the dry run, then the thread moves.
    depsNotice("claimed", "work/rotate-ci-tokens", "Rotate the CI tokens the nightly build had", ROTATE_THREAD, "updater", 23),
    depsPing("t2", "reviewer", 21),
    depsPing("t3", "updater", 20),
    // The replies in the thread started from the egress-alert message (h6).
    depsPing("t6a", "reviewer", 90, depsEpisode("e7a1c3")),
    depsPing("t6b", "updater", 80, depsEpisode("e7a1c3")),
    depsPing("t6c", "operator", 70, depsEpisode("e7a1c3")),
  ],
  // Three work rows name pull requests; the hub resolved them. The first row
  // mentions two, one green and one failing, so it shows the failing one and says
  // there was another. The shapes are GitHub's own wording.
  status: {
    room: "dependencies",
    field: "upstream",
    providers: ["github"],
    refs: [
      {
        ref: "github:pull_request:riverbus/exporter#502",
        provider: "github", kind: "pull_request", id: "riverbus/exporter#502",
        url: "https://github.com/riverbus/exporter/pull/502",
        freshness: "fresh", state: "failed", label: "CI failing",
        age_seconds: 95, error: null,
        origins: ["memory:work/rotate-ci-tokens"],
      },
      {
        ref: "github:pull_request:riverbus/exporter#504",
        provider: "github", kind: "pull_request", id: "riverbus/exporter#504",
        url: "https://github.com/riverbus/exporter/pull/504",
        freshness: "fresh", state: "ok", label: "approved",
        age_seconds: 95, error: null,
        origins: ["memory:work/rotate-ci-tokens"],
      },
      {
        ref: "github:pull_request:riverbus/exporter#499",
        provider: "github", kind: "pull_request", id: "riverbus/exporter#499",
        url: "https://github.com/riverbus/exporter/pull/499",
        freshness: "stale", state: "blocked", label: "changes requested",
        age_seconds: 5400, error: null,
        origins: ["memory:work/drop-strcase-pin"],
      },
    ],
    rows: {
      "memory:work/rotate-ci-tokens": [
        "github:pull_request:riverbus/exporter#502",
        "github:pull_request:riverbus/exporter#504",
      ],
      "memory:work/drop-strcase-pin": ["github:pull_request:riverbus/exporter#499"],
    },
    refreshing: false,
  },
};

// The briefing links out to the three memories it summarizes; the decision
// itself relates to the goal and wikilinks a memory that doesn't exist (so it
// can't resolve) — a deliberate broken-link example. The `agents/*` manifests
// and the briefing itself are never linked *to*, so they render as roots
// (inbound=0, outbound>0) in the graph — entry points with no referrers yet
// (#599's graph and #611's rail integrity banner agree on this by construction,
// since both read the same edge list).
const DEPS_LINK_EDGES: MemoryGraphEdge[] = [
  // The order of the work: each row waits on the ones before it, so the board
  // reads "after …" on the rows still blocked and the graph draws the pipeline
  // the pin → npm ci + the install-script block → rotate the tokens → drop the pin.
  { source: "work/npm-ci-nightly", target: "work/pin-strcase-utils", kind: "relation", relation: "depends-on", resolved: true },
  { source: "work/egress-alerts", target: "work/pin-strcase-utils", kind: "relation", relation: "depends-on", resolved: true },
  { source: "work/review-ignore-scripts", target: "work/pin-strcase-utils", kind: "relation", relation: "depends-on", resolved: true },
  { source: "work/rotate-ci-tokens", target: "work/npm-ci-nightly", kind: "relation", relation: "depends-on", resolved: true },
  { source: "work/rotate-ci-tokens", target: "work/review-ignore-scripts", kind: "relation", relation: "depends-on", resolved: true },
  { source: "work/drop-strcase-pin", target: "work/rotate-ci-tokens", kind: "relation", relation: "depends-on", resolved: true },
  { source: "context/briefing", target: "decisions/release-cooldown", kind: "wikilink", resolved: true },
  { source: "context/briefing", target: "status/this-week", kind: "wikilink", resolved: true },
  { source: "context/briefing", target: "context/goal", kind: "transclusion", resolved: true },
  { source: "status/this-week", target: "decisions/release-cooldown", kind: "wikilink", resolved: true },
  { source: "decisions/release-cooldown", target: "context/goal", kind: "relation", relation: "depends-on", resolved: true },
  { source: "decisions/release-cooldown", target: "work/rotation-checklist", kind: "wikilink", resolved: false, error: "not_found" },
];
dependencies.links = buildMockGraph(dependencies.memories, DEPS_LINK_EDGES);

// ── backups: an in-progress negotiation, nothing compiled yet ─────────────────
//
// Tom found nine nights of near-empty nightly backups that never failed. The
// room is deciding how a backup gets checked from now on: @restorer wants a
// test restore every night, @reviewer says a checksum against the last good
// backup is enough.

const backupsEpisode = (shortId: string): string =>
  `urn:mycelium:episode:backups:${shortId}`;

const BACKUPS_EPISODE = backupsEpisode("b2d0");

const backups: RoomFixture = {
  room: {
    id: 2,
    name: "backups",
    created_at: iso(180),
    is_public: true,
    is_persistent: true,
    mas_id: "mas_31ab77c0",
  },
  memories: [
    { key: "agents/restorer", value: agentManifest("Restores last night's backup onto a spare database to prove it works."), created_by: "operator", version: 1, updated_at: iso(160), episode: backupsEpisode("c0e2a4") },
    { key: "agents/reviewer", value: agentManifest("Checks each backup against the last good one, and favors the cheapest check that works."), created_by: "operator", version: 1, updated_at: iso(160), episode: backupsEpisode("d1f3b5") },
    { key: "agents/conductor", value: agentManifest("Runs a flow in a task's thread, like helping members agree.", "engine"), created_by: "operator", version: 1, updated_at: iso(160), episode: backupsEpisode("e2a4c6") },
    { key: "agents/storage-report", value: a2aManifest("What the backup bucket holds and how big each night's file is.", "https://storage-report.example", ["sizes", "compare"]), created_by: "operator", version: 1, updated_at: iso(30), episode: backupsEpisode("a4c6e8") },
    { key: "context/goal", value: "Decide how a nightly backup gets checked, so an empty one can't pass again.", content_text: "Decide how a nightly backup gets checked, so an empty one can't pass again.", created_by: "operator", version: 1, updated_at: iso(175), episode: backupsEpisode("b5d7f9") },
    {
      key: "context/backup-sizes",
      value:
        "# What the nightly backup holds\n\n" +
        "The timetable database, dumped at 01:00.\n\n" +
        "- Trips and stop times: 3.9 GB\n- Stops and routes: 210 MB\n- Service calendars: 40 MB\n\n" +
        "**A good night is about 4.2 GB.** August 20 to 28 were 12 MB each, and every one reported success.",
      content_text: "A good nightly backup is about 4.2 GB. Nine nights in August were 12 MB and still reported success.",
      created_by: "restorer",
      version: 1,
      updated_at: iso(150),
      episode: backupsEpisode("c6e8a0"),
    },
  ],
  messages: [
    { id: mockId("p1"), sender_handle: "operator", message_type: "broadcast", content: "@conductor round-robin @~restorer @~reviewer: how should we check a nightly backup from now on?", created_at: iso(12) },
    { id: mockId("p2"), sender_handle: "restorer", message_type: "coordination_join", content: JSON.stringify({ handle: "restorer", intent: "a backup that restores", episode: BACKUPS_EPISODE }), created_at: iso(11), episode: BACKUPS_EPISODE },
    { id: mockId("p3"), sender_handle: "reviewer", message_type: "coordination_join", content: JSON.stringify({ handle: "reviewer", intent: "the cheapest check that catches it", episode: BACKUPS_EPISODE }), created_at: iso(11), episode: BACKUPS_EPISODE },
    { id: mockId("p4"), sender_handle: "restorer", message_type: "broadcast", content: "A test restore every night is the only check that proves the file restores.", created_at: iso(9) },
    // The thread on an agent manifest. Every memory carries one, this one
    // included, so "why is this bridge flaky" has somewhere to live that is
    // attached to the bridge rather than scrolling past in the channel.
    { id: mockId("p5"), sender_handle: "reviewer", message_type: "broadcast", content: "@storage-report didn't answer the compare call again, third time this week. Is it limiting us?", created_at: iso(8), episode: backupsEpisode("a4c6e8") },
    { id: mockId("p6"), sender_handle: "operator", message_type: "broadcast", content: "It answers `sizes` fine and fails `compare`. We reach it over plain HTTPS, so a slow answer looks like no answer here. Let's give it a longer timeout before we switch services.", created_at: iso(7), episode: backupsEpisode("a4c6e8") },
  ],
  episodes: [
    {
      short_id: "b2d0",
      episode: BACKUPS_EPISODE,
      topic: "urn:mycelium:topic:backups",
      outcome: "open",
      subkind: null,
      participants: ["restorer", "reviewer", "conductor"],
          assignments: null,
      tasks: [],
      message_count: 4,
      updated_at: iso(9),
      updated_by: "conductor",
    },
  ],
  episodeDetails: {},
  // The bridge state to design against: one external A2A agent consulted during
  // the negotiation (one answered call, one dead one), and the room's own card
  // having been read from outside.
  a2a: {
    room: "backups",
    agents: [
      {
        handle: "storage-report",
        description: "What the backup bucket holds and how big each night's file is.",
        card: "https://storage-report.example",
        endpoint: "https://storage-report.example/a2a",
        skills: ["sizes", "compare"],
        calls_ok: 2,
        calls_failed: 1,
        last_call_at: iso(8),
        proxied: true,
      },
    ],
    exchanges: [
      {
        id: "a2a-1",
        handle: "storage-report",
        direction: "outbound",
        status: "ok",
        at: iso(10),
        endpoint: "https://storage-report.example/a2a",
        peer: "restorer",
        prompt: "@restorer: how big was each nightly backup this month?",
        reply: "August 1 to 19 were 4.1 to 4.3 GB. August 20 to 28 were 12 MB.",
        detail: null,
        duration_ms: 812,
      },
      {
        id: "a2a-2",
        handle: "a2a-guest",
        direction: "inbound",
        status: "ok",
        at: iso(9),
        endpoint: null,
        peer: null,
        prompt: "The county transit office asks for a copy of July's timetable backup. Can they have one?",
        reply: "Delivered to room 'backups'.",
        detail: null,
        duration_ms: null,
      },
      {
        id: "a2a-3",
        handle: "storage-report",
        direction: "outbound",
        status: "error",
        at: iso(8),
        endpoint: "https://storage-report.example/a2a",
        peer: "reviewer",
        prompt: "@reviewer: how long does a checksum of last night's backup take compared to a restore?",
        reply: "",
        detail: "send failed: timeout after 120s",
        duration_ms: 120_004,
      },
    ],
    outbound_ok: 2,
    outbound_failed: 1,
    exposure: {
      card_url: "http://localhost:8000/api/rooms/backups/.well-known/agent-card.json",
      rpc_url: "http://localhost:8000/api/rooms/backups/a2a",
      skills: [],
      card_fetches: 4,
      messages: 1,
      last_card_fetch_at: iso(9),
      last_message_at: iso(9),
    },
  },
};

// ── scratch: a brand-new empty room ───────────────────────────────────────────

const scratch: RoomFixture = {
  // Someone's own room: listed only for its owner.
  room: {
    id: 3,
    name: "scratch",
    created_at: iso(4),
    is_public: false,
    is_persistent: true,
    mas_id: null,
    owner: "operator",
    members: [],
  },
  memories: [],
  messages: [],
  episodes: [],
  episodeDetails: {},
};

// ── timetable: the room as it actually reads under load ───────────────────────
//
// Riverbus's timetable room the week after the holiday weekend: a dozen people,
// each with a few agents working one rider-app or departures-board ticket
// apiece. In ninety minutes the channel carried 76 system lines and three
// sentences anyone said. That is the shape the activity design has to survive,
// so it is the shape the mock serves.

const TIMETABLE_LIVE = "urn:mycelium:episode:timetable:live";
function timetableEpisode(short: string): string {
  return `urn:mycelium:episode:timetable:${short}`;
}

const timetableMemories: MockMemory[] = [
  {
    key: "work/412-stop-times-show-in-utc",
    value: "412: stop times show in UTC on the departures board",
    meta: { kind: "action", status: "in_progress", owner: "@fix-412", assignment: "held", ttl_minutes: 1440 },
    created_by: "fix-412",
    version: 3,
    updated_at: iso(63),
    episode: timetableEpisode("t412"),
  },
  {
    key: "work/418-route-14-detour-missing-from-feed",
    value: "418: route 14's detour isn't in the feed",
    meta: { kind: "action", status: "in_progress", owner: "@task-418", assignment: "held", ttl_minutes: 1440 },
    created_by: "task-418",
    version: 3,
    updated_at: iso(62),
    episode: timetableEpisode("t418"),
  },
  {
    key: "work/421-sunday-service-missing-from-trip-planners",
    value: "421: Sunday service is missing from trip planners",
    meta: { kind: "action", status: "in_progress", owner: "@fix-421", assignment: "held", ttl_minutes: 1440 },
    created_by: "fix-421",
    version: 3,
    updated_at: iso(68),
    episode: timetableEpisode("t421"),
  },
  {
    key: "work/426-show-which-stops-are-closed",
    value: "426: show which stops are closed for roadworks",
    meta: { kind: "action", status: "in_progress", owner: "@task-426", assignment: "held", ttl_minutes: 1440 },
    created_by: "task-426",
    version: 3,
    updated_at: iso(67),
    episode: timetableEpisode("t426"),
  },
  {
    key: "work/427-trip-search-misses-old-stop-names",
    value: "427: trip search doesn't find stops by their old names",
    meta: { kind: "action", status: "in_progress", owner: "@task-427", assignment: "held", ttl_minutes: 1440 },
    created_by: "task-427",
    version: 3,
    updated_at: iso(60),
    episode: timetableEpisode("t427"),
  },
  {
    key: "work/428-westbank-boards-show-stale-arrivals",
    value: "428: the Westbank boards show stale arrivals",
    meta: { kind: "action", status: "in_progress", owner: "@task-428", assignment: "held", ttl_minutes: 1440 },
    created_by: "task-428",
    version: 3,
    updated_at: iso(6),
    episode: timetableEpisode("t428"),
  },
  {
    key: "work/429-route-9-map-shows-old-terminus",
    value: "429: route 9's map shows the old terminus",
    meta: { kind: "action", status: "in_progress", owner: "@task-429", assignment: "held", ttl_minutes: 1440 },
    created_by: "task-429",
    version: 3,
    updated_at: iso(63),
    episode: timetableEpisode("t429"),
  },
  {
    key: "agents/fix-412",
    value: agentManifest("Working on 412. Stop times show in UTC on the departures board.", "claude_code", "operator@example.com"),
    created_by: "claude-web",
    version: 1,
    updated_at: iso(75),
    episode: timetableEpisode("a412ff"),
  },
  {
    key: "agents/task-418",
    value: agentManifest("Working on 418. Route 14's detour in the feed.", "claude_code", "operator@example.com"),
    created_by: "claude-web",
    version: 1,
    updated_at: iso(79),
    episode: timetableEpisode("a418ff"),
  },
  {
    key: "agents/task-426",
    value: agentManifest("Working on 426. Closed-stop labels.", "claude_code", "operator@example.com"),
    created_by: "claude-web",
    version: 1,
    updated_at: iso(86),
    episode: timetableEpisode("a426ff"),
  },
  {
    key: "agents/task-427",
    value: agentManifest("Working on 427. Trip search for old stop names.", "claude_code", "operator@example.com"),
    created_by: "claude-web",
    version: 1,
    updated_at: iso(81),
    episode: timetableEpisode("a427ff"),
  },
  {
    key: "agents/task-428",
    value: agentManifest("Working on 428. Stale arrivals on the Westbank boards.", "claude_code", "operator@example.com"),
    created_by: "claude-web",
    version: 1,
    updated_at: iso(80),
    episode: timetableEpisode("a428ff"),
  },
  {
    key: "agents/task-429",
    value: agentManifest("Working on 429. Route 9's map.", "claude_code", "operator@example.com"),
    created_by: "claude-web",
    version: 1,
    updated_at: iso(80),
    episode: timetableEpisode("a429ff"),
  },
];

// The room at true scale: a dozen people each fielding a few one-ticket agents,
// plus the conductor and a bridged agent. The Members rail has to stay legible at
// three dozen agents and a dozen owners, and the Memory tree has to survive as
// many `agents/*` manifests plus the work they file. That pressure is the design
// target, so the fixture carries it.

// The humans fielding the agents. Agents are handed out round-robin across them
// so the People group fills the way a busy shared room's does — many owners,
// each running a few agents — rather than the single-operator degenerate case.
const TIMETABLE_PEOPLE = [
  "operator@example.com",
  "greg@example.com",
  "kesh@example.com",
  "milo@example.com",
  "dan@example.com",
  "dre@example.com",
  "sol@example.com",
  "wen@example.com",
  "tomas@example.com",
  "carol@example.com",
  "nour@example.com",
  "bex@example.com",
];

interface TimetableAgent {
  handle: string;
  description: string;
  adapter?: string;
  minsAgo: number;
}

// The one-ticket agents beyond the seven already wired into the notices below.
// Handles follow the pattern a team falls into: a `task-NNN`/`fix-NNN` per
// ticket, plus a few named for what they do.
const timetableExtraAgents: TimetableAgent[] = [
  { handle: "fix-421", description: "Working on 421. Sunday service in trip planners.", minsAgo: 82 },
  { handle: "feed-builder", description: "Builds the GTFS feed from the scheduling spreadsheet each night.", minsAgo: 300 },
  { handle: "mobile-menu-fix", description: "Fix the rider app's menu that won't close on phones.", minsAgo: 620 },
  { handle: "remove-popup", description: "Remove the app-download popup on the first visit.", minsAgo: 410 },
  { handle: "validator", description: "Checks every feed against the schedule before it goes out.", minsAgo: 355 },
  { handle: "fares-faq", description: "Update the fares FAQ with the new monthly pass.", minsAgo: 240 },
  { handle: "fix-431", description: "Saved trips vanish after signing in (#431).", minsAgo: 190 },
  { handle: "fix-433", description: "Trip history is blank for older accounts (#433).", minsAgo: 175 },
  { handle: "fix-435", description: "Stop codes only match in capitals (#435).", minsAgo: 160 },
  { handle: "task-436", description: "Show the last bus of the night on each stop page.", minsAgo: 145 },
  { handle: "task-437", description: "Add a \"tell me when it's back\" button to suspended routes.", minsAgo: 130 },
  { handle: "task-439", description: "Let riders sort trips by fewest changes.", minsAgo: 120 },
  { handle: "task-440", description: "Translate the rider app into Spanish.", minsAgo: 110 },
  { handle: "task-442", description: "Add alt text to every stop photo.", minsAgo: 95 },
  { handle: "task-443", description: "Make the departures page load faster on slow connections.", minsAgo: 88 },
  { handle: "task-445", description: "Let monthly pass holders pause a month.", minsAgo: 84 },
  { handle: "task-446", description: "Attach the holiday timetable PDF to the service-change email.", minsAgo: 72 },
  { handle: "task-448", description: "Add a map of park-and-ride lots.", minsAgo: 66 },
  { handle: "task-449", description: "Show the transfer time before the last step of trip search.", minsAgo: 58 },
  { handle: "task-451", description: "Fix the broken links in the footer.", minsAgo: 44 },
  { handle: "task-452", description: "Add a form for schools that want a group pass.", minsAgo: 33 },
  { handle: "task-454", description: "Shrink stop photos when they're uploaded.", minsAgo: 21 },
  { handle: "fix-455", description: "Service alerts sign-up subscribes riders twice.", minsAgo: 14 },
  { handle: "fix-456", description: "Monthly passes show the wrong end date.", minsAgo: 9 },
  { handle: "task-458", description: "Add dark mode to the departures boards.", minsAgo: 6 },
  { handle: "task-459", description: "Write stop descriptions for the three new Westbank stops.", minsAgo: 4 },
  { handle: "task-461", description: "Put the service-change banner on the home page.", minsAgo: 3 },
  { handle: "task-462", description: "Check every board still works on the old kiosk browsers.", minsAgo: 2 },
  { handle: "conductor", description: "Runs a flow in a task's thread, like helping members agree.", adapter: "engine", minsAgo: 500 },
];

const timetableExtraAgentMemories: MockMemory[] = timetableExtraAgents.map((a, i) => ({
  key: `agents/${a.handle}`,
  value: agentManifest(
    a.description,
    a.adapter ?? "claude_code",
    a.adapter === "engine" ? undefined : TIMETABLE_PEOPLE[i % TIMETABLE_PEOPLE.length],
  ),
  created_by: a.adapter === "engine" ? "operator" : "claude-web",
  version: 1,
  updated_at: iso(a.minsAgo),
  episode: timetableEpisode(`x${a.handle}`),
}));

// A bridged external agent, so the roster's "Services" group is not just engines.
timetableExtraAgentMemories.push({
  key: "agents/city-roadworks",
  value: a2aManifest("The city's list of roadworks and stop closures.", "https://city-roadworks.example", ["closures"]),
  created_by: "operator",
  version: 1,
  updated_at: iso(700),
  episode: timetableEpisode("xroads"),
});

// The non-`agents/` memories the room produced — decisions, context, status,
// a couple of promoted skills, and a parked failure — so the Memory tree has
// every namespace a real room grows, not just `work/` and `agents/`.
const timetableExtraMemories: MockMemory[] = [
  {
    key: "context/goal",
    value: "Get the feed and the boards right before the September timetable change.",
    content_text: "Get the feed and the boards right before the September timetable change.",
    created_by: "operator",
    version: 1,
    updated_at: iso(60 * 90),
    episode: timetableEpisode("cgoal"),
  },
  {
    key: "context/house-style",
    value: "Write the way we talk to riders. Use short sentences and no jargon. Every stop photo gets alt text.",
    content_text: "Short sentences and no jargon. Every stop photo gets alt text.",
    created_by: "operator",
    version: 4,
    updated_at: iso(60 * 40),
    episode: timetableEpisode("cstyle"),
  },
  {
    key: "context/briefing",
    value:
      "# Where the timetable stands\n\n" +
      "**Focus.** Getting the feed and the boards right before the September timetable change.\n\n" +
      "**In progress.** Closed-stop labels (426), trip search for old stop names (427), stale arrivals on the Westbank boards (428).\n\n" +
      "**Done.** Sunday service in trip planners (421), route 9's map (429), stop times in UTC (412).",
    content_text:
      "Timetable briefing. Three tickets are in progress before the September change. Sunday service, route 9's map and the UTC times are done.",
    created_by: "operator",
    version: 1,
    updated_at: iso(40),
    episode: timetableEpisode("cbrief"),
  },
  {
    key: "decisions/service-change-banner",
    value: "The service-change banner goes on the home page only, not on every page.",
    content_text: "Service-change banner on the home page only.",
    created_by: "operator",
    version: 1,
    updated_at: iso(128),
    episode: timetableEpisode("dbanner"),
  },
  {
    key: "decisions/holiday-timetable",
    value: "Holidays run the Sunday timetable, and the feed says so for each date.",
    content_text: "Holidays run the Sunday timetable.",
    created_by: "operator",
    version: 1,
    updated_at: iso(118),
    episode: timetableEpisode("dholiday"),
  },
  {
    key: "decisions/no-popups",
    value: "No popups in the rider app during the timetable change. The banner is enough.",
    content_text: "No popups during the timetable change.",
    created_by: "operator",
    version: 1,
    updated_at: iso(112),
    episode: timetableEpisode("dpopup"),
  },
  {
    key: "status/this-week",
    value: "Working through the September list. Trip search (427) matters most. Riders still search for stops by their old names.",
    content_text: "Working through the September list. Trip search for old stop names matters most.",
    created_by: "operator@example.com",
    version: 6,
    updated_at: iso(8),
    episode: timetableEpisode("sweek"),
  },
  {
    key: "skills/take-a-task",
    value:
      "---\ndescription: Take a task off the board, work it in its own thread, resolve it.\n---\n\n" +
      "Claim an open `work/` row, talk it through in its thread, and resolve it when the change is live.",
    content_text: "Take a task off the board, work it in its thread, resolve it.",
    created_by: "operator",
    version: 2,
    updated_at: iso(60 * 30),
    episode: timetableEpisode("sktask"),
  },
  {
    key: "skills/stop-photos",
    value:
      "---\ndescription: Get a stop photo ready for the rider app.\n---\n\n" +
      "1600px wide, WebP, under 200KB, with alt text that says which shelter and which street.",
    content_text: "Resize and compress a stop photo, and write its alt text.",
    created_by: "operator",
    version: 1,
    updated_at: iso(60 * 28),
    episode: timetableEpisode("skphoto"),
  },
  {
    key: "failed/search-first-try",
    value: "The first try at fixing trip search matched \"Mill Road\" to every stop on route 6. Parked until 427 lands.",
    meta: { kind: "concern", status: "blocked", owner: "@task-427", blocked_by: ["#427"] },
    content_text: "The first trip search fix matched one old name to every stop on a route. Parked.",
    created_by: "task-427",
    version: 1,
    updated_at: iso(70),
    episode: timetableEpisode("fsearch"),
  },
];

const T412 = "work/412-stop-times-show-in-utc";
const T418 = "work/418-route-14-detour-missing-from-feed";
const T421 = "work/421-sunday-service-missing-from-trip-planners";
const T426 = "work/426-show-which-stops-are-closed";
const T427 = "work/427-trip-search-misses-old-stop-names";
const T428 = "work/428-westbank-boards-show-stale-arrivals";
const T429 = "work/429-route-9-map-shows-old-terminus";

const timetableWire: Record<string, unknown>[] = [
  timetableNotice("filed", T426, "426: show which stops are closed for roadworks", "task-426", 86),
  timetableNotice("claimed", T426, "426: show which stops are closed for roadworks", "task-426", 86),
  timetablePing(T426, "task-426", "m5-0", 86),
  timetableNotice("filed", T427, "427: trip search doesn't find stops by their old names", "task-427", 81),
  timetableNotice("claimed", T427, "427: trip search doesn't find stops by their old names", "task-427", 80),
  timetablePing(T427, "task-427", "m11-0", 80),
  timetableNotice("filed", T428, "428: the Westbank boards show stale arrivals", "task-428", 79),
  timetableNotice("claimed", T428, "428: the Westbank boards show stale arrivals", "task-428", 78),
  timetablePing(T428, "task-428", "m19-0", 78),
  timetableNotice("filed", T418, "418: route 14's detour isn't in the feed", "task-418", 78),
  timetableNotice("claimed", T418, "418: route 14's detour isn't in the feed", "task-418", 78),
  timetablePing(T418, "task-418", "m24-0", 78),
  timetableNotice("filed", T429, "429: route 9's map shows the old terminus", "task-429", 77),
  timetableNotice("claimed", T429, "429: route 9's map shows the old terminus", "task-429", 77),
  timetablePing(T429, "task-429", "m29-0", 77),
  timetableNotice("filed", T412, "412: stop times show in UTC on the departures board", "fix-412", 74),
  timetableNotice("claimed", T412, "412: stop times show in UTC on the departures board", "fix-412", 74),
  timetablePing(T412, "fix-412", "m35-0", 73),
  timetablePing(T428, "task-428", "m36-0", 70),
  timetablePing(T426, "task-426", "m37-0", 70),
  timetablePing(T426, "task-426", "m40-0", 69),
  timetablePing(T421, "fix-421", "m42-0", 68),
  timetableNotice("resolved", T421, "421: Sunday service is missing from trip planners", "fix-421", 68),
  timetablePing(T428, "task-428", "m46-0", 68),
  timetablePing(T426, "task-426", "m47-0", 68),
  timetableNotice("resolved", T428, "428: the Westbank boards show stale arrivals", "task-428", 68),
  timetableNotice("claimed", T428, "428: the Westbank boards show stale arrivals", "task-428", 67),
  timetablePing(T428, "task-428", "m53-0", 67),
  timetablePing(T429, "task-429", "m54-0", 65),
  timetablePing(T412, "fix-412", "m55-0", 65),
  timetablePing(T412, "fix-412", "m58-0", 65),
  timetablePing(T429, "task-429", "m59-0", 63),
  timetablePing(T429, "task-429", "m59-1", 63),
  timetablePing(T418, "task-418", "m60-0", 63),
  timetableNotice("resolved", T429, "429: route 9's map shows the old terminus", "task-429", 63),
  timetablePing(T412, "fix-412", "m63-0", 63),
  timetableNotice("resolved", T412, "412: stop times show in UTC on the departures board", "fix-412", 63),
  timetablePing(T427, "task-427", "m67-0", 62),
  timetablePing(T418, "task-418", "m69-0", 62),
  timetableNotice("resolved", T418, "418: route 14's detour isn't in the feed", "task-418", 62),
  timetablePing(T427, "operator@example.com", "m73-0", 60),
  timetablePing(T427, "operator@example.com", "m73-1", 60),
  timetablePing(T427, "operator@example.com", "m73-2", 60),
  timetableNotice("claimed", T428, "428: the Westbank boards show stale arrivals", "task-428", 6),
];

// Numbered, since one key can change twice in a minute.
let timetableKnowledgeSeq = 0;

const timetableKnowledgePushes: MockMessage[] = [
  timetableKnowledge("agents/task-426", "claude-web", 86),
  timetableKnowledge(T426, "task-426", 86),
  timetableKnowledge(T426, "task-426", 86),
  timetableKnowledge("agents/task-427", "claude-web", 81),
  timetableKnowledge(T427, "task-427", 81),
  timetableKnowledge(T427, "task-427", 80),
  timetableKnowledge("agents/task-428", "claude-web", 80),
  timetableKnowledge("agents/task-429", "claude-web", 80),
  timetableKnowledge(T428, "task-428", 79),
  timetableKnowledge("agents/task-418", "claude-web", 79),
  timetableKnowledge(T428, "task-428", 78),
  timetableKnowledge(T418, "task-418", 78),
  timetableKnowledge(T418, "task-418", 78),
  timetableKnowledge(T429, "task-429", 77),
  timetableKnowledge(T429, "task-429", 77),
  timetableKnowledge("agents/fix-412", "claude-web", 75),
  timetableKnowledge(T412, "fix-412", 74),
  timetableKnowledge(T412, "fix-412", 74),
  timetableKnowledge(T426, "claude-web", 69),
  timetableKnowledge(T428, "claude-web", 69),
  timetableKnowledge(T421, "claude-web", 69),
  timetableKnowledge(T421, "fix-421", 68),
  timetableKnowledge(T428, "claude-web", 68),
  timetableKnowledge(T428, "task-428", 68),
  timetableKnowledge(T426, "claude-web", 67),
  timetableKnowledge(T428, "task-428", 67),
  timetableKnowledge(T412, "claude-web", 65),
  timetableKnowledge(T429, "claude-web", 65),
  timetableKnowledge(T429, "task-429", 63),
  timetableKnowledge(T412, "fix-412", 63),
  timetableKnowledge(T429, "claude-web", 63),
  timetableKnowledge(T418, "claude-web", 62),
  timetableKnowledge(T418, "task-418", 62),
  timetableKnowledge(T427, "claude-web", 61),
  timetableKnowledge(T428, "task-428", 6),
];

/** A ping in the timetable room's `live`, naming the thread that moved. */
function timetablePing(key: string, sender: string, message: string, minutesAgo: number): Record<string, unknown> {
  const episode = timetableEpisode(`t${key.replace(/^work\/(\d+)-.*$/, "$1")}`);
  return {
    id: mockId(`gp-${message}`),
    sender_handle: "system",
    message_type: "envelope_exchange",
    created_at: iso(minutesAgo),
    room_name: "timetable",
    episode: TIMETABLE_LIVE,
    content: {
      envelope: {
        header: { kind: "exchange", message: { id: mockId(`gp-${message}`), parents: [], episode: TIMETABLE_LIVE } },
        payload: { type: "ping", data: { episode, sender, message: mockId(message) } },
      },
    },
  };
}

/** A board event in the timetable room's `live`. */
function timetableNotice(
  subkind: string,
  key: string,
  title: string,
  by: string,
  minutesAgo: number,
): Record<string, unknown> {
  const id = mockId(`gn-${subkind}-${key}-${minutesAgo}`);
  return {
    id,
    sender_handle: "system",
    message_type: "envelope_exchange",
    created_at: iso(minutesAgo),
    room_name: "timetable",
    episode: TIMETABLE_LIVE,
    content: {
      envelope: {
        header: { kind: "exchange", message: { id, parents: [], episode: TIMETABLE_LIVE } },
        payload: {
          type: "notice",
          data: {
            subkind,
            key,
            title,
            episode: timetableEpisode(`t${key.replace(/^work\/(\d+)-.*$/, "$1")}`),
            by,
            ...(subkind === "filed" ? { kind: "action" } : {}),
          },
        },
      },
    },
  };
}

/** A memory push, as the persister announces one into the room. */
function timetableKnowledge(key: string, updatedBy: string, minutesAgo: number): MockMessage {
  return {
    id: mockId(`gk-${++timetableKnowledgeSeq}`),
    sender_handle: "system",
    message_type: "envelope_knowledge",
    created_at: iso(minutesAgo),
    episode: TIMETABLE_LIVE,
    content: JSON.stringify({
      content: `memory updated → ${key}`,
      envelope: { payload: { type: "extraction", data: { key, updated_by: updatedBy, version: 3 } } },
    }),
  };
}

/** The little that was actually said out loud while all of that went past. */
const timetableSaid: MockMessage[] = [
  {
    id: mockId("gs-1"),
    sender_handle: "greg@example.com",
    message_type: "broadcast",
    created_at: iso(70),
    episode: TIMETABLE_LIVE,
    content: "Sunday service vanished from trip planners over the holiday weekend. Did the fix go out? A rider just emailed about it again.",
  },
  {
    id: mockId("gs-2"),
    sender_handle: "operator@example.com",
    message_type: "broadcast",
    created_at: iso(30),
    episode: TIMETABLE_LIVE,
    content: "Which of these needs me? I can't tell from here.",
  },
  {
    id: mockId("gs-3"),
    sender_handle: "operator@example.com",
    message_type: "broadcast",
    created_at: iso(8),
    episode: TIMETABLE_LIVE,
    content: "Let's get trip search (427) in first. Riders still look for Mill Road, and it's our busiest stop.",
  },
];

/** What was said inside the tasks' threads, by the id each ping names. */
function timetableThreadMessage(
  id: string,
  key: string,
  sender: string,
  minutesAgo: number,
  content: string,
): MockMessage {
  return {
    id: mockId(id),
    sender_handle: sender,
    message_type: "broadcast",
    created_at: iso(minutesAgo),
    episode: timetableEpisode(`t${key.replace(/^work\/(\d+)-.*$/, "$1")}`),
    content,
  };
}

const timetableThreadSaid: MockMessage[] = [
  timetableThreadMessage("m19-0", T428, "task-428", 78, "Taking this. The Westbank boards poll the arrivals feed through a proxy. Checking how long it caches."),
  timetableThreadMessage("m35-0", T412, "fix-412", 73, "The board formats stop times with the server's clock, and the server runs in UTC. Switching it to the stop's own timezone."),
  timetableThreadMessage("m36-0", T428, "task-428", 70, "Found it. The proxy caches arrivals for five minutes, so a bus that's two minutes out shows as seven."),
  timetableThreadMessage("m40-0", T426, "task-426", 69, "Closure dates come from the city's roadworks list. Adding a nightly import."),
  timetableThreadMessage("m42-0", T421, "fix-421", 68, "PR #508 is merged. The holiday calendar now marks each holiday as Sunday service, and the feed carries it."),
  timetableThreadMessage("m53-0", T428, "task-428", 67, "PR #512 is up. The boards read arrivals straight from the feed now, with a 20-second cache. @reviewer can you look?"),
  timetableThreadMessage("m59-1", T429, "task-429", 63, "Review passed. The map read the terminus from last year's shape file."),
  timetableThreadMessage("m63-0", T412, "fix-412", 63, "Done. Every board shows local time, and the Sunday boards match the printed timetable."),
  timetableThreadMessage("m69-0", T418, "task-418", 62, "Route 14's detour is in the feed now. Merged as PR #510."),
  timetableThreadMessage("m73-2", T427, "operator@example.com", 60, "Can trip search also match \"Mill Rd\" and \"MILL ROAD\"? That's what riders type."),
];

/**
 * The room before today — the half that used to be unreachable.
 *
 * The channel's window was the newest fifty messages with no way back, so a
 * room like this one read as whatever churn happened last. A fixture that only
 * carries what fits in one window cannot show that being fixed, or show it
 * regressing: this is deep enough that the mock room has to be walked back
 * through several pages to reach its start.
 */
const timetableBacklog: MockMessage[] = Array.from({ length: 260 }, (_, i) => {
  const said = [
    "Merged the timezone change. The boards show local time on my phone now.",
    "The service-change banner is up on staging if anyone wants to look.",
    "The Westbank boards were reading a cached arrivals feed. Fixed on staging.",
    "Anyone know why route 9's map still ends at the old depot?",
    "That was an old cache. Cleared it, and the closed-stop labels are right now.",
  ];
  // The backlog is attributed to handles that are actually in the room — the one
  // operator and a handful of registered agents — so replaying it does not mint
  // phantom "people" who only ever appear as a backlog sender.
  const senders = ["operator@example.com", "task-418", "fix-412", "task-428", "task-429", "task-426"];
  return {
    id: mockId(`gb-${i}`),
    sender_handle: senders[i % senders.length],
    message_type: "broadcast",
    created_at: iso(60 * 26 - i * 5),
    episode: TIMETABLE_LIVE,
    content: said[i % said.length],
  };
});

const timetable: RoomFixture = {
  room: {
    id: 4,
    name: "timetable",
    created_at: iso(60 * 96),
    is_public: true,
    is_persistent: true,
    mas_id: "mas_9f3c02de",
  },
  memories: [...timetableMemories, ...timetableExtraAgentMemories, ...timetableExtraMemories],
  messages: [
    ...timetableBacklog,
    ...timetableKnowledgePushes,
    ...timetableSaid,
    ...timetableThreadSaid,
  ].sort(
    (a, b) => Date.parse(a.created_at) - Date.parse(b.created_at),
  ),
  episodes: [],
  episodeDetails: {},
  wire: timetableWire,
  // A handful live or awaiting; the rest read as idle. This is what splits the
  // roster into its lifecycle groups.
  presence: [
    { handle: "task-462", kind: "herdr", last_seen: null, status: "working" },
    { handle: "fix-455", kind: "herdr", last_seen: null, status: "working" },
    { handle: "fix-456", kind: "herdr", last_seen: null, status: "working" },
    { handle: "task-461", kind: "herdr", last_seen: null, status: "working" },
    { handle: "task-428", kind: "herdr", last_seen: null, status: "working" },
    { handle: "task-454", kind: "lease", last_seen: iso(2) },
    { handle: "task-458", kind: "lease", last_seen: iso(4) },
    { handle: "task-459", kind: "lease", last_seen: iso(1) },
    { handle: "conductor", kind: "lease", last_seen: iso(5) },
  ],
};

// One store for the dev server's life. The REST routes and the stream route are
// separate route modules, and a write made through one has to be what the other
// reads, so the rooms hang off `globalThis` rather than living per module.
const store = globalThis as typeof globalThis & { __myceliumMockRooms?: Record<string, RoomFixture> };

export const ROOM_FIXTURES: Record<string, RoomFixture> = (store.__myceliumMockRooms ??= {
  // The demo scenario starts the dependencies room before its story (see demo.ts).
  dependencies: isDemoScenario() ? demoDependencies() : dependencies,
  backups,
  timetable,
  scratch,
});

// A Learn take (see learn.ts) adds the room its course is filmed in.
const learn = learnRoom();
if (learn && !ROOM_FIXTURES[LEARN_ROOM]) ROOM_FIXTURES[LEARN_ROOM] = learn;

// A room of pages in messages, for the pages vignette (see pages.ts).
if (!ROOM_FIXTURES[PAGES_ROOM]) ROOM_FIXTURES[PAGES_ROOM] = pagesRoom();

export const ROOMS: MockRoom[] = Object.values(ROOM_FIXTURES).map((f) => f.room);

export function getRoomFixture(name: string): RoomFixture | undefined {
  return ROOM_FIXTURES[name] ?? PATTERN_ROOMS[name];
}

// ── usage ─────────────────────────────────────────────────────────────────────

// A hub in steady, growing use: what `/api/observability/usage` adds up from
// the usage events the hub records. The month repeats back in time, a little
// quieter each month, so the 90-day view has a shape to it.
const USAGE_MONTH = [
  [2, 1], [0, 0], [3, 2], [4, 3], [1, 2], [0, 0], [0, 1], [5, 3], [3, 4], [2, 2],
  [6, 4], [2, 3], [0, 0], [0, 0], [4, 2], [3, 3], [5, 4], [2, 3], [4, 3], [0, 1],
  [0, 0], [6, 5], [4, 4], [3, 4], [5, 3], [2, 3], [0, 0], [1, 0], [7, 5], [4, 3],
] as const;

export function usageKpis(days: number) {
  const daily = Array.from({ length: days }, (_, i) => {
    const back = days - 1 - i;
    const [f, r] = USAGE_MONTH[(USAGE_MONTH.length - 1 - (back % 30) + 30) % 30];
    const damp = 1 - Math.floor(back / 30) * 0.25;
    return {
      day: iso(back * 1440).slice(0, 10),
      filed: Math.round(f * damp),
      resolved: Math.round(r * damp),
    };
  });
  const filed = daily.reduce((n, d) => n + d.filed, 0);
  const resolved = daily.reduce((n, d) => n + d.resolved, 0);
  const k = resolved / 68;
  const n = (x: number) => Math.max(0, Math.round(x * k));
  return {
    days,
    sharing: false,
    tasks: {
      filed,
      resolved,
      filed_by: { person: Math.round(filed * 0.53), agent: filed - Math.round(filed * 0.53) },
      median_hours_open: 5.4,
      median_hours_open_by: { person: 9.1, agent: 2.4 },
    },
    flows: {
      review: { resolved: n(14), rejected: n(2) },
      gated: { resolved: n(3), rejected: n(1) },
    },
    negotiations: { converged: n(6), rejected: n(1) },
    agents_joined: { claude_code: n(9), cursor: n(2), worker: n(3) },
    active_days: daily.filter(d => d.filed + d.resolved > 0).length,
    daily,
    work_total: 142,
    first_value_hours: 0.8,
  };
}

export const USAGE_KPIS = usageKpis(30);

// ── observability / metrics ───────────────────────────────────────────────────

// The shape `/api/observability` actually returns: the four counter namespaces
// `app/services/metrics.py` files under, with dimensions flattened into the key,
// and one histogram per measured latency. Token and cost counters stay zero
// because cognition runs through `pi`, which reports no per-turn usage.
export const BACKEND_METRICS = {
  started_at: iso(214),
  updated_at: iso(0),
  counters: {
    memory: {
      writes: 148,
      "writes.namespace": 148,
      writes_embedded: 148,
      searches: 96,
      search_hits: 88,
      search_misses: 8,
      results_returned: 402,
    },
    embeddings: {
      computed: 512,
      "by_source.local": 512,
      estimated_tokens: 31_400,
      estimated_cost_avoided_usd: 0.000628,
    },
    indexer: {
      runs: 34,
      files_indexed: 148,
      files_skipped: 12,
      files_pruned: 3,
      errors: 0,
      "by_target.room": 152,
      "by_target.watcher": 8,
    },
    llm: {
      calls: 41,
      "by_operation.task_compile": 12,
      "by_operation.health_probe": 29,
      "by_model.anthropic/claude-sonnet-4-6": 41,
      input_tokens: 0,
      output_tokens: 0,
      cost_usd: 0,
      errors: 1,
      "by_operation.health_probe.errors": 1,
    },
  },
  histograms: {
    "memory.search_latency_ms": { count: 96, sum: 1832.4, min: 8.2, max: 61.3 },
    "embeddings.latency_ms": { count: 512, sum: 6144, min: 6.1, max: 48.7 },
    "indexer.duration_ms": { count: 34, sum: 4216, min: 41, max: 610.5 },
    "llm.latency_ms": { count: 41, sum: 128_400, min: 810, max: 9240 },
    "llm.latency_ms.task_compile": { count: 12, sum: 74_400, min: 3100, max: 9240 },
    "llm.latency_ms.health_probe": { count: 29, sum: 54_000, min: 810, max: 3020 },
  },
};
