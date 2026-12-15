// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * Mock runners: one connected machine, and a job queue that moves by itself.
 *
 * A real job waits for the machine to pick it up and then runs; here a job's
 * status is read off its age (queued, then running, then done), so the app
 * shows the same progression without a runner. Finishing a launch puts the
 * agent on the machine and in the room's roster; finishing a stop marks it
 * stopped. A second machine, a remote Mac mini, is paired with a
 * device; pairing this browser with it (any well-formed code) adds another.
 */

import { DEMO_PERSON, isDemoScenario } from "./demo";
import { LEARN_PERSON, LEARN_ROOTS, isLearnScenario } from "./learn";
import type {
  AgentSessionSummary,
  Framework,
  MachineAgent,
  MachineProblem,
  MachineReport,
  Runner,
  RunnerAgent,
  RunnerJob,
  RunnerJobKind,
  RunnerPairing,
} from "@/lib/api";

const iso = (minutesAgo: number) => new Date(Date.now() - minutesAgo * 60_000).toISOString();

/**
 * A machine's worth of earlier sessions: a couple of hundred across ten
 * folders, newest first, the way someone who uses an agent CLI every day has
 * them. Some were started for room members who have since been removed. Like
 * the real scan, they carry no titles: only the desktop app on the machine
 * reads those.
 */
function mockSessions(): AgentSessionSummary[] {
  const folders = [
    ["transit", ["main", "fix/ignore-scripts", "ci/npm-ci", "fix/sunday-service"]],
    ["departures", ["main", "feat/stop-times-local", "fix/safari-17"]],
    ["exporter", ["main", "feat/detours", "fix/feed-timezone"]],
    ["gtfs-tools", ["main", "feat/validate-calendar"]],
    ["rider-app", ["main", "feat/old-stop-names"]],
    ["design-system", ["main"]],
    ["ops", ["main", "chore/node-24"]],
    ["backups", ["main"]],
    ["route-maps", ["main", "feat/route-9"]],
    ["notes", [null]],
  ] as const;
  // Members no room has any more, which the runner once started.
  const removed = [
    { room: "dependencies", handle: "scout" },
    { room: "dependencies", handle: "npm-ci" },
    { room: "timetable", handle: "copywriter" },
  ];
  const out: AgentSessionSummary[] = [];
  let minutes = 20;
  for (let i = 0; i < 214; i++) {
    const [folder, branches] = folders[(i * 7 + (i % 3)) % folders.length];
    out.push({
      id: `s${(i * 2654435761 >>> 0).toString(16).padStart(8, "0")}`,
      folder: `/Users/beth/code/${folder}`,
      last_used: iso(minutes),
      branch: branches[i % branches.length],
      member: i % 9 === 4 ? removed[Math.floor(i / 9) % removed.length] : null,
    });
    minutes += 25 + ((i * 53) % 400);
  }
  return out;
}

const FRAMEWORKS: Framework[] = [
  {
    id: "claude",
    name: "Claude Code",
    command: "claude",
    path: "/Users/beth/.local/bin/claude",
    version: "2.4.1",
    installed: true,
    launchable: true,
    note: null,
    sessions: mockSessions(),
  },
  {
    id: "opencode",
    name: "opencode",
    command: "opencode",
    path: "/opt/homebrew/bin/opencode",
    version: "0.9.3",
    installed: true,
    launchable: true,
    note: null,
  },
  // Kinds herdr can start that a real shell on the machine didn't find.
  {
    id: "codex",
    name: "Codex CLI",
    command: "codex",
    path: null,
    version: null,
    installed: false,
    launchable: true,
    note: null,
  },
  {
    id: "gemini",
    name: "Gemini CLI",
    command: "gemini",
    path: null,
    version: null,
    installed: false,
    launchable: true,
    note: null,
  },
  {
    id: "cursor",
    name: "Cursor CLI",
    command: "cursor-agent",
    path: null,
    version: null,
    installed: false,
    launchable: true,
    note: null,
  },
];

export const MOCK_RUNNER_ID = "beths-mbp";

/**
 * Every agent on the mock machine, the morning after herdr's server restarted
 * without its integrations: @updater was started again, @reviewer's and
 * @scribe's panes are open but empty, one old pane is gone, and herdr's server
 * is older than Mycelium needs.
 */
