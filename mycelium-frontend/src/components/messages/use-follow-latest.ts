// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";

/** A reader a couple of lines off the bottom still counts as reading the tail,
 *  so a stray wheel tick doesn't detach them. */
export const AT_BOTTOM_PX = 64;

/** How close to the top counts as asking for the page before. */
export const NEAR_TOP_PX = 240;

/** Longer than a smooth jump to the latest takes; past it, a scroll is the reader's. */
const JUMP_SETTLE_MS = 1000;

/** To the newest row, at once: animated, the scroll lands short of a tail that
 *  grows while it runs, and the list then reads the reader as having left it. */
function toBottom(node: HTMLElement) {
  node.scrollTo({ top: node.scrollHeight, behavior: "instant" });
}

/** The row at the top of the view, and how far below the view's top it starts
 *  (negative when it starts above). */
interface Anchor {
  id: string;
  offset: number;
}

/** The row the reader is looking at the top of: the first whose bottom is
 *  below the view's top. Rows are in order down the page, so it's a binary
 *  search, cheap enough for every scroll event. Null when no row is there
 *  (the reader is on what sits above the rows, such as a task's body). */
function rowAtTop(el: HTMLElement): Anchor | null {
  const rows = el.querySelectorAll<HTMLElement>("[data-event-id]");
  const top = el.getBoundingClientRect().top;
  let lo = 0;
  let hi = rows.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (rows[mid].getBoundingClientRect().bottom > top) hi = mid;
    else lo = mid + 1;
  }
  const row = rows[lo];
  const id = row?.dataset.eventId;
  if (!row || !id) return null;
  const offset = row.getBoundingClientRect().top - top;
  if (offset >= el.clientHeight) return null;
  return { id, offset };
}

/** Puts the anchor row back where the reader had it. False when it isn't drawn
 *  any more. */
function restore(el: HTMLElement, anchor: Anchor): boolean {
  const row = el.querySelector<HTMLElement>(`[data-event-id="${CSS.escape(anchor.id)}"]`);
  if (!row) return false;
  const drift = row.getBoundingClientRect().top - el.getBoundingClientRect().top - anchor.offset;
  if (Math.abs(drift) >= 1) el.scrollTop += drift;
  return true;
}

/** Where a reader was in a list they left: on the newest row, or on a row
 *  (and how far into it), with the scroll offset for a page that has no row in
 *  view, such as a task's body. */
export interface Place {
  atBottom: boolean;
  anchor: Anchor | null;
  top: number;
}

/** Places kept for this session, by `remember` key. Leaving a room unmounts its
 *  panes, and coming back mounts them fresh; this is how they open where the
 *  reader left them. */
const places = new Map<string, Place>();

/** Most places kept; past this the oldest is dropped. */
const MAX_PLACES = 200;

function keepPlace(key: string, place: Place) {
  places.delete(key);
  places.set(key, place);
  if (places.size > MAX_PLACES) places.delete(places.keys().next().value as string);
}

/** For tests: the place kept under `key`, and forgetting them all. */
export function placeFor(key: string): Place | undefined {
  return places.get(key);
}
export function forgetPlaces() {
  places.clear();
}

/** How long a kept place waits for the list to grow tall enough to go back to
 *  it before the list opens where it would anyway. */
const RESTORE_WAIT_MS = 2000;

/** Whether the anchor row sits where the reader had it, give or take a pixel. */
function at(el: HTMLElement, anchor: Anchor): boolean {
  const row = el.querySelector<HTMLElement>(`[data-event-id="${CSS.escape(anchor.id)}"]`);
  if (!row) return false;
  const offset = row.getBoundingClientRect().top - el.getBoundingClientRect().top;
  return Math.abs(offset - anchor.offset) < 2;
}

