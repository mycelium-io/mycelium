// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * The mock request router: maps an incoming `/api/*` request to a fixture-backed
 * JSON response, mirroring the real backend's routes (see `src/lib/api.ts`).
 *
 * Returns `null` when nothing matches, so the caller (the `/api/[...path]` proxy)
 * falls through — a route we haven't mocked simply 404s rather than hanging.
 * The SSE stream is handled separately in `stream.ts`.
 */

import {
  BACKEND_METRICS,
  MOCK_NOW,
  ROOMS,
  ROOM_FIXTURES,
  USAGE_KPIS,
  getRoomFixture,
  usageKpis,
} from "./fixtures";
import {
  getJob,
  getRunner,
  launchedHandles,
  listJobs,
  listRunners,
  mockStartOutcome,
  pairDevice,
  queueJob,
  runnerAgentOf,
} from "./runners";
import type { MockMemory, MockMessage, RoomFixture } from "./fixtures";
import { mockBoard, mockBoardRow, mockClosedTasks, mockWaiting } from "./board";
import { demoBusy, demoOnLaunch, demoOnMessage, demoOnTask, isDemoScenario } from "./demo";
import {
  LEARN_PERSON,
  LEARN_TEAMMATE,
  isLearnScenario,
  learnOnLaunch,
  learnOnMessage,
  learnOnTask,
  learnOnThreadRead,
} from "./learn";
import { mockKnowledgeWire } from "./knowledge";
import { mockAgentsRunning, mockRunningControl } from "./agent-usage";
import { memoryChangedFrame, noticeFrame, publish } from "./live";
import { mockMessageSearch } from "./message-search";
import { mockStream } from "./stream";
import { PATTERN_ROOMS, fromExplorer, patternList, patternRead } from "./patterns";
import {
  hubSettingsRead,
  resetRoomSettingMock,
  restartHubMock,
  roomSettings,
  saveHubSettings,
  setRoomSettingMock,
} from "./settings";
import { controlMine, controlOne, pausedIn } from "./pauses";
import { handleUploads } from "./uploads";
import { handleVoice } from "./voice";
import { VERIFIER, handleVerifierFlags, verifierSettingsRead } from "./verifier";
import type {
  A2aBridgeState,
  Memory,
  MemoryGraph,
  MemoryGraphEdge,
  MemoryLink,
  MemorySummary,
  Protocol,
  Schedule,
  ScheduleRun,
} from "@/lib/api";
import { memorySummaryOf } from "@/lib/memory-preview";
import { kindOf } from "@/lib/memory-kinds";
import { CHAT_TYPES, withReaction } from "@/lib/room-events";
import type { SearchHit, SearchResultType } from "@/lib/search";
import { mockId } from "./ids";

/** One item of a POST /memory batch, as the editor sends it. */
interface MockMemoryWrite {
  key: string;
  value: string | Record<string, unknown>;
  content_text?: string;
  tags?: string[];
  base_version?: number;
  meta?: Record<string, unknown>;
}

const EMPTY_GRAPH: MemoryGraph = { nodes: [], edges: [] };

/** A memory's text for search: its prose value, or `content_text` when the
 *  value is an object. */
const memText = (m: MockMemory): string =>
  m.content_text ?? (typeof m.value === "string" ? m.value : "");

/** A memory's manifest source — only the string-valued `agents/*` memories have
 *  one; object-valued rows return empty so the manifest regexes see no match. */
/** Rooms whose status has been read once. The first read of each is answered
 *  cold, so the mock passes through the same resolving state a real one does. */
const statusWarmed = new Set<string>();

const manifestText = (m: MockMemory): string => (typeof m.value === "string" ? m.value : "");

/** The backend's built-in flows (`protocols.BUILTIN_PROTOCOLS`), as its route lists them. */
const MOCK_PROTOCOLS: Protocol[] = [
  { name: "fan-out", description: "A lead asks every worker at once, then combines what came back.", roles: ["lead"] },
  {
    name: "gated",
    description: "A proposer proposes, a guardian approves or blocks; a block sends it back.",
    roles: ["proposer", "guardian"],
  },
  {
    name: "review",
    description:
      "An author does the work, a reviewer checks it against evidence; findings go back until the reviewer approves.",
    roles: ["author", "reviewer"],
  },
  { name: "round-robin", description: "Every member speaks in turn, for a fixed number of rounds.", roles: [] },
].map((p) => ({ ...p, source: "builtin" as const }));

/** A graph edge's `raw` markdown, synthesized for display — the fixtures only
 *  need to carry the parsed shape (source/target/kind), not the literal text. */
function synthesizeRaw(edge: MemoryGraphEdge): string {
  if (edge.kind === "transclusion") return `![[${edge.target}]]`;
  if (edge.kind === "uri") return `myc://${edge.target}`;
  if (edge.kind === "relation") return `${edge.relation ?? "relates-to"}: [[${edge.target}]]`;
  return `[[${edge.target}]]`;
}

/** A graph edge as the hub's `LinkRead`: every key present, null where the
 *  edge has none. `source` is null on an outbound link and set on a backlink
 *  or a broken one. The fixtures write no `#anchor` or `|label`. */
function linkRead(edge: MemoryGraphEdge, { source }: { source: string | null }): MemoryLink {
  return {
    target: edge.target,
    kind: edge.kind,
    anchor: null,
    label: null,
    relation: edge.relation ?? null,
    raw: synthesizeRaw(edge),
    source,
    resolved: edge.resolved,
    error: edge.error ?? null,
  };
}

/** The backward cursor's test, as the backend applies it: strictly before, and
 *  a row with no readable stamp is kept rather than filtered out. */
function olderThan(stamp: string | undefined, before: string | null): boolean {
  if (!before) return true;
  const at = Date.parse(stamp ?? "");
  const cursor = Date.parse(before);
  if (Number.isNaN(at) || Number.isNaN(cursor)) return true;
  return at < cursor;
}

function json(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const notFound = (detail: string): Response => json({ detail }, 404);

/** The epoch a fixture with no timestamp of its own is dated to. */
const MOCK_EPOCH = new Date(0).toISOString();

/**
 * A UUID derived from a string, so a memory keeps the same id across requests
 * without every fixture carrying one. Not cryptographic — it only has to be
 * stable, distinct, and shaped like the ids the store issues.
 */
/** A board notice on the stream, kept in the room's replay so a reload shows it. */
function publishNotice(fx: RoomFixture, room: string, data: Parameters<typeof noticeFrame>[1]): void {
  const frame = { ...noticeFrame(room, data), created_at: new Date().toISOString() };
  (fx.wire ??= []).push(frame);
  publish(room, frame);
}

/** Where each member a message mentions stands, kept per message for the mock server's life. */
type MockWake = { handle: string; status: "working" | "idle" | "blocked" | "done" | null; wake: "held" | "read" | "interrupted"; at?: string | null };
const wakeStore = globalThis as typeof globalThis & { __myceliumMentionWakes?: Map<string, MockWake[]> };
function mentionWakes(room: string, message: { id: string; content: string }): MockWake[] {
  const store = (wakeStore.__myceliumMentionWakes ??= new Map());
  const key = `${room}/${message.id}`;
  let wakes = store.get(key);
  if (!wakes) {
    const handles = [...new Set([...message.content.matchAll(/(?:^|[^\w@~!])@([A-Za-z0-9][\w-]*)/g)].map((m) => m[1]))];
    // The mock room's agents: builder is mid-turn, the others have read it.
    wakes = handles.map((handle) =>
      handle === "builder"
        ? { handle, status: "working", wake: "held" }
        : { handle, status: "idle", wake: "read", at: new Date(Date.now() - 60_000).toISOString() },
    );
    store.set(key, wakes);
  }
  return wakes;
}

/** A task's key fragment, as `services/tasks.py:slugify` makes it. */
function slug(title: string): string {
  const s = title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 48).replace(/-+$/, "");
  return s || "task";
}

function stableUuid(seed: string): string {
  let hash = 0x811c9dc5;
  const digits: string[] = [];
  for (let i = 0; i < 32; i++) {
    hash ^= seed.charCodeAt(i % seed.length) + i;
    hash = Math.imul(hash, 0x01000193) >>> 0;
    digits.push((hash % 16).toString(16));
  }
  const hex = digits.join("");
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20, 32)].join("-");
}

/**
 * A fixture's time, moved up so the fixtures' now (`MOCK_NOW`) is the real
 * one, as the board's times are (`board.ts`). A time after `MOCK_NOW` was
 * written live in this session and stays as it is.
 */
function movedToToday(at: string): string {
  const ms = Date.parse(at);
  if (Number.isNaN(ms) || ms > MOCK_NOW) return at;
  return new Date(ms + (Date.now() - MOCK_NOW)).toISOString();
}

/**
 * A fixture memory in the backend's `MemoryRead` shape. `id`, `room_name` and
 * `created_at` are required by the spec and derived here rather than repeated
 * across every fixture, the same way the real store derives them.
 */
function memoryRead(room: string, memory: MockMemory): Record<string, unknown> {
  const updated = memory.updated_at ? movedToToday(memory.updated_at) : MOCK_EPOCH;
  return {
    ...memory,
    id: stableUuid(`${room}/${memory.key}`),
    room_name: memory.room_name ?? room,
    created_at: updated,
    updated_at: updated,
  };
}

/** A memory as `GET /memory/summaries` lists it: named, with no text. */
function memorySummary(room: string, memory: MockMemory, messages: MockMessage[]): MemorySummary {
  const read = memoryRead(room, memory) as unknown as Memory & { created_at: string };
  const summary: MemorySummary = { ...memorySummaryOf(read), created_at: read.created_at };
  if (memory.key.startsWith("threads/") && memory.episode) summary.thread = threadReplies(messages, memory.episode);
  return summary;
}

/** What's been said in a thread, as the hub works it out on read: replies,
 *  the newest few who replied (newest first), and the newest reply. */
function threadReplies(messages: MockMessage[], episode: string): NonNullable<MemorySummary["thread"]> {
  const said = messages
    .filter((m) => m.episode === episode && (m.message_type === "broadcast" || m.message_type === "envelope_exchange"))
    .sort((a, b) => String(a.created_at).localeCompare(String(b.created_at)));
  const last = said.at(-1);
  const repliers = [...new Set([...said].reverse().map((m) => m.sender_handle))].slice(0, 3);
  return {
    replies: said.length,
    repliers,
    last_reply: last ? (last.content.split("\n").find((l) => l.trim())?.trim() ?? null) : null,
    last_reply_at: last?.created_at ?? null,
  };
}

