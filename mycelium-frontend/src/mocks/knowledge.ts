// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * The dependencies mock room's knowledge, as the hub's `/knowledge` sends it
 * (`services/knowledge.py`): what its team learned, each piece with its kind,
 * the task it was learned in, who wrote it, and what it came from. Served by
 * the mock hub (`mocks/handlers.ts`), so the app reads it the way it reads a
 * real hub's.
 */

import type { KnowledgeKind, KnowledgeTask, KnowledgeWire } from "@/lib/knowledge";

/** A mock memory: the wire's fields, with how long ago it changed. */
interface Knowledge {
  key: string;
  kind: KnowledgeKind;
  title: string;
  by: string;
  task: string;
  open?: boolean;
  derivedFrom?: string[];
  relatesTo?: string[];
  tags?: string[];
  /** "3d ago", "5h ago", "1m ago". */
  at: string;
}

export const DEPS_TASKS: KnowledgeTask[] = [
  { key: "work/strcase-utils-cleanup", title: "strcase-utils cleanup" },
  { key: "decisions/strcase-utils-version", title: "Which strcase-utils" },
  { key: "work/egress-alerts", title: "Egress alerts" },
];

const CLEANUP = "work/strcase-utils-cleanup";
const VERSION = "decisions/strcase-utils-version";
const ALERTS = "work/egress-alerts";

export const DEPS_KNOWLEDGE: Knowledge[] = [
  {
    key: "strcase/lockfile-pins-4-1-2",
    kind: "fact",
    title: "The lockfile pins 4.1.2",
    by: "auditor",
    task: CLEANUP,
    at: "3d ago",
  },
  {
    key: "strcase/nightly-runs-npm-install",
    kind: "fact",
    title: "The nightly build runs npm install",
    by: "beth",
    task: CLEANUP,
    at: "2d ago",
  },
  {
    key: "strcase/two-builds-ran-4-1-3",
    kind: "fact",
    title: "Two builds ran 4.1.3",
    by: "reviewer",
    task: VERSION,
    at: "2d ago",
  },
  {
    key: "strcase/npm-ci-passes-locally",
    kind: "finding",
    title: "npm ci passes on a laptop",
    by: "updater",
    task: CLEANUP,
    derivedFrom: ["strcase/nightly-runs-npm-install"],
    at: "40m ago",
  },
  {
    key: "strcase/dry-run-needs-build-server",
    kind: "finding",
    title: "A dry run needs the build server",
    by: "beth",
    task: CLEANUP,
    open: true,
    derivedFrom: ["strcase/nightly-runs-npm-install"],
    tags: ["infra"],
    at: "39m ago",
  },
  {
    key: "strcase/caret-range-resolves-4-1-3",
    kind: "dead-end",
    title: "Tighten fastcsv-lite's range",
    by: "auditor:logs",
    task: CLEANUP,
    derivedFrom: ["strcase/lockfile-pins-4-1-2"],
    at: "7m ago",
  },
  {
    key: "strcase/overrides-hold-the-pin",
    kind: "finding",
    title: "An override holds the pin",
    by: "auditor:logs",
    task: CLEANUP,
    derivedFrom: ["strcase/lockfile-pins-4-1-2"],
    at: "6m ago",
  },
  {
    key: "strcase/late-package-runs-script",
    kind: "finding",
    title: "A package added later still runs its script",
    by: "updater:review",
    task: CLEANUP,
    open: true,
    derivedFrom: ["strcase/overrides-hold-the-pin"],
    at: "1m ago",
  },
  {
    key: "strcase/install-test-12",
    kind: "fact",
    title: "Install test 12 fails one run in ten",
    by: "updater:tests",
    task: CLEANUP,
    open: true,
    derivedFrom: ["strcase/overrides-hold-the-pin"],
    relatesTo: ["strcase/late-package-runs-script"],
    tags: ["flaky"],
    at: "3m ago",
  },
  {
    key: "strcase/take-newest-always",
    kind: "dead-end",
    title: "Always take the newest release",
    by: "conductor",
    task: VERSION,
    derivedFrom: ["strcase/two-builds-ran-4-1-3"],
    at: "1d ago",
  },
  {
    key: "strcase/payload-posts-env",
    kind: "finding",
    title: "The payload posts the environment in one request",
    by: "researcher",
    task: ALERTS,
    derivedFrom: ["strcase/two-builds-ran-4-1-3"],
    at: "5h ago",
  },
  {
    key: "strcase/egress-allow-list",
    kind: "finding",
    title: "Allow three hosts and alert on the rest",
    by: "updater",
    task: ALERTS,
    open: true,
    derivedFrom: ["strcase/payload-posts-env"],
    tags: ["alerting"],
    at: "2h ago",
  },
];

const UNIT_MS: Record<string, number> = { m: 60_000, h: 3_600_000, d: 86_400_000 };

function isoAgo(at: string, now: number): string {
  const found = /^(\d+)([mhd]) ago$/.exec(at);
  return new Date(now - (found ? Number(found[1]) * UNIT_MS[found[2]] : 0)).toISOString();
}

/** A room's knowledge as the hub sends it: the dependencies room's, and
 *  nothing for any other. */
export function mockKnowledgeWire(
  room: string,
  now = Date.now(),
): { tasks: KnowledgeTask[]; memories: KnowledgeWire[] } {
  if (room !== "dependencies") return { tasks: [], memories: [] };
  return {
    tasks: DEPS_TASKS,
    memories: DEPS_KNOWLEDGE.map((m) => ({
      key: m.key,
      kind: m.kind,
      title: m.title,
      by: m.by,
      task: m.task,
      open: !!m.open,
      derived_from: m.derivedFrom ?? [],
      relates_to: m.relatesTo ?? [],
      tags: m.tags ?? [],
      updated_at: isoAgo(m.at, now),
    })),
  };
}