const machine: MachineReport = {
  machine: "beths-mbp",
  herdr: true,
  herdr_server: "0.8.0",
  herdr_client: "0.9.3",
  herdr_minimum: "0.9.3",
  runner: true,
  missing_integrations: ["claude", "opencode"],
  workspaces: [
    {
      id: "w3",
      label: "dependencies",
      room: "dependencies",
      agents: [
        machineAgent("updater", "dependencies", "w3:p1", "working", "claude", "/Users/beth/code/transit"),
        machineAgent("reviewer", "dependencies", "w3:p2", "stopped", "claude", "/Users/beth/code/transit"),
      ],
    },
    {
      id: "w5",
      label: "timetable",
      room: "timetable",
      agents: [
        machineAgent("scribe", "timetable", "w5:p1", "stopped", "opencode", "/Users/beth/code/departures"),
      ],
    },
    {
      id: "gone",
      label: "Panes that are gone",
      room: null,
      agents: [machineAgent("poc-review", "dependencies", "w2:pV", "gone", "claude", null)],
    },
  ],
  problems: [],
  // Two agents Beth started in herdr themselves, in no room yet.
  unenrolled: [
    {
      pane: "w6:p1",
      kind: "claude",
      state: "idle",
      folder: "/Users/beth/code/transit",
      workspace: "w6",
      workspace_label: "scratch",
      tab_label: "Lockfile",
      suggested_handle: "lockfile",
    },
    {
      pane: "w6:p2",
      kind: "codex",
      state: "working",
      folder: "/Users/beth/code/departures",
      workspace: "w6",
      workspace_label: "scratch",
      tab_label: "2",
      suggested_handle: "codex",
    },
  ],
};

function machineAgent(
  handle: string,
  room: string,
  pane: string,
  state: MachineAgent["state"],
  kind: string,
  folder: string | null,
): MachineAgent {
  const open = state !== "gone";
  const restartable = (state === "stopped" || state === "gone") && folder !== null;
  return {
    handle,
    room,
    pane,
    state,
    kind,
    folder,
    workspace: open ? pane.split(":")[0] : null,
    restores: open ? false : null,
    restartable,
    // Claude Code resumes the session herdr recorded; the others start a new one.
    resumes: restartable && kind === "claude",
  };
}

/** The problems, worked out as the runner would from the agents. */
function problemsOf(report: MachineReport): MachineProblem[] {
  const agents = report.workspaces.flatMap((w) => w.agents);
  const names = (list: MachineAgent[]) => list.map((a) => `@${a.handle}`).join(" and ");
  const out: MachineProblem[] = [];
  const stopped = agents.filter((a) => a.restartable);
  if (stopped.length > 0) {
    out.push({
      kind: "stopped",
      text: `${names(stopped)} stopped. Restarting starts ${stopped.length === 1 ? "it" : "each"} again in its folder, as itself, to catch up from the room.`,
      fix: "mycelium machine restart --all",
      handles: stopped.map((a) => a.handle),
    });
  }
  const lost = agents.filter((a) => a.state === "gone" && !a.restartable);
  if (lost.length > 0) {
    out.push({
      kind: "lost",
      text: `${names(lost)} ${lost.length === 1 ? "has" : "have"} no pane any more and nothing to restart it from. Unbinding forgets the pane. ${lost.length === 1 ? "It stays" : "They stay"} in the room.`,
      fix: "mycelium machine unbind --gone",
      handles: lost.map((a) => a.handle),
    });
  }
  const without = agents.filter((a) => a.restores === false);
  if (report.missing_integrations.length > 0) {
    out.push({
      kind: "no_restore",
      text: `If herdr restarts, ${names(without)} won't come back on their own: herdr's integration for ${report.missing_integrations.join(", ")} isn't installed (or is out of date). Installing it adds a hook to that agent CLI's own settings.`,
      fix: "mycelium machine integrations --install",
      handles: without.map((a) => a.handle),
    });
  }
  out.push({
    kind: "herdr_update",
    text: `herdr's server is ${report.herdr_server}, out of date: Mycelium needs ${report.herdr_minimum} or newer. This machine has ${report.herdr_client}, which starts when the old server stops. Restarting herdr's server stops the agents in it; those with herdr's integration come back on their own, and the rest can be restarted from here.`,
    fix: "herdr server stop",
    handles: [],
  });
  return out;
}