export interface FollowOptions {
  /** Every row the list draws, oldest first, by a stable id; `null` until the
   *  first page has loaded, so loading never reads as messages arriving. */
  rows: readonly string[] | null;
  /** The rows "N new" counts, when that is fewer than all of them (the Stream
   *  counts messages, not board lines). Defaults to `rows`. */
  counted?: readonly string[] | null;
  /** Where the list opens: at its newest row, or at the top (a task's page opens
   *  on the task, with its thread below). */
  startAt?: "end" | "start";
  /** While the reader is on something they were taken to (a search hit, a
   *  linked message), nothing pulls the view away from it. */
  holding?: boolean;
  /** Asked for when the reader nears the top, or when what has loaded doesn't
   *  fill the view: read back a page. A page that lands above keeps the reader
   *  where they were. Asked on every scroll event near the top, so it must
   *  ignore a call while a page is already on its way (the channel and a
   *  thread both do). */
  onNearTop?: () => void;
  /** Changes when the reader sends: what they sent is where they are looking,
   *  so the view goes back to the newest row and follows from there. */
  sent?: string | null;
  /** What the rows belong to (a room, a memory, a filter). When it changes the
   *  list starts over: it opens again and counts from nothing. */
  resetKey?: string;
  /** Keep the reader's place under this key, so the list opens where they
   *  left it when it's drawn again in this session (a pane remounted after
   *  switching rooms), rather than at its start or its newest row. */
  remember?: string;
}

export interface Follow {
  /** Whether the reader is at the newest row. */
  atBottom: boolean;
  /** How many counted rows arrived since the reader left the bottom. */
  unread: number;
  /** Back to the newest row. */
  jump: () => void;
}

/**
 * The one scroll behavior every message list has: the channel, a task's
 * thread, a memory's discussion and the Stream.
 *
 * Where the reader is, is tracked as they scroll, never measured after a row
 * lands, so a tall reply arriving can't count against them. While they're at
 * the bottom the view stays there through anything: a new row, a message
 * growing (an image loading, a long reply expanding), the composer changing
 * size. Scrolled up, it holds still, says how much arrived meanwhile, and
 * reading near the top asks for older messages without moving what's on screen.
 *
 * `el` is the scrolling element, passed as state (a callback ref), so the
 * listeners attach once it exists.
 */
