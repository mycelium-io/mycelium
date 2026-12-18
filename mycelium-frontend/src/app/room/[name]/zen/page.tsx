// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

import { useParams } from "next/navigation";
import { Suspense } from "react";
import { AgentOpenerProvider } from "@/components/agent-opener";
import { InstallModalProvider } from "@/components/install-modal";
import { ZenRoom } from "@/components/zen-room";
import { parseRoomNameParam } from "@/lib/memory-routes";

/** Zen mode for a room, at `/room/{room}/zen`: the room as just its chat
 *  (`components/zen-room.tsx`). It has no app shell, so it gives itself what
 *  the shell gives every page. */
export default function ZenPage() {
  const params = useParams();
  const roomName = parseRoomNameParam(params.name as string);
  return (
    <InstallModalProvider>
      <AgentOpenerProvider roomName={roomName}>
        <Suspense fallback={null}>
          <ZenRoom roomName={roomName} />
        </Suspense>
      </AgentOpenerProvider>
    </InstallModalProvider>
  );
}
