// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * Mock SSE for the room message stream.
 *
 * Replays a scripted "live" negotiation so the room's CHANNEL view feels alive
 * during design work — the connection badge goes LIVE, events arrive on a timer,
 * and a consensus lands. Rooms without a scripted timeline just get heartbeats
 * (still LIVE, just quiet). Mirrors the real SSE: each frame is a JSON message
 * object on the default `message` event (see `event-stream.tsx`).
 */

import { subscribe, subscribeAll } from "./live";
import { mockId } from "./ids";

interface StreamStep {
  delayMs: number;
  message: Record<string, unknown>;
}

// An in-progress negotiation for `backups` that resolves while you watch. The
// conductor brokers it over three issues (checksum, restore, alert); each
// natural-language reply is followed by the conductor's interpreted move as a
// coordination_tick, so the Channel narrates and Stream fills in live.
const BACKUPS_EPISODE = "urn:mycelium:episode:backups:b2d0";
const tick = (id: string, round: number, who: string, action: string, offer: Record<string, string>): StreamStep["message"] => ({
  id: mockId(id),
  sender_handle: "conductor",
  message_type: "coordination_tick",
  content: JSON.stringify({ payload: { round, participant_id: who, action, current_offer: offer } }),
  episode: BACKUPS_EPISODE,
});
const say = (id: string, who: string, text: string): StreamStep["message"] => ({
  id: mockId(id),
  sender_handle: who,
  message_type: "broadcast",
  content: text,
});
// The "is responding…" signal the backend raises when a participant starts
// generating: a presence-style frame, never a message (see `lib/activity.ts`).
// Each agent line below is preceded by one, and the line itself settles it.
const responding = (who: string, episode: string | null = null): StreamStep["message"] => ({
  type: "agent_activity",
  message_type: "agent_activity",
  handle: who,
  sender_handle: who,
  state: "responding",
  episode,
  ttl_s: 90,
});
const backupsTimeline: StreamStep[] = [
  // Round 1
  { delayMs: 1500, message: say("s1", "reviewer", "A checksum against the last good backup each night. It catches a 12 MB file in seconds. @restorer") },
  // The conductor's turn lands in the negotiation's thread, not the channel, so
  // the channel names where it is going; the tick that follows settles it.
  { delayMs: 400, message: responding("conductor", BACKUPS_EPISODE) },
  { delayMs: 1200, message: tick("s2", 1, "reviewer", "propose", { checksum: "nightly", restore: "none", alert: "room" }) },
  { delayMs: 600, message: responding("restorer") },
  { delayMs: 1600, message: say("s3", "restorer", "A checksum says the file changed. It doesn't say the file restores. Restore it every night.") },
  { delayMs: 1600, message: tick("s4", 1, "restorer", "counter", { checksum: "nightly", restore: "nightly", alert: "room" }) },
  // Round 2
  { delayMs: 600, message: responding("reviewer") },
  { delayMs: 1600, message: say("s5", "reviewer", "A full restore takes forty minutes on the spare. Restore weekly, and checksum every night.") },
  { delayMs: 1600, message: tick("s6", 2, "reviewer", "counter", { checksum: "nightly", restore: "weekly", alert: "room" }) },
  { delayMs: 600, message: responding("restorer") },
  { delayMs: 1600, message: say("s7", "restorer", "Restore only the timetable tables every night. That takes four minutes.") },
  { delayMs: 1600, message: tick("s8", 2, "restorer", "counter", { checksum: "nightly", restore: "nightly, tables only", alert: "room" }) },
  // Round 3: they agree
  { delayMs: 600, message: responding("reviewer") },
  { delayMs: 1600, message: say("s9", "reviewer", "Deal. A checksum and a four-minute restore every night.") },
  { delayMs: 1500, message: tick("s10", 3, "reviewer", "accept", { checksum: "nightly", restore: "nightly, tables only", alert: "room" }) },
  { delayMs: 1400, message: tick("s11", 3, "restorer", "accept", { checksum: "nightly", restore: "nightly, tables only", alert: "room" }) },
  { delayMs: 1800, message: { id: mockId("s12"), sender_handle: "backend", message_type: "coordination_consensus", content: JSON.stringify({ plan: "backup check agreed", assignments: { checksum: "nightly", restore: "nightly, tables only", alert: "room" }, plan_file: "plan/tasks.md", episode: BACKUPS_EPISODE }), episode: BACKUPS_EPISODE } },
];

/** Each room's scripted feed, exported for `ids.test.ts`. */
export const TIMELINES: Record<string, StreamStep[]> = {
  backups: backupsTimeline,
};

export function mockStream(roomName: string): Response {
  const encoder = new TextEncoder();
  const timeline = TIMELINES[roomName] ?? [];
  let canceled = false;
  let unsubscribe = () => {};
  const timers: ReturnType<typeof setTimeout>[] = [];

  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      // Open the connection (EventSource fires `onopen`) and set a retry hint.
      controller.enqueue(encoder.encode("retry: 5000\n: connected\n\n"));

      let elapsed = 0;
      for (const step of timeline) {
        elapsed += step.delayMs;
        timers.push(
          setTimeout(() => {
            if (canceled) return;
            const frame = { created_at: new Date().toISOString(), ...step.message };
            controller.enqueue(encoder.encode(`data: ${JSON.stringify(frame)}\n\n`));
          }, elapsed),
        );
      }

      // What the room's writes put on the stream (live.ts), as they happen.
      unsubscribe = subscribe(roomName, (frame) => {
        if (!canceled) controller.enqueue(encoder.encode(`data: ${JSON.stringify(frame)}\n\n`));
      });

      // Heartbeat so the badge stays LIVE after the timeline drains.
      const beat = setInterval(() => {
        if (canceled) return;
        controller.enqueue(encoder.encode(": heartbeat\n\n"));
      }, 15_000);
      timers.push(beat as unknown as ReturnType<typeof setTimeout>);
    },
    cancel() {
      canceled = true;
      unsubscribe();
      for (const t of timers) clearTimeout(t);
    },
  });

  return new Response(stream, {
    headers: {
      "Content-Type": "text/event-stream",
      "Cache-Control": "no-cache, no-transform",
      Connection: "keep-alive",
      "X-Accel-Buffering": "no",
    },
  });
}

/**
 * Mock SSE for the notification feed: every room's live frames, tagged with
 * the room, as `/api/notifications/stream` carries them on the hub. A write in
 * any room (a message, a filed task) reaches the bell this way.
 */
export function mockNotificationStream(): Response {
  const encoder = new TextEncoder();
  let unsubscribe = () => {};
  let beat: ReturnType<typeof setInterval> | undefined;
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      controller.enqueue(encoder.encode("retry: 5000\n: connected\n\n"));
      unsubscribe = subscribeAll((frame) => {
        controller.enqueue(encoder.encode(`data: ${JSON.stringify(frame)}\n\n`));
      });
      beat = setInterval(() => controller.enqueue(encoder.encode(": heartbeat\n\n")), 15_000);
    },
    cancel() {
      unsubscribe();
      if (beat) clearInterval(beat);
    },
  });
  return new Response(stream, {
    headers: {
      "Content-Type": "text/event-stream",
      "Cache-Control": "no-cache, no-transform",
      Connection: "keep-alive",
      "X-Accel-Buffering": "no",
    },
  });
}