export function useFollowLatest(
  el: HTMLElement | null,
  { rows, counted = rows, startAt = "end", holding = false, onNearTop, sent = null, resetKey, remember }: FollowOptions,
): Follow {
  const startsAtEnd = startAt === "end";
  // A place kept from the last time this list was drawn, waiting to be gone
  // back to. Until it is, nothing is kept over it: the first scroll events of
  // a list still drawing would record its top.
  const [kept] = useState(() => (remember ? places.get(remember) ?? null : null));
  const pending = useRef<Place | null>(kept);
  // When going back to it was first tried: past RESTORE_WAIT_MS it's given up.
  const pendingSince = useRef(0);
  // Gone back to an offset (the reader was above the rows), held there until
  // the reader moves or the page has had time to finish drawing. Both ends
  // are kept with the hold itself (`settleUntil`, and a scroll away from it in
  // `measure`), never only in a listener: a hold that outlived what was to end
  // it put the view back on the kept offset at every redraw from then on.
  const settling = useRef<number | null>(null);
  const settleUntil = useRef(0);
  const opensAtBottom = kept ? kept.atBottom : startsAtEnd;
  const [atBottom, setAtBottom] = useState(opensAtBottom);
  const atBottomRef = useRef(opensAtBottom);
  const rememberRef = useRef(remember);
  const holdingRef = useRef(holding);
  const onNearTopRef = useRef(onNearTop);
  const countedRef = useRef(counted);
  // What the rows belong to, and whether the list has opened on them yet.
  const keyRef = useRef(resetKey);
  const landed = useRef(false);
  // The element, read through a ref where the scroll is moved: `el` itself is
  // state, and only names when the listeners should attach.
  const elRef = useRef<HTMLElement | null>(el);
  useLayoutEffect(() => {
    elRef.current = el;
    holdingRef.current = holding;
    onNearTopRef.current = onNearTop;
    countedRef.current = counted;
    rememberRef.current = remember;
  });

  /** Keep where the reader is now, once any kept place has been gone back to. */
  const save = useCallback(() => {
    const node = elRef.current;
    const key = rememberRef.current;
    if (!node || !key || pending.current) return;
    // A row is the place only when the reader is among the rows, the row
    // crossing the top of the view. Above the first (reading a task's body),
    // the offset is: the row's distance from the top depends on how tall the
    // body has drawn when the list comes back.
    const row = rowAtTop(node);
    keepPlace(key, {
      atBottom: atBottomRef.current,
      anchor: row && row.offset <= 0 ? row : null,
      top: node.scrollTop,
    });
  }, []);

  /** Go back to the kept place, if the list is tall enough to; true when done. */
  const goBack = useCallback((node: HTMLElement): boolean => {
    const place = pending.current;
    if (!place) return true;
    const now = Date.now();
    if (!pendingSince.current) pendingSince.current = now;
    if (now - pendingSince.current > RESTORE_WAIT_MS) {
      // Too long: the list never got there. Open where it is.
      pending.current = null;
      return true;
    }
    if (place.atBottom) {
      toBottom(node);
    } else if (place.anchor && restore(node, place.anchor)) {
      // Not there yet when the page can't scroll far enough to put the row
      // back: what's above it (a task's body) is still drawing, and stopping
      // here would leave the reader at the bottom.
      if (!at(node, place.anchor)) return false;
    } else {
      if (node.scrollHeight - node.clientHeight < place.top) return false;
      node.scrollTop = place.top;
      // Held there while the page finishes drawing: a body still growing above
      // the first row would otherwise carry the view down with that row.
      settling.current = place.top;
      settleUntil.current = now + RESTORE_WAIT_MS;
    }
    pending.current = null;
    return true;
  }, []);

  /** The offset still being held, or null once the hold has run its time. */
  const held = useCallback((): number | null => {
    if (settling.current !== null && Date.now() > settleUntil.current) settling.current = null;
    return settling.current;
  }, []);

  // A kept place that can't be reached (the list came back shorter) is given
  // up after a while, and the reader's place is kept from then on. So is one
  // the reader moves away from before it's reached. Holding an offset ends the
  // same way.
  useEffect(() => {
    if (!el || !pending.current) return;
    const giveUp = () => {
      pending.current = null;
      settling.current = null;
    };
    const timer = setTimeout(giveUp, RESTORE_WAIT_MS);
    el.addEventListener("wheel", giveUp, { passive: true });
    el.addEventListener("pointerdown", giveUp);
    el.addEventListener("keydown", giveUp);
    return () => {
      clearTimeout(timer);
      el.removeEventListener("wheel", giveUp);
      el.removeEventListener("pointerdown", giveUp);
      el.removeEventListener("keydown", giveUp);
    };
  }, [el]);

  // The last counted row the reader had reached when they left the bottom,
  // and every counted row there was then. The row, not a count: a page of
  // older messages lands above it, and none of that is news. The set answers
  // once the mark itself has scrolled out of a list that keeps only so many.
  const [detached, setDetached] = useState<{ key: string | undefined; mark: string | null; seen: Set<string> } | null>(
    null,
  );
  const detach = useCallback(() => {
    const ids = countedRef.current ?? [];
    setDetached({ key: keyRef.current, mark: ids[ids.length - 1] ?? null, seen: new Set(ids) });
  }, []);

  const setBottom = useCallback(
    (pinned: boolean) => {
      if (pinned === atBottomRef.current) return;
      atBottomRef.current = pinned;
      setAtBottom(pinned);
      if (pinned) setDetached(null);
      else detach();
    },
    [detach],
  );

  // Where the list opens can still change until it has: the page may learn
  // what it is showing (a task, or a bare thread) after it first draws.
  // A kept place says where it opens instead.
  useLayoutEffect(() => {
    if (landed.current || kept || atBottomRef.current === startsAtEnd) return;
    atBottomRef.current = startsAtEnd;
    setAtBottom(startsAtEnd);
  }, [startsAtEnd, kept]);

  // What the rows belong to: a change starts the list over, at the place kept
  // for the new one if there is one.
  useLayoutEffect(() => {
    if (keyRef.current === resetKey) return;
    keyRef.current = resetKey;
    landed.current = false;
    pending.current = remember ? places.get(remember) ?? null : null;
    pendingSince.current = 0;
    settling.current = null;
    const opens = pending.current ? pending.current.atBottom : startsAtEnd;
    atBottomRef.current = opens;
    setAtBottom(opens);
    setDetached(null);
  }, [resetKey, startsAtEnd, remember]);

  // Where the reader stands, kept as they scroll: the distance from the bottom
  // is what a page landing above changes, so it is what puts them back.
  const fromBottom = useRef(0);
  const firstRow = useRef<string | null>(null);
  // Scrolled up, the row the reader is looking at stays where it is when
  // anything above it changes height: a message clamping behind Show more, an
  // image loading, the oldest row of a full window dropping off the top.
  // Chrome does this itself (scroll anchoring); WebKit, which the desktop app
  // draws with, doesn't, and the view slid away from what was being read.
  const anchor = useRef<Anchor | null>(null);
  // Set while a jump to the latest scrolls down, until it gets there (or gives
  // up: a reader who scrolls during it has stopped the animation).
  const arriving = useRef(false);
  const arrivingTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => () => {
    if (arrivingTimer.current) clearTimeout(arrivingTimer.current);
  }, []);

  useEffect(() => {
    if (!el) return;
    const measure = () => {
      fromBottom.current = el.scrollHeight - el.scrollTop;
      anchor.current = rowAtTop(el);
      if (el.scrollTop <= NEAR_TOP_PX) onNearTopRef.current?.();
      const pinned = el.scrollHeight - el.scrollTop - el.clientHeight <= AT_BOTTOM_PX;
      // Jumping to the latest is still on its way down: its own scroll events
      // aren't the reader leaving the bottom.
      if (arriving.current) {
        if (!pinned) return;
        arriving.current = false;
      }
      // Away from the offset being held: the reader scrolled (by a scrollbar,
      // a key, momentum, whatever the way), so it holds no longer. The hold's
      // own writes land exactly on it.
      if (settling.current !== null && Math.abs(el.scrollTop - settling.current) > 1) {
        settling.current = null;
      }
      // Still on its way back to a kept place: these scroll events are the
      // list drawing, not the reader leaving it.
      if (pending.current) return;
      setBottom(pinned);
      save();
    };
    el.addEventListener("scroll", measure, { passive: true });
    // On the tail, stay on it through anything that changes the list's size
    // rather than its rows: a message growing, the view getting shorter.
    // Neither scrolls, so without this the newest line slides out of view.
    // A list going back to a kept place tries again each time it grows.
    const stick = () => {
      const hold = held();
      if (pending.current) {
        if (goBack(el)) save();
      } else if (hold !== null) {
        el.scrollTop = hold;
      } else if (atBottomRef.current && !holdingRef.current) el.scrollTop = el.scrollHeight;
      else if (anchor.current && !restore(el, anchor.current)) anchor.current = rowAtTop(el);
      fromBottom.current = el.scrollHeight - el.scrollTop;
    };
    if (typeof ResizeObserver === "undefined") return () => el.removeEventListener("scroll", measure);
    const observer = new ResizeObserver(stick);
    // The view, and what's in it, including what replaces it (a skeleton
    // giving way to the list).
    const watch = () => {
      for (const child of el.children) observer.observe(child);
    };
    observer.observe(el);
    watch();
    const swapped = typeof MutationObserver === "undefined" ? null : new MutationObserver(watch);
    swapped?.observe(el, { childList: true });
    return () => {
      el.removeEventListener("scroll", measure);
      observer.disconnect();
      swapped?.disconnect();
    };
  }, [el, setBottom, save, goBack, held]);

  // Rows changed: open the list the first time, keep the reader's place when a
  // page landed above, and follow the tail when they're on it. Before paint,
  // and at once: an animated scroll lands short of a tail that grows while it
  // runs, and the list then reads the reader as having left it.
  useLayoutEffect(() => {
    const node = elRef.current;
    if (!node || rows === null) return;
    const first = rows[0] ?? null;
    const before = firstRow.current;
    firstRow.current = first;
    if (!landed.current) {
      if (rows.length === 0) return;
      landed.current = true;
      if (pending.current) {
        // Back where the reader left it, or as soon as it has grown enough to be.
        const place = pending.current;
        if (goBack(node)) save();
        if (!place.atBottom) detach();
        fromBottom.current = node.scrollHeight - node.scrollTop;
        anchor.current = place.atBottom ? null : rowAtTop(node);
        return;
      }
      if (startsAtEnd) {
        if (!holdingRef.current) toBottom(node);
      } else {
        // Opened at the top, it stays there until the reader goes down, even
        // when it all fits: what's above (a task's body) can still be drawing,
        // and following its growth would scroll the top out of view. What
        // arrives meanwhile is counted.
        atBottomRef.current = false;
        // eslint-disable-next-line react-hooks/set-state-in-effect -- once, when the list first opens
        setAtBottom(false);
        detach();
      }
      fromBottom.current = node.scrollHeight - node.scrollTop;
      return;
    }
    // Still going back to a kept place: more rows may be what lets it.
    const hold = held();
    if (pending.current || hold !== null) {
      if (pending.current) {
        if (goBack(node)) save();
      } else if (hold !== null) {
        node.scrollTop = hold;
      }
      fromBottom.current = node.scrollHeight - node.scrollTop;
      return;
    }
    const prepended = before !== null && first !== before && rows.includes(before);
    if (atBottomRef.current && !holdingRef.current) {
      toBottom(node);
    } else if (!atBottomRef.current && !(anchor.current && restore(node, anchor.current)) && prepended) {
      node.scrollTop = node.scrollHeight - fromBottom.current;
    }
    fromBottom.current = node.scrollHeight - node.scrollTop;
    anchor.current = atBottomRef.current ? null : rowAtTop(node);
  }, [el, rows, startsAtEnd, detach, goBack, save, held]);

  // What has loaded doesn't fill the view: there is no scrolling up to ask for
  // more, so ask now. A view with no height isn't laid out (hidden, or not yet
  // sized), not empty: filling it would read back the whole history.
  useEffect(() => {
    const node = elRef.current;
    if (!node || rows === null || !onNearTopRef.current || node.clientHeight === 0) return;
    if (node.scrollHeight <= node.clientHeight + NEAR_TOP_PX) onNearTopRef.current();
  }, [el, rows]);

  // What you just sent is where you are looking.
  useLayoutEffect(() => {
    const node = elRef.current;
    if (!node || !sent) return;
    pending.current = null;
    settling.current = null;
    atBottomRef.current = true;
    setAtBottom(true);
    setDetached(null);
    toBottom(node);
  }, [el, sent]);

  const jump = useCallback(() => {
    const node = elRef.current;
    if (!node) return;
    pending.current = null;
    settling.current = null;
    atBottomRef.current = true;
    setAtBottom(true);
    setDetached(null);
    arriving.current = true;
    if (arrivingTimer.current) clearTimeout(arrivingTimer.current);
    arrivingTimer.current = setTimeout(() => {
      if (!arriving.current) return;
      arriving.current = false;
      // The jump didn't get there: the reader scrolled during it. Where they
      // stopped is where they are, since their last scroll was set aside.
      const at = elRef.current;
      if (at) setBottom(at.scrollHeight - at.scrollTop - at.clientHeight <= AT_BOTTOM_PX);
    }, JUMP_SETTLE_MS);
    node.scrollTo({ top: node.scrollHeight, behavior: "smooth" });
  }, [setBottom]);

  let unread = 0;
  if (!atBottom && detached && detached.key === resetKey && counted) {
    const at = detached.mark === null ? -1 : counted.lastIndexOf(detached.mark);
    unread =
      at !== -1 || detached.mark === null
        ? counted.length - 1 - at
        : counted.filter((id) => !detached.seen.has(id)).length;
  }
  return { atBottom, unread, jump };
}

/** What a conversation drawn inside a page tells the page, for the scroll they
 *  share: its rows, what was just sent, and how to read back. */
export interface ConversationRows {
  /** The rows drawn, oldest first; `null` until the thread has loaded. */
  rows: string[] | null;
  /** The newest message sent from here that hasn't landed yet. */
  sent: string | null;
  /** Read back a page, when there is one. */
  onNearTop?: () => void;
}

const NOT_LOADED: ConversationRows = { rows: null, sent: null };

/**
 * The same scroll behavior, for a page whose scroll holds more than the
 * conversation (a task's body above its thread): the page owns the scrolling
 * element, the conversation inside it reports what it draws through `onRows`.
 */
export function useConversationFollow(
  el: HTMLElement | null,
  { startAt, resetKey, remember }: Pick<FollowOptions, "startAt" | "resetKey" | "remember">,
): Follow & { onRows: (rows: ConversationRows) => void; hasRows: boolean } {
  const [report, setReport] = useState<ConversationRows>(NOT_LOADED);
  const follow = useFollowLatest(el, { ...report, startAt, resetKey, remember });
  return { ...follow, onRows: setReport, hasRows: (report.rows?.length ?? 0) > 0 };
}