/** A room with no A2A bridge: no bridged members, no traffic — but still served
 *  as an A2A agent of its own, since every room's card is reachable. */
function emptyBridge(room: string): A2aBridgeState {
  return {
    room,
    agents: [],
    exchanges: [],
    outbound_ok: 0,
    outbound_failed: 0,
    exposure: {
      card_url: `http://localhost:8000/api/rooms/${room}/.well-known/agent-card.json`,
      rpc_url: `http://localhost:8000/api/rooms/${room}/a2a`,
      skills: [],
      card_fetches: 0,
      messages: 0,
      last_card_fetch_at: null,
      last_message_at: null,
    },
  };
}

/** A canned expansion of a member's brief, naming one of the room's agents as its reviewer. */
function mockNotesDraft(brief: string, fx: RoomFixture): string {
  const mate = fx.memories
    .map((m) => m.key.match(/^agents\/([^/]+)$/)?.[1])
    .find(Boolean);
  const said = brief.replace(/[.\s]+$/, "");
  return [
    `Your job here: ${said}. That is what you own in this room; leave the rest to its owners.`,
    "",
    "- Take tasks for this off the board, claim one before you start, and work it in its own thread.",
    "- Post what you did and what you found in that thread, briefly, with file and line where it helps.",
    mate
      ? `- Ask @${mate} to review before you resolve a task, and say plainly what you want them to check.`
      : "- Ask a teammate to review before you resolve a task, and say plainly what you want them to check.",
    "- When something is unclear or outside what you own, ask in the thread rather than guessing.",
    "",
    "A good result is one a teammate can pick up without asking you anything.",
  ].join("\n");
}

async function readJson(req: Request): Promise<Record<string, unknown>> {
  try {
    return (await req.json()) as Record<string, unknown>;
  } catch {
    return {};
  }
}

/** `/api/runners/...`, answered from `./runners`. */
async function handleRunners(req: Request, method: string, rest: string[]): Promise<Response | null> {
  if (rest.length === 0) return method === "GET" ? json(listRunners()) : null;
  if (rest[0] === "pair" && method === "POST") return json(await pairDevice(await readJson(req)), 201);
  const runner = getRunner(decodeURIComponent(rest[0]));
  if (!runner) return notFound("Runner not found");
  const [, sub, a, b, c] = rest;
  if (sub === undefined) return method === "GET" ? json(runner) : null;
  if (sub === "jobs" && method === "GET") {
    if (a === undefined) return json(listJobs(runner.id));
    const job = getJob(runner.id, decodeURIComponent(a));
    return job ? json(job) : notFound("Job not found");
  }
  if (sub === "scan" && method === "POST") return json(queueJob(runner.id, "scan", {}), 201);
  if (sub === "restart" && method === "POST") {
    const body = await readJson(req);
    return json(queueJob(runner.id, "restart", { all: Boolean(body.all), agents: body.agents ?? [] }), 201);
  }
  if (sub === "adopt" && method === "POST") {
    const body = await readJson(req);
    const pane = String(body.pane ?? "");
    if (!runner.machine?.unenrolled?.some((u) => u.pane === pane)) {
      return json({ detail: `No agent outside a room is running in pane ${pane} on ${runner.label}.` }, 422);
    }
    const spec = { room: String(body.room ?? ""), handle: String(body.handle ?? ""), pane };
    const by = typeof body.created_by === "string" ? body.created_by : null;
    return json(queueJob(runner.id, "adopt", spec, by), 201);
  }
  if (sub === "resume" && method === "POST") {
    // Proposed: an earlier session resumed as a member, queued like a launch.
    const body = await readJson(req);
    const framework = runner.frameworks.find((f) => f.id === body.framework);
    if (!framework?.sessions?.some((s) => s.id === body.session)) {
      return json({ detail: `No such earlier session on ${runner.label}.` }, 422);
    }
    const spec = { room: String(body.room ?? ""), handle: String(body.handle ?? ""), framework: framework.id, root: String(body.folder ?? "") };
    const by = typeof body.created_by === "string" ? body.created_by : null;
    return json(queueJob(runner.id, "launch", spec, by), 201);
  }
  if (sub === "agents" && method === "POST") {
    if (a !== undefined && b !== undefined && c === "stop") {
      const spec = { room: decodeURIComponent(a), handle: decodeURIComponent(b) };
      return json(queueJob(runner.id, "stop", spec), 201);
    }
    if (a !== undefined) return null;
    const body = await readJson(req);
    const handle = String(body.handle ?? "");
    if (!/^[a-z0-9][a-z0-9_-]*$/.test(handle)) {
      return json({ detail: "Handle must be a lowercase slug (a-z, 0-9, '-', '_') starting alphanumeric." }, 422);
    }
    if (!runner.herdr) {
      return json({ detail: `herdr isn't running on ${runner.label}, so it can't start agents.` }, 422);
    }
    const framework = runner.frameworks.find((f) => f.id === body.framework);
    if (!framework?.installed || !framework.launchable) {
      return json({ detail: `${String(body.framework)} isn't an agent CLI ${runner.label} can start.` }, 422);
    }
    const spec = {
      room: String(body.room ?? ""),
      handle,
      framework: framework.id,
      cwd: typeof body.cwd === "string" ? body.cwd : runner.roots[0],
    };
    const outcome = mockStartOutcome(handle, framework.name, runner.label);
    const job = queueJob(
      runner.id,
      "launch",
      spec,
      typeof body.created_by === "string" ? body.created_by : null,
      outcome?.failWith ?? null,
      null,
      outcome?.failResult ?? null,
    );
    const fx = isDemoScenario() ? getRoomFixture(spec.room) : undefined;
    if (fx) demoOnLaunch(fx, spec.room, handle);
    const lfx = isLearnScenario() ? getRoomFixture(spec.room) : undefined;
    if (lfx) learnOnLaunch(lfx, spec.room, handle, spec.cwd ?? null);
    return json(job, 201);
  }
  return null;
}

/**
 * The hub's user records: the people in the fixtures, named, and anyone the
 * app adds (the first-load "What should we call you?"), kept in memory until
 * the mock restarts.
 */
const MOCK_USERS = new Map<string, { handle: string; display_name: string; teams: string[]; notify: string | null; owns: never[] }>(
  [
    ["operator", "Beth Mercer"],
    ["dan", "Dan Hollis"],
    ["carol@example.com", "Carol Dunn"],
    ["greg@example.com", "Greg Tillman"],
    ...(isLearnScenario()
      ? [
          [LEARN_PERSON.handle, LEARN_PERSON.name],
          [LEARN_TEAMMATE.handle, LEARN_TEAMMATE.name],
        ]
      : []),
  ].map(([handle, display_name]) => [handle, { handle, display_name, teams: [], notify: null, owns: [] }]),
);

/** People taken out of a room in this session, by room. */
const REMOVED_PEOPLE = new Map<string, Set<string>>();

async function handleUsers(req: Request, method: string, rest: string[]): Promise<Response | null> {
  if (rest.length === 0 && method === "GET") {
    return json({ users: [...MOCK_USERS.values()], total: MOCK_USERS.size });
  }
  if (rest.length === 0 && method === "POST") {
    const body = await readJson(req);
    const handle = String(body.handle ?? "").trim().toLowerCase();
    if (!handle) return json({ detail: "handle is required" }, 422);
    const user = {
      handle,
      display_name: String(body.display_name ?? ""),
      teams: Array.isArray(body.teams) ? (body.teams as string[]) : [],
      notify: (body.notify as string | null) ?? null,
      owns: [] as never[],
    };
    MOCK_USERS.set(handle, user);
    return json(user, 201);
  }
  if (rest.length === 1 && method === "GET") {
    const user = MOCK_USERS.get(decodeURIComponent(rest[0]).toLowerCase());
    return user ? json(user) : notFound("no such user (mock)");
  }
  if (rest.length === 2 && rest[1] === "room-folders") {
    const handle = decodeURIComponent(rest[0]).toLowerCase();
    if (method === "GET") return json(MOCK_ROOM_FOLDERS.get(handle) ?? { folders: [] });
    if (method === "PUT") {
      const body = await readJson(req);
      const layout = { folders: Array.isArray(body.folders) ? body.folders : [] };
      MOCK_ROOM_FOLDERS.set(handle, layout);
      return json(layout);
    }
  }
  return notFound("unknown users route (mock)");
}

/** Each person's room folders, kept until the mock restarts. Everyone starts
 *  with none, so the rooms list looks as it always has until someone files one. */
const MOCK_ROOM_FOLDERS = new Map<string, { folders: unknown[] }>();

/** The pre-checks the hub runs, as its list read names them. */
const MOCK_SCHEDULE_CHECKS: Record<string, string> = {
  always: "wake every time (no pre-check)",
  mentions: "messages addressed to the owner since the last run",
  assigned: "open rows for the owner that nobody holds",
  stale: "rows the owner holds whose lease is stale or expired",
  silent: "rows someone else holds whose lease lapsed while they are absent",
  task: "the schedule's task thread moved since the last run",
  "search:<query>": "messages matching a room search since the last run",
};