machine.problems = problemsOf(machine);

const runners: Runner[] = [
  {
    id: MOCK_RUNNER_ID,
    label: "beths-mbp",
    owner: "operator",
    platform: "darwin-arm64",
    version: "0.14.0",
    herdr: true,
    roots: ["/Users/beth/code/transit", "/Users/beth/code/departures"],
    frameworks: FRAMEWORKS,
    agents: [
      {
        handle: "updater",
        room: "dependencies",
        framework: "claude",
        status: "working",
        pane: "w3:p1",
        cwd: "/Users/beth/code/transit",
        started_at: iso(42),
        detail: null,
      },
      {
        handle: "reviewer",
        room: "dependencies",
        framework: "claude",
        status: "idle",
        pane: "w3:p2",
        cwd: "/Users/beth/code/transit",
        started_at: iso(40),
        detail: null,
      },
    ],
    machine,
    connected: true,
    last_seen: iso(0),
    started_at: iso(90),
  },
];

/** A remote machine: it starts what a paired device asks for without approval. */
export const MOCK_MINI_ID = "studio-mini";

if (!isDemoScenario() && !isLearnScenario()) {
  runners.push({
    id: MOCK_MINI_ID,
    label: "studio-mini",
    owner: "operator",
    platform: "darwin-arm64",
    version: "0.14.0",
    herdr: true,
    roots: ["/Users/beth/models"],
    // The same agent CLIs, with no earlier sessions on this machine.
    frameworks: FRAMEWORKS.map((f) => (f.sessions ? { ...f, sessions: [] } : f)),
    agents: [],
    pairings: [
      {
        name: "work laptop",
        key: "59802479f5b1936d",
        paired_at: iso(60 * 24 * 3),
        expires_at: new Date(Date.now() + 87 * 24 * 3_600_000).toISOString(),
        folders: ["/Users/beth/models"],
        clis: ["opencode"],
      },
    ],
    connected: true,
    last_seen: iso(0),
    started_at: iso(600),
  });
}

// The demo is recorded as Tom, on Tom's machine, before its agents exist.
if (isDemoScenario()) {
  Object.assign(runners[0], {
    label: "toms-mbp",
    owner: DEMO_PERSON.handle,
    roots: [`${DEMO_PERSON.home}/code/transit`, `${DEMO_PERSON.home}/code/departures`],
    agents: [],
  });
}

// A Learn take is recorded as Tom too, on a machine that asks before it starts
// anything (the dialog shows the yes being given).
if (isLearnScenario()) {
  Object.assign(runners[0], {
    label: "toms-mbp",
    owner: LEARN_PERSON.handle,
    roots: LEARN_ROOTS,
    agents: [],
  });
}

interface StoredJob extends Omit<RunnerJob, "status" | "updated_at"> {
  /** When the mock job settles, and how. */
  failWith: string | null;
  /** What a failed start reports: the step it stopped at, why, and its terminal. */
  failResult?: Record<string, unknown> | null;
}

const jobs: StoredJob[] = [
  {
    id: "job-0001",
    runner: MOCK_RUNNER_ID,
    kind: "launch",
    spec: { room: "dependencies", handle: "updater", framework: "claude", cwd: "/Users/beth/code/transit" },
    result: { pane: "w3:p1" },
    error: null,
    created_by: "operator",
    created_at: iso(42),
    failWith: null,
  },
  {
    id: "job-0000",
    runner: MOCK_RUNNER_ID,
    kind: "scan",
    spec: {},
    result: { frameworks: 2 },
    error: null,
    created_by: null,
    created_at: iso(90),
    failWith: null,
  },
];

let seq = 2;
const applied = new Set<string>(["job-0000", "job-0001"]);

/** Queued for the first second, running until 2.5s, then settled; a Learn
 *  take's launch waits on a yes first. */
