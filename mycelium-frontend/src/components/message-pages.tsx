// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

/**
 * A page inside a message, the two ways one gets there (`lib/page-blocks.ts`):
 * a `mycelium-html` block written in the message, and a `view: html` memory
 * embedded with `![[key]]` on a line of its own. Both draw in the page frame,
 * capped, opened by a click and started near the viewport (`page-frame.tsx`).
 */

import { createContext, useContext, useMemo, type ReactNode } from "react";
import { MemoryPageView } from "@/components/memory-page-view";
import { PageFrame } from "@/components/page-frame";
import { pageAlt, pageBlockOf } from "@/lib/page-blocks";
import { useRoomMemory } from "@/lib/room-data";
import { viewOf } from "@/lib/view-page";

/** Where the message is, and how it opens a memory: what a page in it needs
 *  from the markdown around it. */
export const MessagePageContext = createContext<{ room?: string; onOpen?: (key: string) => void }>({});

/** A `mycelium-html` block. Its page is given only itself. */
export function InlinePage({ source }: { source: string }) {
  const { onOpen } = useContext(MessagePageContext);
  const block = useMemo(() => pageBlockOf(source), [source]);
  const data = useMemo(() => ({ memory: { text: block.html }, links: [] }), [block.html]);
  return (
    <div className="my-2">
      <PageFrame
        title={block.alt ?? "A page in a message"}
        alt={pageAlt(block)}
        spec={block}
        data={data}
        onOpen={onOpen}
        inMessage
      />
    </div>
  );
}

/** A memory's text, as the memory view reads it. */
function textOf(value: unknown, contentText?: string | null): string {
  if (contentText) return contentText;
  if (typeof value === "string") return value;
  if (value && typeof value === "object" && "text" in value) return String((value as { text: unknown }).text);
  return JSON.stringify(value ?? "");
}

/**
 * `![[key]]` on its own line: the memory's page when it's a `view: html`
 * memory, embeddable without `expandable`, since the `!` asks for it and a
 * page is sandboxed. Anything else (another memory, one still loading, none)
 * draws as `children`, the line as it always was.
 */
export function EmbeddedPage({ memoryKey, children }: { memoryKey: string; children: ReactNode }) {
  const { room, onOpen } = useContext(MessagePageContext);
  const { memory } = useRoomMemory(room ?? "", room ? memoryKey : null);
  const spec = useMemo(
    () => (memory ? viewOf(memory.meta, textOf(memory.value, memory.content_text)) : null),
    [memory],
  );
  if (!memory || !spec) return <>{children}</>;
  return (
    <div className="my-2">
      <MemoryPageView memory={memory} spec={spec} roomName={room} onNavigate={onOpen} inMessage />
    </div>
  );
}