export async function handleMock(req: Request): Promise<Response | null> {
  const { pathname, searchParams } = new URL(req.url);
  const method = req.method.toUpperCase();
  // Normalize: drop a trailing slash, split into segments after `/api`.
  const segs = pathname.replace(/\/+$/, "").split("/").filter(Boolean);
  if (segs[0] !== "api") return null;
  const rest = segs.slice(1); // e.g. ["rooms", "dependencies", "plan"]

  // ── /api/observability ──────────────────────────────────────────────────────
  if (rest[0] === "observability") {
    if (rest.length === 1) return json(BACKEND_METRICS);
    if (rest[1] === "usage") {
      const days = Number(searchParams.get("days")) || USAGE_KPIS.days;
      return json(usageKpis(Math.min(Math.max(days, 1), 365)));
    }
    return notFound("unknown observability route (mock)");
  }

  // ── /api/demo/busy: the demo take's time skip (demo.ts, act 6) ──────────────
  if (rest[0] === "demo" && isDemoScenario()) {
    const fx = getRoomFixture("dependencies");
    if (rest[1] !== "busy" || method !== "POST" || !fx) return notFound("unknown demo act (mock)");
    demoBusy(fx);
    return json({ ok: true });
  }

  // ── /api/users ──────────────────────────────────────────────────────────────
  if (rest[0] === "users") return handleUsers(req, method, rest.slice(1));

  // ── /api/runners ────────────────────────────────────────────────────────────
  if (rest[0] === "runners") return handleRunners(req, method, rest.slice(1));

  // ── /api/agents/pause|resume|paused: every agent a person owns ──────────────
  if (rest[0] === "agents" && rest.length === 2) {
    const by =
      method === "GET"
        ? (searchParams.get("owner") ?? "")
        : String((await readJson(req)).by ?? "");
    return controlMine(method, rest[1], by.replace(/^@/, "").toLowerCase());
  }

  // ── /api/patterns ───────────────────────────────────────────────────────────
  if (rest[0] === "patterns") {
    if (rest.length === 1 && method === "GET") return json(patternList());
    const name = decodeURIComponent(rest[1] ?? "");
    const read = patternRead(name);
    if (!read) return notFound(`No pattern named '${name}' (mock)`);
    if (rest.length === 2 && method === "GET") return json(read);
    if (rest[2] === "load" && method === "POST") {
      // A mock has no conductor to run it, so loading answers with the room the
      // pattern already ran in, or says what it would make.
      const ran = PATTERN_ROOMS[name];
      return json(
        {
          room: name,
          title: read.title,
          members: [],
          memories: [],
          summon: null,
          key: ran?.room.pattern_task ?? null,
          episode: null,
          ran: Boolean(ran),
          dry_run: false,
        },
        201,
      );
    }
    return null;
  }

  // ── /health ─────────────────────────────────────────────────────────────────
  if (rest[0] === "health")
    return json({
      status: "ok",
      mock: true,
      version: "3.0.13",
      // The default posture a fresh install runs on: HTTP API gate off.
      auth: { enabled: false, issuers: [], localhost_bypass: true, audience: null },
      storage: { status: "ok", message: "Local store", path: "/data", host_path: "~/.mycelium/data" },
      embedding: { status: "ok", model: "BAAI/bge-small-en-v1.5", message: "Model loaded" },
    });

  // ── /api/hub ────────────────────────────────────────────────────────────────
  if (rest[0] === "hub" && rest[1] === "settings" && method === "GET") return json(hubSettingsRead());
  if (rest[0] === "hub" && rest[1] === "settings" && method === "PATCH") {
    const { changes } = (await readJson(req)) as { changes?: Record<string, unknown> };
    const { status, body } = saveHubSettings(changes ?? {});
    return json(body, status);
  }
  if (rest[0] === "hub" && rest[1] === "restart" && method === "POST") {
    restartHubMock();
    return json({ status: "restarting" }, 202);
  }

  // ── /api/verifier ───────────────────────────────────────────────────────────
  // On for the hub and added to dependencies, on its starting model. Learn runs in
  // steps, one per read, so the settings page shows it moving.
  if (rest[0] === "verifier") {
    if (rest[1] === "settings" && method === "GET") return json(verifierSettingsRead());
    if (rest[1] === "learn" && method === "POST") {
      if (VERIFIER.learning.state === "running") return json({ detail: "Learning is already running" }, 409);
      VERIFIER.learning = { state: "running", done: 0, total: VERIFIER.estimate.messages, error: null };
      return json(verifierSettingsRead(), 202);
    }
    return null;
  }

  // ── /api/voice ──────────────────────────────────────────────────────────────
  if (rest[0] === "voice") return handleVoice(req, rest);

  // ── /api/search ─────────────────────────────────────────────────────────────
  if (rest[0] === "search" && method === "GET") {
    return json(mockSearch(searchParams.get("q") ?? "", Number(searchParams.get("limit") ?? "20")));
  }

  if (rest[0] !== "rooms") return null;

  // ── /api/rooms ──────────────────────────────────────────────────────────────
  if (rest.length === 1) {
    if (method === "GET") {
      // A private room is listed only for its owner and members, as on the hub.
      const viewer = (searchParams.get("viewer") ?? "").toLowerCase();
      // The rooms patterns ran in are listed to the explorer alone, so the rest
      // of the app keeps the rooms its screenshots show.
      const listed = fromExplorer(req) ? [...ROOMS, ...Object.values(PATTERN_ROOMS).map((f) => f.room)] : ROOMS;
      return json(
        listed.filter(
          (r) => r.is_public || (!!viewer && (r.owner === viewer || (r.members ?? []).includes(viewer))),
        ),
      );
    }
    if (method === "POST") {
      const body = await readJson(req);
      const name = String(body.name ?? "new-room");
      const isPublic = body.is_public !== false;
      // 201, like the real route.
      return json(
        {
          id: ROOMS.length + 1,
          name,
          created_at: MOCK_EPOCH,
          is_public: isPublic,
          is_persistent: true,
          mas_id: null,
          owner: body.owner ?? null,
          members: [],
        },
        201,
      );
    }
    return null;
  }

  // Everything below is room-scoped: /api/rooms/:name/...
  const roomName = decodeURIComponent(rest[1]);
  const fx = getRoomFixture(roomName);
  const sub = rest.slice(2); // e.g. ["plan"], ["memory"], ["episodes", "e4f1a2"]

  // GET /api/rooms/:name
  if (sub.length === 0) {
    if (!fx) return notFound(`room ${roomName} not found (mock)`);
    if (method === "PATCH") {
      // Session-local, like the rest of the mock's writes.
      const body = await readJson(req);
      if (typeof body.is_public === "boolean") {
        fx.room.is_public = body.is_public;
        if (!body.is_public && !fx.room.owner) fx.room.owner = String(body.by ?? "") || null;
      }
      if ("title" in body) fx.room.title = String(body.title ?? "").trim() || null;
      return json(fx.room);
    }
    if (method !== "GET") return null;
    return json(fx.room);
  }

  if (!fx) return notFound(`room ${roomName} not found (mock)`);

  switch (sub[0]) {
    case "settings": {
      // GET /settings, PUT and DELETE /settings/:id — the room's settings.
      if (sub.length === 1 && method === "GET") return json(roomSettings(roomName));
      const id = decodeURIComponent(sub[1] ?? "");
      if (sub.length === 2 && method === "PUT") {
        const done = setRoomSettingMock(roomName, id, await readJson(req));
        if ("ok" in done) return json(done.ok);
        return json({ detail: { error: "memory.setting_invalid", message: done.message, key: `settings/${id}` } }, done.status);
      }
      if (sub.length === 2 && method === "DELETE") {
        const reset = resetRoomSettingMock(roomName, id);
        return reset ? json(reset) : notFound(`No room setting '${id}' (mock)`);
      }
      return null;
    }
    case "memory": {
      // POST /memory/search
      if (sub[1] === "search" && method === "POST") {
        const body = await readJson(req);
        const q = String(body.query ?? "").toLowerCase();
        const hits = fx.memories
          .map((m, i) => ({
            memory: m,
            score: memText(m).toLowerCase().includes(q) ? 0.92 - i * 0.05 : 0,
          }))
          .filter((r) => r.score > 0)
          .slice(0, 10);
        // Fall back to the top few so search always shows *something* to design against.
        const chosen = hits.length ? hits : fx.memories.slice(0, 3).map((m, i) => ({ memory: m, score: 0.7 - i * 0.1 }));
        return json({
          results: chosen.map((r) => ({ memory: memoryRead(roomName, r.memory), similarity: r.score })),
          total: chosen.length,
        });
      }
      // POST /memory — create or upsert one or more memories. Mirrors the real
      // route closely enough to exercise the editor: optimistic-concurrency
      // rejection, tag replacement, and the expandable frontmatter flag.
      if (sub.length === 1 && method === "POST") {
        const body = await req.json() as { items?: MockMemoryWrite[] };
        const items = body.items ?? [];

        for (const item of items) {
          // A kind nobody edits is refused before anything is saved, with the
          // hub's code and sentence (contracts/memory-kinds.json).
          const kind = kindOf(item.key);
          if (kind.edit === "none") {
            return json({ detail: { error: "memory.read_only", message: kind.says, key: item.key } }, 409);
          }
          const existing = fx.memories.find((m) => m.key === item.key);
          const currentVersion = existing?.version ?? 0;
          if (item.base_version !== undefined && item.base_version !== currentVersion) {
            return json({
              detail: {
                error: "memory.stale_base",
                message: `Write for '${item.key}' expected version ${item.base_version} but current version is ${currentVersion}`,
                key: item.key,
                current_version: currentVersion,
              },
            }, 409);
          }
        }

        const written: MockMemory[] = [];
        for (const item of items) {
          const text = typeof item.value === "string" ? item.value : (item.value.text as string ?? "");
          const idx = fx.memories.findIndex((m) => m.key === item.key);
          const now = new Date().toISOString();
          const next: MockMemory = {
            // Every memory carries a thread from the moment it exists, as the
            // hub mints one at its upsert, so a new one can be discussed.
            ...(idx >= 0
              ? fx.memories[idx]
              : {
                  key: item.key,
                  created_by: "user",
                  version: 0,
                  episode: `urn:mycelium:episode:${roomName}:${stableUuid(`${roomName}/${item.key}/${now}`).replace(/-/g, "").slice(0, 8)}`,
                }),
            value: text,
            content_text: item.content_text ?? text,
            version: (idx >= 0 ? fx.memories[idx].version : 0) + 1,
            updated_at: now,
            // tags are replaced on every write, not merged: the real store
            // treats them as managed frontmatter.
            tags: item.tags,
            // Frontmatter the store doesn't own is carried forward, and what a
            // write sends is merged over it, as the real store does. A write
            // that leaves `expandable` out keeps it.
            meta: { ...(idx >= 0 ? (fx.memories[idx].meta ?? {}) : {}), ...(item.meta ?? {}) },
            expandable:
              item.meta && "expandable" in item.meta
                ? Boolean(item.meta.expandable)
                : idx >= 0
                  ? fx.memories[idx].expandable
                  : false,
          };
          if (idx >= 0) fx.memories[idx] = next; else fx.memories.push(next);
          written.push(next);
        }
        return json(
          written.map((m) => memoryRead(roomName, m)),
          201,
        );
      }
      // DELETE /memory/:key — removes the file; 404 when nothing was there.
      if (sub.length > 1 && method === "DELETE") {
        const key = sub.slice(1).map(decodeURIComponent).join("/");
        const index = fx.memories.findIndex((m) => m.key === key);
        if (index < 0) return notFound(`memory ${key} not found (mock)`);
        fx.memories.splice(index, 1);
        return new Response(null, { status: 204 });
      }
      if (method !== "GET") return null;
      // GET /memory/summaries?prefix=&limit=&offset= — the list without text.
      if (sub.length === 2 && sub[1] === "summaries") {
        const prefix = searchParams.get("prefix");
        const offset = Number(searchParams.get("offset") ?? "0");
        const limit = Number(searchParams.get("limit") ?? "100");
        return json(
          fx.memories
            .filter((m) => !prefix || m.key.startsWith(prefix))
            .slice(offset, offset + limit)
            .map((m) => memorySummary(roomName, m, fx.messages)),
        );
      }
      // GET /memory/:key — the key is a path, so it spans the remaining segments.
      if (sub.length > 1) {
        const key = sub.slice(1).map(decodeURIComponent).join("/");
        const index = fx.memories.findIndex((m) => m.key === key);
        return index >= 0
          ? json(memoryRead(roomName, fx.memories[index]))
          : notFound(`memory ${key} not found (mock)`);
      }
      // GET /memory?prefix=&limit=&offset=
      const prefix = searchParams.get("prefix");
      const offset = Number(searchParams.get("offset") ?? "0");
      const limit = Number(searchParams.get("limit") ?? "100");
      return json(
        fx.memories
          .map((m) => memoryRead(roomName, m))
          .filter((m) => !prefix || String(m.key).startsWith(prefix))
          .slice(offset, offset + limit),
      );
    }

    case "board": {
      // GET /board, GET /board/{key} — the board as people read it (services/board.py).
      if (method !== "GET") return null;
      if (sub.length === 1) return json(mockBoard(fx));
      if (sub.length === 2 && sub[1] === "closed") {
        return json(
          mockClosedTasks(fx, roomName, {
            q: searchParams.get("q") ?? "",
            before: searchParams.get("before"),
            limit: Number(searchParams.get("limit") ?? 30) || 30,
          }),
        );
      }
      const key = sub.slice(1).map(decodeURIComponent).join("/");
      const row = mockBoardRow(fx, key);
      return row ? json(row) : notFound(`No board row '${key}' in this room (mock)`);
    }

    case "waiting": {
      // GET /waiting?for=<handle> — what is waiting on a member (services/waiting.py).
      if (method !== "GET" || sub.length !== 1) return null;
      const handle = (searchParams.get("for") ?? "").replace(/^@/, "");
      return json({ handle, items: mockWaiting(fx, handle) });
    }

    case "status": {
      if (method !== "GET") return null;
      const resolved = fx.status ?? {
        room: roomName,
        field: "upstream",
        providers: ["github"],
        refs: [],
        rows: {},
        refreshing: false,
      };
      // A Learn take opens on a board the hub has already looked up.
      if (resolved.refs.length > 0 && !statusWarmed.has(roomName) && !isLearnScenario()) {
        statusWarmed.add(roomName);
        return json({
          ...resolved,
          refs: resolved.refs.map(ref => ({
            ...ref,
            state: null,
            label: null,
            freshness: "missing" as const,
            age_seconds: null,
          })),
          refreshing: true,
        });
      }
      return json(resolved);
    }

    case "messages": {
      // GET /messages/wire — the wire history Stream reads, and the half
      // of the channel's feed that carries pings and board notices. Oldest
      // first, the last `limit` of what is older than the cursor — the shape
      // the backend's transcript replay serves.
      // GET /messages/stream — the hub's own per-room SSE, for clients that
      // follow a room directly rather than through the app's `/api/stream`
      // (the CLI's `room watch`, the TUI): the same frames, one feed.
      if (sub[1] === "stream" && method === "GET") return mockStream(roomName);
      // GET /messages/search — the find bar's History.
      if (sub[1] === "search" && method === "GET") {
        return json(mockMessageSearch(fx, searchParams.get("q") ?? "", Number(searchParams.get("limit") ?? "20")));
      }
      // POST /messages/{id}/interrupt — the sender turning a plain mention of a
      // working member into an interrupt, once, as the hub does
      // (`services/interrupts.py:upgrade`), with its refusals.
      // POST /messages/{id}/reactions — put an emoji on a message or take
      // yours off. Kept on the message, as the hub folds it on read, and said
      // live as the reaction it is, which the open channel folds the same way.
      if (sub[1] && sub[2] === "reactions") {
        if (method !== "POST") return null;
        const message = fx.messages.find((m) => m.id.startsWith(sub[1]));
        if (!message) return notFound(`No message ${sub[1]} in ${roomName}.`);
        const body = await readJson(req);
        const emoji = String(body.emoji ?? "").trim();
        const on = body.on !== false;
        const who = String(body.sender_handle ?? "operator");
        if (!emoji || /[\x20-\x7e]/.test(emoji)) return json({ detail: `'${emoji}' isn't an emoji` }, 422);
        message.reactions = withReaction(message.reactions ?? [], emoji, who, on);
        publish(roomName, {
          id: mockId(`r-${Date.now()}`),
          sender_handle: who,
          message_type: "broadcast",
          content: on && who !== message.sender_handle ? `@~${message.sender_handle} ${emoji}` : emoji,
          reacts: message.id,
          reaction: { emoji, on, message: message.id },
          created_at: new Date().toISOString(),
          room_name: roomName,
          episode: message.episode ?? null,
        });
        return json({ ...message, room_name: roomName }, 201);
      }
      if (sub[1] && sub[2] === "interrupt") {
        if (method !== "POST") return null;
        const message = fx.messages.find((m) => m.id.startsWith(sub[1]));
        if (!message) return notFound(`No message ${sub[1]} in ${roomName}.`);
        const wakes = mentionWakes(roomName, message);
        const body = await readJson(req);
        const handle = String(body.handle ?? "").replace(/^@/, "");
        const by = String(body.by ?? "");
        const short = message.id.slice(0, 8);
        const wake = wakes.find((w) => w.handle === handle);
        const no = (status: number, detail: string) => json({ detail }, status);
        if (by !== message.sender_handle) return no(403, `Only @${message.sender_handle}, who sent ${short}, can interrupt with it.`);
        if (!wake) return no(422, `${short} doesn't mention @${handle}. To ask it now, send a message with @!${handle}.`);
        if (wake.wake === "interrupted") return no(409, `@${handle} was already interrupted with ${short}. It's once per member per message.`);
        if (wake.wake === "read") return no(409, `@${handle} has ${short} already, so there's nothing to interrupt it for.`);
        if (wake.status !== "working") return no(409, `@${handle} isn't working right now, so it reads ${short} next without being stopped.`);
        wake.wake = "interrupted";
        const mark = { by, handle, at: new Date().toISOString() };
        // Kept on the message, as the hub keeps it beside the transcript, so a
        // history read carries it; and said live, with no line in the room.
        message.interrupted = [...(message.interrupted ?? []), mark];
        publish(roomName, { type: "message_interrupted", room_name: roomName, message_id: message.id, ...mark });
        return json(mark, 201);
      }
      if (sub[1] === "wire" && method === "GET") {
        const limit = Number(searchParams.get("limit") ?? "200");
        const before = searchParams.get("before");
        // The hub's wire is the whole transcript: the room's messages and its
        // notices in one time-ordered list, so the mock merges the two.
        const said = fx.messages.map((m) => ({ ...m, room_name: roomName }) as Record<string, unknown>);
        const frames = [...(fx.wire ?? []), ...said]
          .filter((f) => olderThan(f.created_at as string | undefined, before))
          .sort((a, b) => String(a.created_at ?? "").localeCompare(String(b.created_at ?? "")));
        return json(limit > 0 ? frames.slice(-limit) : frames);
      }
      if (method === "GET") {
        // The backend serves newest-first; the UI reverses to oldest-first.
        const limit = Number(searchParams.get("limit") ?? "0");
        // `?episode=` narrows to one conversation — a thread, or the room's own
        // `live` URN. Exact-match, as the backend filters, so the mock can't let
        // a thread pane pass while the real read returns everything.
        const episode = searchParams.get("episode");
        // `?before=` is the backward cursor the channel walks by. Filtered
        // before the count, as the backend counts it — `total` is what is older
        // than the cursor, which is how a reader knows it has reached the start.
        const before = searchParams.get("before");
        // `?id=` reads one message by its id (or the start of it).
        const id = searchParams.get("id");
        if (episode && isLearnScenario()) learnOnThreadRead(fx, roomName, episode);
        const scoped = fx.messages.filter(
          (m) =>
            (!id || m.id.startsWith(id)) &&
            (!episode || m.episode === episode) &&
            olderThan(m.created_at, before),
        );
        const ordered = [...scoped].reverse();
        const messages = limit > 0 ? ordered.slice(0, limit) : ordered;
        return json({ messages, total: scoped.length });
      }
      if (method === "POST") {
        // Stored and put on the stream, as the hub does: the channel only ever
        // appends what arrives live, and a thread refetches when its episode moves.
        const body = await readJson(req);
        const msg: MockMessage = {
          id: mockId(`sent-${fx.messages.length + 1}`),
          sender_handle: String(body.sender_handle ?? "operator"),
          message_type: String(body.message_type ?? "broadcast"),
          content: String(body.content ?? ""),
          episode: typeof body.episode === "string" ? body.episode : null,
          created_at: new Date().toISOString(),
        };
        fx.messages.push(msg);
        publish(roomName, { ...msg, room_name: roomName });
        if (isDemoScenario()) demoOnMessage(fx, roomName, msg);
        if (isLearnScenario()) learnOnMessage(fx, roomName, msg);
        return json(msg, 201);
      }
      return null;
    }

    case "asks": {
      // POST /asks — an agent's ask (approve, choose or question), a message
      // in the task's thread, or the room's channel when it names no task,
      // carrying `ask`. POST /asks/{id}/answer — anyone in the room's answer,
      // never an agent's: folded onto the ask, and sent to the agent as its
      // own message, which names the question (services/approvals.py).
      if (method !== "POST") return null;
      const body = await readJson(req);
      const now = new Date().toISOString();
      const text = (k: string) => (typeof body[k] === "string" && (body[k] as string).trim() ? (body[k] as string).trim() : undefined);
      if (sub.length === 1) {
        const question = text("question");
        if (!question) return json({ detail: "An ask needs a question." }, 422);
        const kind = String(body.kind ?? "approve");
        if (!["approve", "choose", "question"].includes(kind)) return json({ detail: `No ask kind '${kind}'.` }, 422);
        const given = Array.isArray(body.options) ? (body.options as unknown[]) : [];
        if (kind === "choose" ? given.length < 2 : given.length > 0) {
          return json({ detail: "A choose needs two or more options, and only a choose may have them." }, 422);
        }
        const options = given.map((o, i) => {
          const opt = (typeof o === "string" ? { label: o } : o) as { label?: string; detail?: string };
          return { id: String(i + 1), label: String(opt.label ?? ""), ...(opt.detail ? { detail: opt.detail } : {}) };
        });
        const multiple = kind === "choose" && body.multiple === true;
        const recommend =
          kind === "approve" && body.recommend === "approve"
            ? "approve"
            : kind === "choose" && Array.isArray(body.recommend)
              ? (body.recommend as unknown[]).map(String).filter((r) => options.some((o) => o.id === r))
              : undefined;
        if (Array.isArray(recommend) && recommend.length > 1 && !multiple) {
          return json({ detail: "Recommend one option unless several can be picked." }, 422);
        }
        const handle = String(body.handle ?? "").replace(/^@/, "");
        const row = typeof body.task === "string" ? fx.memories.find((m) => m.key === body.task) : undefined;
        if (typeof body.task === "string" && !row) return json({ detail: `No task ${body.task}.` }, 404);
        const to = String(body.to ?? row?.created_by ?? "operator").replace(/^@/, "");
        const id = stableUuid(`${roomName}/ask/${now}`).replace(/-/g, "").slice(0, 8);
        const ask = {
          id,
          kind,
          to,
          question,
          ...Object.fromEntries(["why", "happens", "undo", "link"].flatMap((k) => (text(k) ? [[k, text(k)]] : []))),
          ...(options.length ? { options } : {}),
          ...(multiple ? { multiple } : {}),
          ...(recommend && recommend.length ? { recommend } : {}),
          ...(kind === "question" && text("suggest") ? { suggest: text("suggest") } : {}),
        };
        const msg: MockMessage = {
          id: mockId(`ask-${id}`),
          sender_handle: handle,
          recipient_handle: to,
          message_type: "broadcast",
          content: question,
          episode: row?.episode ?? null,
          created_at: now,
          metadata: { ask },
        };
        fx.messages.push(msg);
        publish(roomName, { ...msg, room_name: roomName });
        return json({ room: roomName, task: row?.key ?? null, episode: msg.episode, message_id: msg.id, ask }, 201);
      }
      if (sub.length === 3 && sub[2] === "answer") {
        const askId = decodeURIComponent(sub[1]);
        const asked = fx.messages.find((m) => (m.metadata as { ask?: { id?: string } } | null | undefined)?.ask?.id === askId);
        if (!asked) return json({ detail: `No ask ${askId}.` }, 404);
        const ask = (asked.metadata as { ask: Record<string, unknown> }).ask;
        const by = String(body.by ?? "").replace(/^@/, "");
        if (!by || fx.memories.some((m) => m.key === `agents/${by}`)) {
          return json({ detail: `Only a person answers an ask, and @${by} isn't one.` }, 403);
        }
        if (ask.answer) {
          const had = ask.answer as { by: string };
          return json({ detail: `Already answered by @${had.by}` }, 409);
        }
        const options = (ask.options ?? []) as { id: string; label: string }[];
        const note = text("text") ?? text("reason");
        let decided: Record<string, unknown>;
        let said: string;
        if (body.skipped === true) {
          // Skipped instead of answered: no answer of its own, at most a note.
          if (body.decision || body.choices !== undefined) {
            return json({ detail: "A skipped ask takes no decision or choices, only a note" }, 422);
          }
          decided = { skipped: true };
          said = `Skipped "${String(ask.question)}"`;
        } else if (ask.kind === "approve") {
          if (body.decision !== "approved" && body.decision !== "declined") return json({ detail: "An approve needs a decision." }, 422);
          decided = { decision: body.decision };
          said = `${body.decision === "approved" ? "Approved" : "Declined"} "${String(ask.question)}"`;
        } else if (ask.kind === "choose") {
          // An empty list is none of the options; a missing one isn't an answer.
          if (!Array.isArray(body.choices)) return json({ detail: "A choose is answered with its options' ids, or none." }, 422);
          const choices = (body.choices as unknown[]).map(String);
          if (choices.some((c) => !options.some((o) => o.id === c)) || (choices.length > 1 && !ask.multiple)) {
            return json({ detail: ask.multiple ? "Pick any of its options, or none." : "Pick one of its options, or none." }, 422);
          }
          const chosen = options.filter((o) => choices.includes(o.id)).map((o) => o.label);
          decided = { choices, chosen };
          said = chosen.length
            ? `Chose "${chosen.join(", ")}" for "${String(ask.question)}"`
            : `Chose none of the options for "${String(ask.question)}"`;
        } else {
          if (!note) return json({ detail: "A question needs an answer." }, 422);
          decided = {};
          said = `Answered "${String(ask.question)}": ${note}`;
        }
        const answer = {
          kind: ask.kind,
          question: ask.question,
          for: ask.to,
          by,
          at: now,
          ...decided,
          ...(note ? { text: note } : {}),
        };
        ask.answer = answer;
        const reply: MockMessage = {
          id: mockId(`answer-${askId}`),
          sender_handle: by,
          recipient_handle: asked.sender_handle,
          message_type: "broadcast",
          content: note && ask.kind !== "question" ? `${said}\n\nNote: ${note}` : said,
          episode: asked.episode ?? null,
          created_at: now,
          metadata: { answer: { ask: askId, ...answer } },
        };
        fx.messages.push(reply);
        publish(roomName, { ...reply, room_name: roomName });
        return json({ room: roomName, message_id: reply.id, ask, answer: { ask: askId, ...answer } });
      }
      return null;
    }

    case "tasks": {
      // POST /tasks — a row and its thread, minted together (services/tasks.py).
      if (sub.length !== 1 || method !== "POST") return null;
      const body = await readJson(req);
      const title = String(body.title ?? "").trim();
      if (!title) return json({ detail: "A task needs a title." }, 422);
      const by = String(body.handle ?? "user");
      const key = typeof body.key === "string" && body.key ? body.key : `work/${slug(title)}`;
      if (fx.memories.some((m) => m.key === key)) return json({ detail: `${key} already exists` }, 409);
      const assignee = typeof body.assignee === "string" && body.assignee ? body.assignee.replace(/^@/, "") : null;
      const kind = key.startsWith("decisions/") ? "decision" : "action";
      const parent = typeof body.parent === "string" && body.parent ? body.parent : null;
      if (parent && !fx.memories.some((m) => m.key === parent)) {
        return json({ detail: `No task '${parent}' to be part of.` }, 404);
      }
      const row: MockMemory = {
        key,
        value: title,
        content_text: title,
        meta: { kind, status: "open", ...(assignee ? { assignee } : {}), ...(parent ? { "part-of": parent } : {}) },
        created_by: by,
        updated_by: by,
        version: 1,
        updated_at: new Date().toISOString(),
        episode: `urn:mycelium:episode:${roomName}:${stableUuid(`${roomName}/${key}/${Date.now()}`).replace(/-/g, "").slice(0, 8)}`,
      };
      fx.memories.push(row);
      publish(roomName, memoryChangedFrame(key, 1, by));
      publishNotice(fx, roomName, {
        subkind: "filed", key, title: title.split("\n")[0], episode: row.episode, by, kind, for: assignee ?? undefined,
      });
      if (isDemoScenario()) demoOnTask(fx, roomName, row);
      if (isLearnScenario()) learnOnTask(fx, roomName, row);
      return json(memoryRead(roomName, row), 201);
    }

    case "subagents":
      return method === "GET" && sub.length === 1 ? json(fx.subagents ?? []) : null;

    case "knowledge":
      return method === "GET" && sub.length === 1 ? json(mockKnowledgeWire(roomName)) : null;

    case "threads": {
      if (method !== "POST") return null;
      const body = await readJson(req);
      const by = String(body.handle ?? "user");
      // POST /threads/{key}/task — a task filed from a thread, pointing back
      // at it (`relates-to`); one that has a task answers with it.
      if (sub.length > 2 && sub[sub.length - 1] === "task") {
        const threadKey = sub.slice(1, -1).map(decodeURIComponent).join("/");
        const thread = fx.memories.find((m) => m.key === threadKey);
        if (!thread) return notFound(`thread ${threadKey} not found (mock)`);
        const made = fx.memories.find((m) => m.key.startsWith("work/") && m.meta?.["relates-to"] === threadKey);
        if (made) return json(memoryRead(roomName, made), 200);
        const title = memText(thread).split("\n")[0] || threadKey;
        const row: MockMemory = {
          key: `work/${slug(title)}`,
          value: `${title}\n\nFrom the thread [[${threadKey}]].`,
          meta: { kind: "action", status: "open", "relates-to": threadKey },
          created_by: by,
          updated_by: by,
          version: 1,
          updated_at: new Date().toISOString(),
          episode: `urn:mycelium:episode:${roomName}:${stableUuid(`${roomName}/work/${title}/${Date.now()}`).replace(/-/g, "").slice(0, 8)}`,
        };
        fx.memories.push(row);
        publish(roomName, memoryChangedFrame(row.key, 1, by));
        return json(memoryRead(roomName, row), 201);
      }
      // POST /threads — a thread started from a message in the channel: a
      // `threads/` memory naming the message, named after its first line, with
      // a thread of its own like a task's, and on no board, so no `filed` notice.
      if (sub.length !== 1) return null;
      const from = String(body.from ?? "");
      const existing = fx.memories.find((m) => m.key.startsWith("threads/") && m.meta?.from === from);
      if (existing) return json(memoryRead(roomName, existing), 200);
      const message = fx.messages.find((m) => m.id === from && !m.episode);
      if (!message) return notFound(`No message ${from} in the channel to start a thread from (mock)`);
      const line = message.content.split("\n").find((l) => l.trim())?.trim() ?? "Thread";
      const title = line.length > 80 ? `${line.slice(0, 80).replace(/\s+\S*$/, "")}…` : line;
      let key = `threads/${slug(title)}`;
      for (let n = 2; fx.memories.some((m) => m.key === key); n++) key = `threads/${slug(title)}-${n}`;
      const row: MockMemory = {
        key,
        value: title,
        content_text: title,
        meta: { from },
        created_by: by,
        updated_by: by,
        version: 1,
        updated_at: new Date().toISOString(),
        episode: `urn:mycelium:episode:${roomName}:${stableUuid(`${roomName}/${key}/${Date.now()}`).replace(/-/g, "").slice(0, 8)}`,
      };
      fx.memories.push(row);
      publish(roomName, memoryChangedFrame(key, 1, by));
      return json(memoryRead(roomName, row), 201);
    }

    case "fields": {
      // POST /fields — a row's frontmatter, merged (a board action or an edit).
      if (sub.length !== 1 || method !== "POST") return null;
      const body = await readJson(req);
      const key = String(body.key ?? "");
      const row = fx.memories.find((m) => m.key === key);
      if (!row) return notFound(`memory ${key} not found (mock)`);
      const fields = (body.fields ?? {}) as Record<string, unknown>;
      const by = String(body.handle ?? "user");
      // A write made at a version that's no longer current is refused, as
      // the hub's is: the writer re-reads and looks again.
      if (typeof body.base_version === "number" && body.base_version !== row.version) {
        return json({ detail: `memory ${key} is at version ${row.version}, not ${body.base_version}` }, 409);
      }
      row.meta = { ...(row.meta ?? {}), ...fields };
      row.version += 1;
      row.updated_at = new Date().toISOString();
      row.updated_by = by;
      publish(roomName, memoryChangedFrame(key, row.version, by));
      if (fields.status === "resolved") {
        publishNotice(fx, roomName, { subkind: "resolved", key, title: memText(row).split("\n")[0], episode: row.episode, by });
      }
      return json({ key, fields, version: row.version });
    }

    case "assignments": {
      // POST /assignments/{claim|release|resolve} — who holds a row.
      const action = sub[1];
      if (sub.length !== 2 || method !== "POST" || !["claim", "release", "resolve"].includes(action)) return null;
      const body = await readJson(req);
      const key = String(body.key ?? "");
      const row = fx.memories.find((m) => m.key === key);
      if (!row) return notFound(`memory ${key} not found (mock)`);
      const by = String(body.handle ?? "user");
      const at = new Date().toISOString();
      const patch: Record<string, unknown> =
        action === "claim"
          ? { assignment: "held", owner: `@${by}`, claimed_at: at, ttl_minutes: 120 }
          : action === "release"
            ? { assignment: "released", owner: null, claimed_at: null }
            : { assignment: "resolved", status: "resolved" };
      row.meta = { ...(row.meta ?? {}), ...patch };
      row.version += 1;
      row.updated_at = at;
      row.updated_by = by;
      publish(roomName, memoryChangedFrame(key, row.version, by));
      const subkind = action === "claim" ? "claimed" : action === "release" ? "released" : "resolved";
      publishNotice(fx, roomName, { subkind, key, title: memText(row).split("\n")[0], episode: row.episode, by });
      const meta = row.meta as Record<string, unknown>;
      return json({
        key,
        assignment: meta.assignment,
        owner: meta.owner ?? null,
        claimed_at: meta.claimed_at ?? null,
        ttl_minutes: meta.ttl_minutes ?? null,
        freshness: action === "claim" ? "fresh" : null,
        version: row.version,
        assignment_note: null,
        assignment_note_by: null,
      });
    }

    case "engines": {
      // POST /engines — an engine the hub runs, registered as its manifest.
      if (sub.length !== 1 || method !== "POST") return null;
      const body = await readJson(req);
      const handle = String(body.handle ?? "").trim().toLowerCase();
      const kind = String(body.kind ?? "");
      if (!/^[a-z0-9][a-z0-9_-]*$/.test(handle)) return json({ detail: "Handle must be a lowercase slug." }, 422);
      if (!kind) return json({ detail: "An engine needs a kind." }, 422);
      if (kind === "aligner") {
        return json(
          {
            detail:
              "The aligner was retired, so nothing started. To work it out in a task, run a conductor flow there, " +
              "like `mycelium board coordinate <row> conductor \"review …\"`.",
          },
          422,
        );
      }
      const key = `agents/${handle}`;
      if (fx.memories.some((m) => m.key === key)) return json({ detail: `@${handle} is already in ${roomName}` }, 409);
      const by = String(body.created_by ?? "user");
      const description = String(body.description ?? "");
      fx.memories.push({
        key,
        value: `adapter: engine\nkind: ${kind}\ndescription: "${description}"\n`,
        created_by: by,
        version: 1,
        updated_at: new Date().toISOString(),
      });
      fx.presence = [...(fx.presence ?? []).filter((p) => p.handle !== handle), { handle, kind: "lease", last_seen: new Date().toISOString() }];
      publish(roomName, memoryChangedFrame(key, 1, by));
      return json(
        {
          handle, adapter: "engine", kind, description, cwd: null, owner: by, team: null, allow_from: [],
          a2a_card: null, a2a_endpoint: null, a2a_skills: [], runner: null, framework: null,
        },
        201,
      );
    }

    case "invites": {
      // POST /invites — a join code for an agent, added to the room if new.
      if (sub.length !== 1 || method !== "POST") return null;
      const body = await readJson(req);
      const handle = String(body.handle ?? "").trim().replace(/^@/, "").toLowerCase();
      if (!/^[a-z0-9][a-z0-9_-]*$/.test(handle)) return json({ detail: "Handle must be a lowercase slug." }, 422);
      const key = `agents/${handle}`;
      const by = String(body.created_by ?? "user");
      if (!fx.memories.some((m) => m.key === key)) {
        fx.memories.push({
          key,
          value: `adapter: claude_code\nframework: external\nowner: ${by}\n`,
          created_by: by,
          version: 1,
          updated_at: new Date().toISOString(),
        });
        publish(roomName, memoryChangedFrame(key, 1, by));
      }
      const minutes = Number(body.ttl_minutes ?? 10);
      const expires = new Date(Date.now() + minutes * 60_000).toISOString();
      return json({ code: "k7mq-2xpa-9vtd", room: roomName, handle, expires_at: expires }, 201);
    }

    case "agents": {
      // POST /agents/draft-notes — the hub's model expanding a brief; here a
      // canned expansion that keeps what was typed.
      if (sub[1] === "draft-notes" && method === "POST") {
        const body = await readJson(req);
        const brief = String(body.brief ?? "").trim();
        if (!brief) return json({ detail: "Say what the agent is for first." }, 422);
        return json({ notes: mockNotesDraft(brief, fx) });
      }
      // GET /agents/running — the room's agents on connected machines, no numbers.
      if (sub[1] === "running" && sub.length === 2 && method === "GET") {
        return json(mockAgentsRunning(roomName));
      }
      // POST /agents/{handle}/pause|resume|stop|start|keep — for its owner only.
      if (sub.length === 3 && ["pause", "resume", "stop", "start", "keep"].includes(sub[2]) && method === "POST") {
        const body = await readJson(req);
        const by = String(body.by ?? "").replace(/^@/, "").toLowerCase();
        const handle = decodeURIComponent(sub[1]);
        const listed = mockRunningControl(roomName, handle, sub[2], by, body.keep as boolean | undefined);
        if (listed) return listed;
        if (sub[2] === "start" || sub[2] === "keep") return json({ detail: `No machine has @${handle}.` }, 409);
        return controlOne(fx, roomName, handle, sub[2], by);
      }
      // POST /agents/{handle}/rename — one a machine runs waits for a yes
      // there (the job is queued, nothing moves); any other is renamed at once,
      // its memories moving to the new handle as the hub does.
      if (sub.length === 3 && sub[2] === "rename" && method === "POST") {
        const old = decodeURIComponent(sub[1]);
        const to = String((await readJson(req)).to ?? "").replace(/^@/, "");
        const base = `agents/${old}`;
        if (!fx.memories.some((m) => m.key === base)) return json({ detail: `No agent @${old} in ${roomName}.` }, 404);
        if (!/^[a-z0-9][a-z0-9._@-]*$/.test(to)) return json({ detail: "That isn't a handle." }, 422);
        if (fx.memories.some((m) => m.key === `agents/${to}`)) {
          return json({ detail: `@${to} is already a member of ${roomName}.` }, 409);
        }
        const on = runnerAgentOf(roomName, old)?.runner ?? null;
        if (on) {
          const job = queueJob(on, "rename", { room: roomName, handle: old, to });
          return json({ handle: to, was: old, pending: true, memories: [], rows: [], restart_runner: on, restart_job: job.id });
        }
        const moved: string[] = [];
        for (const m of fx.memories) {
          if (m.key === base || m.key.startsWith(`${base}/`)) {
            m.key = `agents/${to}${m.key.slice(base.length)}`;
            moved.push(m.key);
          }
        }
        return json({ handle: to, was: old, pending: false, memories: moved, rows: [], restart_runner: null, restart_job: null });
      }
      // Agents are `agents/<handle>` memories whose body is a YAML manifest —
      // the same projection the backend's agents route does.
      if (method !== "GET") return null;
      const agents = fx.memories
        .filter((m) => m.key.startsWith("agents/") && !m.key.slice(7).includes("/"))
        .map((m) => {
          const manifest = manifestText(m);
          return {
            handle: m.key.slice(7),
            adapter: /adapter:\s*(\S+)/.exec(manifest)?.[1] ?? "claude_code",
            kind: /kind:\s*(\S+)/.exec(manifest)?.[1] ?? null,
            description: /description:\s*"?([^"\n]*)"?/.exec(manifest)?.[1] ?? "",
            cwd: null,
            owner: /owner:\s*@?(\S+)/.exec(manifest)?.[1] ?? null,
            team: /team:\s*(\S+)/.exec(manifest)?.[1] ?? null,
            allow_from: [],
            a2a_card: /a2a_card:\s*(\S+)/.exec(manifest)?.[1] ?? null,
            a2a_endpoint: /a2a_endpoint:\s*(\S+)/.exec(manifest)?.[1] ?? null,
            a2a_skills:
              /a2a_skills:\s*\[([^\]]*)\]/
                .exec(manifest)?.[1]
                .split(",")
                .map((s) => s.trim())
                .filter(Boolean) ?? [],
            runner: runnerAgentOf(roomName, m.key.slice(7))?.runner ?? null,
            framework: runnerAgentOf(roomName, m.key.slice(7))?.framework ?? null,
          };
        });
      // An agent started from the app is registered by the hub; the fixtures
      // don't carry its manifest, so it is listed from the machine instead.
      const listed = new Set(agents.map((a) => a.handle));
      for (const l of launchedHandles(roomName)) {
        if (listed.has(l.handle)) continue;
        agents.push({
          handle: l.handle,
          adapter: "claude_code",
          kind: null,
          description: "",
          cwd: null,
          owner: "operator",
          team: null,
          allow_from: [],
          a2a_card: null,
          a2a_endpoint: null,
          a2a_skills: [],
          runner: l.runner,
          framework: l.framework,
        });
      }
      return json(agents);
    }

    case "protocols": {
      // GET /protocols — the flows a conductor summon can name, as the
      // backend's built-ins describe them. Mock rooms write no protocols/.
      if (sub.length !== 1 || method !== "GET") return null;
      return json(MOCK_PROTOCOLS);
    }

    case "mentions": {
      // GET /mentions/groups — who `@here` and `@all` reach. Agents are the
      // room's non-engine `agents/` memories, people whoever else has posted;
      // `@here` in a thread is whoever posted in it. The sender is left out.
      if (sub[1] !== "groups" || method !== "GET") return null;
      const url = new URL(req.url);
      const episode = url.searchParams.get("episode");
      const sender = (url.searchParams.get("sender") ?? "").toLowerCase();
      // An engine that only posts (the conductor's lines) has no manifest here.
      const engines = new Set<string>(["conductor", "verifier", "synthesizer"]);
      const agents = new Set<string>();
      for (const m of fx.memories) {
        if (!m.key.startsWith("agents/") || m.key.slice(7).includes("/")) continue;
        (/adapter:\s*engine/.test(manifestText(m)) ? engines : agents).add(m.key.slice(7));
      }
      const status = (h: string) => {
        const s = fx.presence?.find((p) => p.handle === h)?.status;
        return s === "working" || s === "blocked" ? s : agents.has(h) ? "idle" : null;
      };
      const lastPost = new Map<string, string>();
      const everyone = new Set<string>(agents);
      for (const msg of fx.messages) {
        const h = msg.sender_handle;
        if (engines.has(h) || !h) continue;
        everyone.add(h);
        if (episode && msg.episode === episode && (lastPost.get(h) ?? "") < msg.created_at) lastPost.set(h, msg.created_at);
      }
      const read = (h: string, inThread: boolean) => ({
        handle: h,
        kind: agents.has(h) ? "agent" : "person",
        status: status(h),
        posted_at: inThread ? (lastPost.get(h) ?? null) : null,
        role: inThread ? "posted" : null,
      });
      const all = [...everyone].filter((h) => h.toLowerCase() !== sender).map((h) => read(h, false));
      const here = episode
        ? [...lastPost.keys()].filter((h) => h.toLowerCase() !== sender).map((h) => read(h, true))
        : all;
      return json({ here: { count: here.length, members: here }, all: { count: all.length, members: all } });
    }

    case "uploads":
      return handleUploads(req, roomName, fx, sub);

    case "verifier":
      return handleVerifierFlags(req, roomName, fx, sub);

    case "schedules": {
      // The room's schedules, from the fixture; writes are session-local.
      const list = (fx.schedules ??= []);
      const name = sub[1] ? decodeURIComponent(sub[1]) : null;
      const found = name ? list.find((s) => s.name === name) : undefined;
      const read = (s: Schedule) => ({ ...s, history: s.history ?? [] });
      if (!name) {
        if (method === "GET") {
          return json({ schedules: list.map(read), total: list.length, checks: MOCK_SCHEDULE_CHECKS });
        }
        if (method !== "POST") return null;
        const body = await readJson(req);
        const now = new Date().toISOString();
        const made: Schedule = {
          name: String(body.name ?? ""),
          owner: String(body.owner ?? "").replace(/^@/, ""),
          every: (body.every as string | undefined) ?? null,
          cron: (body.cron as string | undefined) ?? null,
          prompt: String(body.prompt ?? ""),
          check: String(body.check ?? "always"),
          task: (body.task as string | undefined) ?? null,
          state: "active",
          paused: false,
          created_by: String(body.created_by ?? "web-ui"),
          created_at: now,
          updated_by: String(body.created_by ?? "web-ui"),
          updated_at: now,
          expires_at: new Date(Date.now() + 7 * 86_400_000).toISOString(),
          next_run: new Date(Date.now() + 30 * 60_000).toISOString(),
          last_run: null,
          last_result: null,
          runs: 0,
          wakes: 0,
          quiet: 0,
          history: [],
        };
        list.push(made);
        return json(read(made), 201);
      }
      if (!found) return notFound(`schedule ${name} not found (mock)`);
      if (sub[2] === "run" && method === "POST") {
        const body = await readJson(req);
        const run: ScheduleRun = {
          at: new Date().toISOString(),
          result: body.wake ? "woke" : "quiet",
          trigger: "manual",
          missed: 0,
          found: [],
          found_total: 0,
          detail: null,
        };
        found.history = [run, ...(found.history ?? [])];
        found.last_run = run.at;
        found.last_result = run.result;
        found.runs = (found.runs ?? 0) + 1;
        if (run.result === "woke") found.wakes = (found.wakes ?? 0) + 1;
        else found.quiet = (found.quiet ?? 0) + 1;
        return json(run);
      }
      if (sub.length !== 2) return null;
      if (method === "GET") return json(read(found));
      if (method === "DELETE") {
        list.splice(list.indexOf(found), 1);
        return new Response(null, { status: 204 });
      }
      if (method !== "PATCH") return null;
      const body = await readJson(req);
      const by = typeof body.updated_by === "string" && body.updated_by ? body.updated_by : "unknown";
      const at = new Date().toISOString();
      if (typeof body.paused === "boolean" && body.paused !== found.paused) {
        found.paused = body.paused;
        found.state = body.paused ? "paused" : "active";
        found.paused_by = body.paused ? by : null;
        found.paused_at = body.paused ? at : null;
      }
      if (body.renew) found.expires_at = new Date(Date.now() + 7 * 86_400_000).toISOString();
      for (const field of ["every", "cron", "prompt", "check", "task"] as const) {
        if (typeof body[field] === "string") found[field] = body[field] as string;
      }
      if (typeof body.every === "string") found.cron = null;
      if (typeof body.cron === "string") found.every = null;
      found.updated_by = by;
      found.updated_at = at;
      return json(read(found));
    }

    case "skills": {
      // GET /skills — the composer's `/` autocomplete. A skill is a `skills/…`
      // memory promoted, so this is the same projection the backend's skills
      // route makes: the name is the key past the prefix, the one-line
      // description is frontmatter, the body is what follows it. Served here
      // so a mock room never falls through to a real backend (#755).
      if (sub.length !== 1 || method !== "GET") return null;
      const skills = fx.memories
        .filter((m) => m.key.startsWith("skills/"))
        .map((m) => {
          const text = manifestText(m);
          const fm = /^---\n([\s\S]*?)\n---\n?/.exec(text);
          const description = fm ? /^description:\s*"?(.*?)"?\s*$/m.exec(fm[1])?.[1] ?? "" : "";
          const body = fm ? text.slice(fm[0].length).replace(/^\n+/, "") : text;
          const updated = m.updated_at ?? MOCK_EPOCH;
          return {
            name: m.key.slice("skills/".length),
            description,
            body,
            tags: m.tags ?? null,
            created_by: m.created_by,
            updated_by: m.updated_by ?? null,
            version: m.version,
            created_at: updated,
            updated_at: updated,
          };
        });
      return json({ skills, total: skills.length });
    }

    case "a2a": {
      // GET /a2a/state — the bridge strip on the room's settings page. A room with no
      // bridge answers with an empty one, exactly like the backend does.
      if (sub[1] !== "state" || method !== "GET") return null;
      return json(fx.a2a ?? emptyBridge(roomName));
    }

    case "links": {
      if (method !== "GET") return null;
      const graph = fx.links ?? EMPTY_GRAPH;
      // GET /links/graph — the whole room, for the full-page graph view (#599).
      if (sub[1] === "graph") return json(graph);
      // GET /links/integrity — derived from the same edge list rather than
      // hand-written, so a fixture can't claim a room is clean while its graph
      // shows a break.
      if (sub[1] === "integrity") {
        return json({
          broken: graph.edges
            .filter((e) => !e.resolved)
            .map((e) => linkRead(e, { source: e.source })),
          // Sorted, like the backend's `integrity()`, so a consumer that ever
          // relies on the order sees the same thing here as in production.
          // orphan = inbound===0 AND outbound===0 (fully isolated)
          // root   = inbound===0 AND outbound>0  (entry point)
          // leaf   = inbound>0  AND outbound===0 (dead end)
          orphans: graph.nodes.filter((n) => n.inbound === 0 && n.outbound === 0).map((n) => n.key).sort(),
          roots: graph.nodes.filter((n) => n.inbound === 0 && n.outbound > 0).map((n) => n.key).sort(),
          leaves: graph.nodes.filter((n) => n.inbound > 0 && n.outbound === 0).map((n) => n.key).sort(),
          total_memories: graph.nodes.length,
          total_links: graph.edges.length,
        });
      }
      // GET /links/expand?key=... — depth-1 transclusion, mirroring the
      // backend: a marker expands only when its target exists, and is left
      // exactly as written when it doesn't.
      if (sub[1] === "expand") {
        const key = searchParams.get("key");
        const source = fx.memories.find((m) => m.key === key);
        if (!key || !source) return json({ key: key ?? "", rendered: "", expansions: [], found: false });
        const expansions: Array<{ raw: string; target: string; resolved: boolean }> = [];
        const rendered = (source.content_text ?? "").replace(/!\[\[([^\]]+)\]\]/g, (raw, target: string) => {
          const embedded = fx.memories.find((m) => m.key === target);
          expansions.push({ raw, target, resolved: Boolean(embedded) });
          return embedded?.content_text ?? raw;
        });
        return json({ key, rendered, expansions, found: true });
      }
      // GET /links?key=... — one memory's outbound links + backlinks (#611),
      // read off the same edge list the graph draws from.
      const key = searchParams.get("key");
      if (!key) return notFound("missing key (mock)");
      const outbound: MemoryLink[] = graph.edges
        .filter((e) => e.source === key)
        .map((e) => linkRead(e, { source: null }));
      const backlinks: MemoryLink[] = graph.edges
        .filter((e) => e.target === key && e.resolved)
        .map((e) => linkRead(e, { source: e.source }));
      return json({ key, outbound, backlinks });
    }

    case "members": {
      // The room's people, as the hub seeds a room that predates its list: the
      // owner, agent owners, posters and whoever is present, kept only when
      // they have a user record and aren't an agent here. Removals last for
      // the session.
      const removed = REMOVED_PEOPLE.get(roomName) ?? new Set<string>();
      if (sub[1] && method === "DELETE") {
        const handle = decodeURIComponent(sub[1]).toLowerCase();
        removed.add(handle);
        REMOVED_PEOPLE.set(roomName, removed);
        return new Response(null, { status: 204 });
      }
      if (sub[1] || method !== "GET") return null;
      const manifests = fx.memories.filter((m) => m.key.startsWith("agents/") && !m.key.slice(7).includes("/"));
      const agentList = manifests.map((m) => {
        const manifest = manifestText(m);
        return {
          handle: m.key.slice(7),
          owner: /owner:\s*@?(\S+)/.exec(manifest)?.[1] ?? null,
          engine: /adapter:\s*engine/.test(manifest),
        };
      });
      const agentHandles = new Set(agentList.map((a) => a.handle.toLowerCase()));
      const candidates = [
        fx.room.owner,
        ...agentList.map((a) => a.owner),
        ...fx.messages.map((m) => m.sender_handle),
        ...(fx.presence ?? []).map((p) => p.handle),
      ];
      const people = [
        ...new Set(candidates.filter((h): h is string => !!h).map((h) => h.toLowerCase())),
      ]
        .filter((h) => MOCK_USERS.has(h) && !agentHandles.has(h) && !removed.has(h))
        .map((handle) => ({ handle, joined_at: fx.room.created_at, via: "seeded" as const }));
      const known = new Set([...agentHandles, ...people.map((p) => p.handle)]);
      const present = new Set((fx.presence ?? []).map((p) => p.handle.toLowerCase()));
      const holding = new Set(
        fx.memories
          .map((m) => (typeof m.meta?.assignee === "string" ? m.meta.assignee.replace(/^@/, "").toLowerCase() : ""))
          .filter(Boolean),
      );
      const others = [...new Set([...present, ...holding])]
        .filter((h) => !known.has(h))
        .sort()
        .map((handle) => ({ handle, holds_task: holding.has(handle), present: present.has(handle) }));
      const entry = ({ handle, owner }: { handle: string; owner: string | null }) => ({ handle, owner });
      return json({
        people,
        agents: agentList.filter((a) => !a.engine).map(entry),
        engines: agentList.filter((a) => a.engine).map(entry),
        others,
      });
    }

    case "sessions": {
      // Presence: a room's fixture may name resident members (no agents run
      // here to report them), which the board projects into resident rows.
      if (sub[1] === "members" && method === "GET") {
        return json({
          members: fx.presence ?? [],
          floors: fx.floors ?? [],
          subscriptions: fx.subscriptions ?? [],
          paused: pausedIn(roomName),
        });
      }
      return null;
    }

    case "episodes": {
      // GET /episodes/:shortId
      if (sub[1] && method === "GET") {
        const detail = fx.episodeDetails[decodeURIComponent(sub[1])];
        return detail ? json(detail) : notFound("episode not found (mock)");
      }
      if (method === "GET") return json({ episodes: fx.episodes });
      return null;
    }

    default:
      return null;
  }
}