function statusOf(job: StoredJob): RunnerJob["status"] {
  const age = Date.now() - Date.parse(job.created_at);
  if (isLearnScenario() && job.kind === "launch") {
    if (age < 1_000) return "queued";
    if (age < 3_200) return "waiting";
    if (age < 4_600) return "running";
    return job.failWith ? "failed" : "done";
  }
  if (age < 1_000) return "queued";
  if (age < 2_500) return "running";
  return job.failWith ? "failed" : "done";
}

/** Carry out what a settled job did to its machine, once. */
function settle(job: StoredJob): void {
  if (applied.has(job.id) || statusOf(job) !== "done") return;
  applied.add(job.id);
  const runner = runners.find((r) => r.id === job.runner);
  if (!runner) return;
  const spec = job.spec as Record<string, string>;
  if (job.kind === "launch") {
    runner.agents = runner.agents.filter((a) => !(a.room === spec.room && a.handle === spec.handle));
    const agent: RunnerAgent = {
      handle: spec.handle,
      room: spec.room,
      framework: spec.framework,
      status: "idle",
      pane: `w4:p${runner.agents.length + 1}`,
      cwd: spec.cwd ?? runner.roots[0] ?? null,
      started_at: new Date().toISOString(),
      detail: null,
    };
    runner.agents.push(agent);
  } else if (job.kind === "adopt") {
    const found = machine.unenrolled?.find((u) => u.pane === spec.pane);
    machine.unenrolled = machine.unenrolled?.filter((u) => u.pane !== spec.pane);
    runner.agents.push({
      handle: spec.handle,
      room: spec.room,
      framework: found?.kind ?? "claude",
      status: "idle",
      pane: spec.pane,
      cwd: found?.folder ?? null,
      started_at: new Date().toISOString(),
      detail: null,
    });
  } else if (job.kind === "stop") {
    const agent = runner.agents.find((a) => a.room === spec.room && a.handle === spec.handle);
    if (agent) agent.status = "stopped";
  } else if (job.kind === "restart") {
    const named = (job.spec as { agents?: { handle: string; room: string }[] }).agents ?? [];
    for (const a of machine.workspaces.flatMap((w) => w.agents)) {
      if (named.some((n) => n.handle === a.handle && n.room === a.room)) {
        Object.assign(a, { state: "idle", restartable: false });
      }
    }
    machine.problems = problemsOf(machine);
  } else if (job.kind === "pair") {
    const r = job.result as unknown as RunnerPairing;
    const pairing: RunnerPairing = {
      name: r.name,
      key: r.key,
      paired_at: r.paired_at,
      expires_at: r.expires_at,
      folders: r.folders,
      clis: r.clis,
    };
    runner.pairings = [...(runner.pairings ?? []).filter((p) => p.key !== pairing.key), pairing];
  }
}

/** The step a running start has reached, as a runner reports it: a terminal
 *  opened, then its shell and the agent CLI in it. */
function stepOf(job: StoredJob): Record<string, unknown> | null {
  if (job.kind !== "launch") return null;
  const age = Date.now() - Date.parse(job.created_at);
  return { step: age < 1_700 ? "terminal" : "shell" };
}

function view(job: StoredJob): RunnerJob {
  settle(job);
  const status = statusOf(job);
  const { failWith, failResult, ...rest } = job;
  const result =
    status === "failed" ? (failResult ?? rest.result) : status === "running" ? (stepOf(job) ?? rest.result) : rest.result;
  return {
    ...rest,
    status,
    result,
    error: status === "failed" ? failWith : null,
    updated_at: new Date().toISOString(),
  };
}

/**
 * How a mock start ends, read off its handle so a failure can be seen without
 * a machine: `slow-…` has a terminal whose shell never reaches a prompt, and
 * `update-…` an agent CLI stopped at an update prompt. Anything else starts.
 */
