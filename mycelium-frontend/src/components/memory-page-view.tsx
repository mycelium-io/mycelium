// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

import { useEffect, useMemo, useState } from "react";
import { PageFrame } from "@/components/page-frame";
import { fetchMemory, fetchMemoryLinks, type Memory } from "@/lib/api";
import type { ViewSpec } from "@/lib/view-page";

/** How many linked memories a page is given. */
const MAX_LINKED = 25;

/** A memory as the detail view has it. */
export type PageMemory = Pick<Memory, "key" | "value" | "content_text" | "version" | "created_by" | "tags" | "meta"> & {
  updated_by?: string | null;
  updated_at?: string;
};

/** What a page reads from `mycelium.data()`: the fields of a memory a viewer
 *  can already read, never anything that would act as them. */
function fieldsOf(memory: PageMemory, description?: string) {
  return {
    key: memory.key,
    version: memory.version,
    created_by: memory.created_by,
    updated_by: memory.updated_by ?? null,
    updated_at: memory.updated_at ?? null,
    tags: memory.tags ?? [],
    meta: memory.meta ?? {},
    ...(description !== undefined
      ? { description }
      : { text: memory.content_text ?? (typeof memory.value === "string" ? memory.value : JSON.stringify(memory.value)) }),
  };
}

/** The memory and the memories it links to, as its page is given them. */
export function usePageData(memory: PageMemory, description: string, roomName: string | undefined) {
  const [linked, setLinked] = useState<unknown[] | null>(roomName ? null : []);
  useEffect(() => {
    if (!roomName) return;
    let live = true;
    (async () => {
      const { outbound } = await fetchMemoryLinks(roomName, memory.key);
      const targets = [...new Map(outbound.filter((l) => l.resolved && !l.error).map((l) => [l.target, l])).values()];
      const found = await Promise.all(
        targets.slice(0, MAX_LINKED).map(async (link) => {
          const target = await fetchMemory(roomName, link.target);
          return target ? { relation: link.relation ?? link.kind, ...fieldsOf(target) } : null;
        }),
      );
      if (live) setLinked(found.filter(Boolean));
    })().catch(() => live && setLinked([]));
    return () => {
      live = false;
    };
  }, [roomName, memory.key, memory.version]);
  return useMemo(
    () => (linked === null ? null : { memory: fieldsOf(memory, description), links: linked }),
    [linked, memory, description],
  );
}

/**
 * A `view: html` memory's page, in its sandboxed frame (`page-frame.tsx`). It
 * gets the memory and what it links to. In a message (`inMessage`), it's
 * capped, opened by a click and started near the viewport, and Show all opens
 * the memory in its tab.
 */
export function MemoryPageView({
  memory,
  spec,
  roomName,
  onNavigate,
  inMessage = false,
}: {
  memory: PageMemory;
  spec: ViewSpec;
  roomName?: string;
  onNavigate?: (key: string) => void;
  inMessage?: boolean;
}) {
  const data = usePageData(memory, spec.description, roomName);
  return (
    <div className="min-w-0">
      {spec.unknown.length > 0 && (
        <p className="mb-2 text-micro text-faint">
          This page names {spec.unknown.length === 1 ? "a library" : "libraries"} the app doesn&apos;t have:{" "}
          {spec.unknown.join(", ")}.
        </p>
      )}
      <PageFrame
        title={`${memory.key}, a page`}
        spec={spec}
        data={data}
        onOpen={onNavigate}
        inMessage={inMessage}
        onShowAll={inMessage && onNavigate ? () => onNavigate(memory.key) : undefined}
        // Until it's run, a page in a message reads as its description's first line.
        alt={spec.description.split("\n")[0].trim() || memory.key}
      />
    </div>
  );
}