// ── /api/search ───────────────────────────────────────────────────────────────

/**
 * A fixture-backed stand-in for the backend's cross-entity search.
 *
 * It follows the same grammar (`#room`, `@handle`, `<type>:`, `kind:`) and
 * returns the same shape, so the search surface can be designed against every
 * result type with no hub. The scoring is deliberately cruder than the real
 * thing — substring hits, no embeddings — since what it exists to exercise is
 * the surface, not the ranking.
 */
const TYPE_TOKENS: Record<string, SearchResultType> = {
  memory: "memory", memories: "memory", mem: "memory",
  episode: "episode", episodes: "episode", ep: "episode",
  message: "message", messages: "message", msg: "message",
  room: "room", rooms: "room",
  agent: "agent", agents: "agent",
};

function mockSearch(raw: string, limit: number) {
  const rooms: string[] = [];
  const actors: string[] = [];
  const types: SearchResultType[] = [];
  const kinds: string[] = [];
  const words: string[] = [];

  for (const token of raw.split(/\s+/).filter(Boolean)) {
    if (token.startsWith("#") && token.length > 1) { rooms.push(token.slice(1).toLowerCase()); continue; }
    if (token.startsWith("@") && token.length > 1) { actors.push(token.slice(1).toLowerCase()); continue; }
    const at = token.indexOf(":");
    if (at > 0) {
      const prefix = token.slice(0, at).toLowerCase();
      const restText = token.slice(at + 1);
      if (prefix === "kind") { if (restText) kinds.push(restText.toLowerCase()); continue; }
      if (prefix in TYPE_TOKENS) {
        types.push(TYPE_TOKENS[prefix]);
        if (restText) words.push(restText.toLowerCase());
        continue;
      }
    }
    words.push(token.toLowerCase());
  }

  const scope = { text: words.join(" "), rooms, actors, types, kinds };
  const wants = (t: SearchResultType) => types.length === 0 || types.includes(t);
  const inScope = (room: string) => rooms.length === 0 || rooms.includes(room);
  const byActor = (...handles: (string | null | undefined)[]) =>
    actors.length === 0 || handles.some((h) => h && actors.includes(h.replace(/^@/, "").toLowerCase()));

  // Every term must land somewhere, and the label is worth more than the body.
  const score = (label: string, body: string): number => {
    if (words.length === 0) return 0.2;
    let total = 0;
    for (const w of words) {
      if (label.toLowerCase() === w) total += 3;
      else if (label.toLowerCase().includes(w)) total += 2;
      else if (body.toLowerCase().includes(w)) total += 1;
    }
    return total / (3 * words.length);
  };

  const hits: SearchHit[] = [];
  const push = (hit: SearchHit) => { if (hit.score > 0) hits.push(hit); };

  for (const fx of Object.values(ROOM_FIXTURES)) {
    const room = fx.room.name;
    if (!inScope(room)) continue;

    // A room has no kind and no author, so either scope rules it out.
    if (wants("room") && actors.length === 0 && kinds.length === 0) {
      push({ type: "room", room, id: room, title: room, subtitle: fx.room.mas_id ?? "",
        snippet: "", kind: null, timestamp: fx.room.created_at, score: score(room, "") });
    }

    if (wants("memory")) {
      for (const m of fx.memories) {
        if (!byActor(m.updated_by, m.created_by)) continue;
        const text = memText(m);
        // A memory's kind is its namespace, matching the backend.
        const namespace = m.key.includes("/") ? m.key.slice(0, m.key.lastIndexOf("/")) : "";
        if (kinds.length && !kinds.includes(namespace.toLowerCase())) continue;
        push({ type: "memory", room, id: m.key, title: m.key,
          subtitle: namespace ? `${room} · ${namespace}` : room, snippet: text.slice(0, 160),
          kind: namespace || null, timestamp: m.updated_at ?? "", score: score(m.key, text) });
      }
    }

    if (wants("episode")) {
      for (const ep of fx.episodes) {
        const state = ep.subkind ?? ep.outcome;
        if (kinds.length && !kinds.includes(state.toLowerCase())) continue;
        if (!byActor(...ep.participants)) continue;
        push({ type: "episode", room, id: ep.short_id, title: `episode ${ep.short_id}`,
          subtitle: `${room} · ${state} · ${ep.message_count} msg`, snippet: ep.participants.join(", "),
          kind: state, timestamp: ep.updated_at, score: score(ep.short_id, `${ep.topic} ${state} ${ep.participants.join(" ")}`) });
      }
    }

    if (wants("message")) {
      for (const msg of fx.messages) {
        // Only what was said, as on the hub: a memory write or a consensus is
        // a record whose content is an envelope, never a message hit.
        if (!CHAT_TYPES.has(msg.message_type)) continue;
        if (!byActor(msg.sender_handle, msg.recipient_handle)) continue;
        if (kinds.length && !kinds.includes(msg.message_type.toLowerCase())) continue;
        push({ type: "message", room, id: msg.id, title: msg.content.slice(0, 160),
          subtitle: `${room} · @${msg.sender_handle}`, snippet: msg.content.slice(0, 160),
          kind: msg.message_type, timestamp: msg.created_at, score: score(msg.sender_handle, msg.content) });
      }
    }

    if (wants("agent")) {
      for (const m of fx.memories.filter((x) => x.key.startsWith("agents/"))) {
        const handle = m.key.slice("agents/".length);
        if (handle.includes("/")) continue;
        if (actors.length && !actors.includes(handle.toLowerCase())) continue;
        // An agent's kind is its engine kind, falling back to its adapter.
        const manifest = manifestText(m);
        const adapter = /adapter:\s*(\S+)/.exec(manifest)?.[1] ?? "claude_code";
        if (kinds.length && !kinds.includes(adapter.toLowerCase())) continue;
        push({ type: "agent", room, id: handle, title: handle, subtitle: `${room} · ${adapter}`,
          snippet: manifest, kind: adapter, timestamp: "", score: score(handle, manifest) });
      }
    }
  }

  const counts: Record<string, number> = {};
  for (const hit of hits) counts[hit.type] = (counts[hit.type] ?? 0) + 1;
  hits.sort((a, b) => b.score - a.score || b.timestamp.localeCompare(a.timestamp));

  return { query: raw, scope, results: hits.slice(0, limit), counts };
}