export function mockStartOutcome(
  handle: string,
  cli: string,
  machine: string,
): { failWith: string; failResult: Record<string, unknown> } | null {
  if (handle.startsWith("slow-")) {
    return {
      failWith: `${cli} couldn't start on ${machine}: the terminal opened for @${handle} didn't reach a shell prompt within 30 seconds. It's still open in herdr (pane w5:p1). When it shows a prompt, start @${handle} again: it goes back to that terminal.`,
      failResult: {
        step: "shell",
        why: "shell",
        pane: "w5:p1",
        detail: "agent target pane w5:p1 is not an available shell",
      },
    };
  }
  if (handle.startsWith("missing-")) {
    return {
      failWith: `${cli} isn't installed on ${machine}, or a new terminal window there can't find it. Install it, check that it runs in a new terminal window, then add @${handle} again.`,
      failResult: {
        step: "agent",
        why: "missing",
        pane: "w8:p1",
        screen: `beth@beths-mbp transit % opencode\nzsh: command not found: opencode\nbeth@beths-mbp transit % `,
      },
    };
  }
  if (handle.startsWith("update-")) {
    return {
      failWith: `${cli} didn't finish starting on ${machine}. Often it's waiting for an update, a sign-in or a first-run question. It's still open in herdr (pane w7:p1): answer what it shows there, then start @${handle} again.`,
      failResult: {
        step: "agent",
        why: "cli",
        pane: "w7:p1",
        screen: `A new version of ${cli} is available (1.4.0 -> 1.5.2).\n\n  1. Update now\n  2. Skip this version\n\nPress enter to continue`,
        detail: "agent target pane w7:p1 is not an available shell",
      },
    };
  }
  return null;
}

export function listRunners(): Runner[] {
  for (const j of jobs) settle(j);
  return runners.map((r) => ({ ...r, last_seen: new Date().toISOString() }));
}

/** Pair a device with the Mac mini, as its runner would once it checked the proof. */
export async function pairDevice(body: Record<string, unknown>): Promise<RunnerJob> {
  const key = (body.key ?? {}) as { x?: string; y?: string };
  const b64 = (t: string) => Uint8Array.from(atob(t.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
  const point = new Uint8Array([4, ...b64(key.x ?? ""), ...b64(key.y ?? "")]);
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", point));
  const id = Array.from(digest, (b) => b.toString(16).padStart(2, "0")).join("").slice(0, 16);
  const pairing: RunnerPairing = {
    name: String(body.name ?? "this device"),
    key: id,
    paired_at: new Date().toISOString(),
    expires_at: new Date(Date.now() + 90 * 24 * 3_600_000).toISOString(),
    folders: [],
    clis: [],
  };
  const spec = { offer: String(body.code_id ?? ""), name: pairing.name, key };
  return queueJob(MOCK_MINI_ID, "pair", spec, null, null, { label: "studio-mini", ...pairing });
}

export function getRunner(id: string): Runner | undefined {
  return listRunners().find((r) => r.id === id);
}

export function listJobs(runner: string): RunnerJob[] {
  return jobs
    .filter((j) => j.runner === runner)
    .map(view)
    .sort((a, b) => b.created_at.localeCompare(a.created_at));
}

export function getJob(runner: string, id: string): RunnerJob | undefined {
  const job = jobs.find((j) => j.runner === runner && j.id === id);
  return job ? view(job) : undefined;
}

export function queueJob(
  runner: string,
  kind: RunnerJobKind,
  spec: Record<string, unknown>,
  createdBy: string | null = null,
  failWith: string | null = null,
  result: Record<string, unknown> | null = null,
  failResult: Record<string, unknown> | null = null,
): RunnerJob {
  const job: StoredJob = {
    id: `job-${String(seq++).padStart(4, "0")}`,
    runner,
    kind,
    spec,
    result,
    error: null,
    created_by: createdBy,
    created_at: new Date().toISOString(),
    failWith,
    failResult,
  };
  jobs.push(job);
  return view(job);
}

/** The machine an agent in a room was started on, if the app started it. */
export function runnerAgentOf(room: string, handle: string): { runner: string; framework: string } | null {
  for (const r of runners) {
    const a = r.agents.find((x) => x.room === room && x.handle === handle);
    if (a) return { runner: r.id, framework: a.framework };
  }
  return null;
}

/** Agents a machine started in a room that the room's fixtures don't list. */
export function launchedHandles(room: string): { handle: string; runner: string; framework: string }[] {
  return runners.flatMap((r) =>
    r.agents
      .filter((a) => a.room === room)
      .map((a) => ({ handle: a.handle, runner: r.id, framework: a.framework })),
  );
}
