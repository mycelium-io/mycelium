// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/** The app's keyboard vocabulary.
 *
 *  One table, declared once: the keybind dispatcher, the reveal badges drawn on
 *  the targets themselves, and the `?` cheatsheet all read from here, so a
 *  binding can't exist in one surface and be missing from another.
 *  `findConflicts` is asserted empty by a unit test, so a duplicate is a red
 *  gate rather than a key that silently stops working.
 *
 *  A person can change an action's keys on the Keyboard shortcuts settings
 *  page. Those changes are client settings (`lib/client-settings.ts`), applied
 *  here with `setKeyOverrides`, and every lookup reads the table with them
 *  applied, so the dispatcher, the badges and the cheatsheet all show the
 *  person's keys rather than the defaults.
 *
 *  Notation: a chord is an optional `mod+` (⌘ on macOS, Ctrl elsewhere) and
 *  `alt+` (⌥ on macOS) prefix followed by the key — case-sensitive for bare
 *  letters, so "J" means shift+j. A key with no case is drawn with `shift+`
 *  (`shift+Enter`, ⇧ on macOS), for a cap that names a key a component
 *  handles itself; the keymap binds no such chord, since events never match
 *  one (`eventToChord`). */

export type KeyScope = "global" | "room";

export interface Binding {
  /** Action id a component registers a handler for. */
  id: string;
  /** Chords that trigger it; any one of them fires the action. */
  keys: string[];
  label: string;
  /** Cheatsheet section. */
  group: string;
  /** Where the binding is live — "global" everywhere, "room" inside a room. */
  scope: KeyScope;
  /** Chords it also answers to inside the desktop app, ahead of `keys`: ones a
   *  browser keeps for itself (`BROWSER_KEPT`) that the app's window passes on. */
  desktopKeys?: string[];
  /** List the chords as a first…last range; for runs like ⌥1 through ⌥9. */
  abbreviate?: boolean;
  /** Set false to keep the binding out of the command palette: a key that holds
   *  an overlay open, or one the palette itself answers better. */
  palette?: boolean;
}

/** The modifier that, held on its own, reveals every navigation key as a badge
 *  on the thing it selects. ⌥ rather than ⌘/Ctrl because the obvious mnemonic
 *  chords there — ⌘C, ⌘L, ⌘P, ⌘S — are all taken by the browser. */
export const REVEAL_MODIFIER_KEY = "Alt";

/** Home-row characters for the room hint labels, in the order they're handed
 *  out. `hintLabels` widens to 2-char labels once a room list outgrows these. */
export const HINT_ALPHABET = "asdfghjkl";

const ROOM_DIGIT_KEYS = ["1", "2", "3", "4", "5", "6", "7", "8", "9"].map(d => `alt+${d}`);

export const KEYMAP: Binding[] = [
  {
    id: "palette.open",
    keys: ["mod+k"],
    label: "Command palette",
    group: "Help",
    scope: "global",
    // The palette can't offer itself a way in.
    palette: false,
  },
  // The other half of the pair: ⌘K runs actions, `/` finds content (bare key).
  {
    id: "search.open",
    keys: ["/"],
    label: "Search everything",
    group: "Search",
    scope: "global",
  },

  // The browser's own find is the one it hijacks, so it only fires where the
  // app genuinely answers it: in a room, for the view or tab in front.
  {
    id: "chat.find",
    keys: ["mod+f"],
    label: "Find in this view",
    group: "Search",
    scope: "room",
  },

  {
    id: "rooms.digit",
    keys: ROOM_DIGIT_KEYS,
    abbreviate: true,
    label: "Jump to one of the first nine rooms",
    group: "Rooms",
    scope: "global",
    // The palette lists the rooms themselves, by name and past the ninth.
    palette: false,
  },
  { id: "rooms.next", keys: ["]", "J"], label: "Next room", group: "Rooms", scope: "global" },
  { id: "rooms.prev", keys: ["[", "K"], label: "Previous room", group: "Rooms", scope: "global" },
  {
    id: "rooms.toggle",
    keys: ["alt+b"],
    label: "Collapse / expand the rooms rail",
    group: "Rooms",
    scope: "global",
  },
  { id: "nav.home", keys: ["alt+h"], label: "Home", group: "Navigate", scope: "global" },

  // The room's views, in the Rooms rail's order. ⌘1 to ⌘6 in the desktop app, as
  // in an editor; a browser keeps those for its own tabs.
  { id: "pane.channel", keys: ["alt+c"], desktopKeys: ["mod+1"], label: "Channel", group: "Panes", scope: "room" },
  { id: "pane.stream", keys: ["alt+l"], desktopKeys: ["mod+2"], label: "Stream", group: "Panes", scope: "room" },
  { id: "pane.board", keys: ["alt+p"], desktopKeys: ["mod+3"], label: "Board", group: "Panes", scope: "room" },
  // U for uploads: alt+F opens the browser's own menu on Windows and Linux.
  { id: "pane.files", keys: ["alt+u"], desktopKeys: ["mod+4"], label: "Files", group: "Panes", scope: "room" },
  { id: "pane.schedules", keys: ["alt+k"], desktopKeys: ["mod+5"], label: "Schedules", group: "Panes", scope: "room" },
  // After Schedules, so Schedules keeps ⌘5. Alt+I, since Alt+L is the Stream's.
  { id: "pane.links", keys: ["alt+i"], desktopKeys: ["mod+6"], label: "Links", group: "Panes", scope: "room" },
  {
    id: "tab.close",
    keys: ["alt+w"],
    // ⌘W, as in an editor: a browser closes its own tab on it, the app's window doesn't.
    desktopKeys: ["mod+w"],
    label: "Close the tab",
    group: "Panes",
    scope: "room",
  },
  { id: "tab.reopen", keys: ["alt+r"], label: "Reopen the last closed tab", group: "Panes", scope: "room" },
  { id: "tab.split", keys: ["alt+s"], label: "Split the tab to the right", group: "Panes", scope: "room" },
  { id: "group.next", keys: ["alt+BracketRight"], label: "Next group of tabs", group: "Panes", scope: "room" },
  { id: "group.prev", keys: ["alt+BracketLeft"], label: "Previous group of tabs", group: "Panes", scope: "room" },
  // The room as just its chat, and back. The desktop app's View menu has it too.
  { id: "view.zen", keys: ["alt+z"], label: "Zen mode", group: "Panes", scope: "room" },

  { id: "rail.agents", keys: ["alt+a"], label: "Members", group: "Inspector", scope: "room" },
  { id: "rail.memory", keys: ["alt+m"], label: "Memory", group: "Inspector", scope: "room" },
  { id: "rail.toggle", keys: ["\\"], label: "Collapse / expand the rail", group: "Inspector", scope: "room" },

  { id: "focus.chat", keys: ["i", "Enter"], label: "Write a message", group: "Focus", scope: "room" },
  // A ⌘/Ctrl chord, because it has to work while typing in the box, where
  // ⌥ chords are characters. Plain ⌘ letters belong to the browser.
  {
    id: "composer.mic",
    keys: ["mod+alt+v"],
    label: "Turn the mic on or off",
    group: "Focus",
    scope: "room",
  },
  // Live only while the composer is empty and says a plain `@` just went to
  // someone working; with text in the box, ⌘↵ is the person's to send with.
  {
    id: "composer.interrupt",
    keys: ["mod+Enter"],
    label: "Interrupt who you just mentioned",
    group: "Focus",
    scope: "room",
    palette: false,
  },
  // Live only while the pointer is on a channel message: its hover bar
  // registers them, and an unclaimed binding leaves the key alone.
  { id: "message.reply", keys: ["r"], label: "Reply to the message", group: "Messages", scope: "room", palette: false },
  { id: "message.quote", keys: ["q"], label: "Quote the message", group: "Messages", scope: "room", palette: false },
  { id: "message.copy", keys: ["c"], label: "Copy the message's text", group: "Messages", scope: "room", palette: false },
  {
    id: "mode.command",
    keys: ["Escape"],
    label: "Leave the input — back to command mode",
    group: "Focus",
    scope: "global",
    // Nothing to run: it's what leaving the palette already does.
    palette: false,
  },

  { id: "help.keys", keys: ["?"], label: "Keyboard shortcuts", group: "Help", scope: "global" },
];

const MODIFIER_KEYS = new Set(["Shift", "Control", "Alt", "Meta", "CapsLock", "OS", "AltGraph"]);

/** True for the keydown a modifier fires on its own. */
export function isModifierKey(key: string): boolean {
  return MODIFIER_KEYS.has(key);
}

export function isMacPlatform(): boolean {
  if (typeof navigator === "undefined") return false;
  return /Mac|iPhone|iPad|iPod/i.test(navigator.userAgent);
}

/** The physical key behind an event, for chords where the produced character
 *  can't be trusted: ⌥C reports "ç" on macOS, and any non-QWERTY layout moves
 *  the letters around. */
function physicalKey(code: string, fallback: string): string {
  const letter = /^Key([A-Z])$/.exec(code);
  if (letter) return letter[1].toLowerCase();
  const digit = /^Digit([0-9])$/.exec(code);
  if (digit) return digit[1];
  return code || fallback;
}

/** The chord a key event denotes, in the notation `keys` uses. The platform's
 *  *other* command modifier maps to an inert `foreign+` prefix that no binding
 *  can declare, so ⌃C on macOS never fires the binding on `c`. */
export function eventToChord(e: KeyboardEvent, mac: boolean): string {
  const parts: string[] = [];
  if (mac ? e.metaKey : e.ctrlKey) parts.push("mod");
  if (mac ? e.ctrlKey : e.metaKey) parts.push("foreign");
  if (e.altKey) parts.push("alt");
  if (parts.length > 0) parts.push(physicalKey(e.code, e.key));
  else parts.push(e.key === " " ? "Space" : e.key);
  return parts.join("+");
}

const CHORD_LABELS: Record<string, string> = {
  Escape: "Esc",
  Backslash: "\\",
  BracketLeft: "[",
  BracketRight: "]",
};

/** True for a chord the reveal modifier fires — the only kind a badge can
 *  honestly draw, since a badge is read while that modifier is held. */
export function isRevealChord(chord: string): boolean {
  return chord.startsWith("alt+");
}

/** True for a ⌘/Ctrl chord (stays live when text input has focus). */
export function isCommandChord(chord: string): boolean {
  return chord.startsWith("mod+");
}

/** The key half of a chord, as it reads on a badge or a keycap: "alt+c" → "C". */
export function chordKey(chord: string): string {
  const key = chord.split("+").pop() ?? "";
  const label = CHORD_LABELS[key] ?? key;
  return label.length === 1 ? label.toUpperCase() : label;
}

/** Render a whole chord for display (⌥⌘ vs Alt/Ctrl by platform). */
export function formatChord(chord: string, mac: boolean): string {
  const parts = chord.split("+");
  parts.pop();
  const mods = parts.map((m) =>
    m === "mod" ? (mac ? "⌘" : "Ctrl") : m === "shift" ? (mac ? "⇧" : "Shift") : mac ? "⌥" : "Alt",
  );
  // A plus between the keys on every platform, so a cap reads as keys pressed
  // together (⌘+Enter) rather than one cramped word.
  return [...mods, chordKey(chord)].join("+");
}

/** Actions whose keys can't be changed: a run of keys (⌥1–9) that only makes
 *  sense whole, and Escape, which every overlay already answers. */
export const FIXED_BINDINGS: ReadonlySet<string> = new Set(["rooms.digit", "mode.command"]);

/** ⌘/Ctrl chords a browser handles before any page sees them, so a page can't
 *  bind them; the desktop app can. */
const BROWSER_KEPT = new Set([
  "mod+w",
  "mod+t",
  "mod+n",
  "mod+q",
  "mod+Tab",
  // A browser's own tab switching.
  ...Array.from({ length: 9 }, (_, i) => `mod+${i + 1}`),
]);

export function isBrowserKept(chord: string): boolean {
  return BROWSER_KEPT.has(chord);
}

let overrides: Readonly<Record<string, readonly string[]>> = {};
let inDesktopApp = false;
let active: Binding[] = KEYMAP;

/** The table as the desktop app has it: each binding's `desktopKeys` first. */
export function withDesktopKeys(table: readonly Binding[]): Binding[] {
  return table.map(b => (b.desktopKeys ? { ...b, keys: [...b.desktopKeys, ...b.keys] } : b));
}

/** The defaults where the page is: the desktop app's, or a browser's. */
function defaults(): readonly Binding[] {
  return inDesktopApp ? withDesktopKeys(KEYMAP) : KEYMAP;
}

/** Say whether the page is inside the desktop app, which adds its keys. Set
 *  on the client once it can tell, so the server's render is a browser's. */
export function setDesktopApp(on: boolean): void {
  inDesktopApp = on;
  active = applyOverrides(defaults(), overrides);
}

/** Replace the person's changed shortcuts (from their client settings). An
 *  override for an unknown or fixed action is ignored. */
export function setKeyOverrides(next: Readonly<Record<string, readonly string[]>>): void {
  overrides = next;
  active = applyOverrides(defaults(), next);
}

/** The table with a set of overrides applied. */
export function applyOverrides(
  table: readonly Binding[],
  changes: Readonly<Record<string, readonly string[]>>,
): Binding[] {
  return table.map(b =>
    changes[b.id] && !FIXED_BINDINGS.has(b.id) && changes[b.id].length > 0 ? { ...b, keys: [...changes[b.id]] } : b,
  );
}

/** The bindings in force: the table with the person's changes applied. */
export function activeKeymap(): readonly Binding[] {
  return active;
}

/** The keys an action has by default, before anyone changed them. */
export function defaultKeys(id: string): string[] {
  return defaults().find(b => b.id === id)?.keys ?? [];
}

/** Whether the person changed an action's keys. */
export function isOverridden(id: string): boolean {
  return Boolean(overrides[id]) && !FIXED_BINDINGS.has(id);
}

function inScope(binding: Binding, scopes: readonly KeyScope[]): boolean {
  return scopes.includes(binding.scope);
}

export function bindingsInScope(scopes: readonly KeyScope[]): Binding[] {
  return active.filter(b => inScope(b, scopes));
}

/** Bindings a command palette row can stand for: live here, and not opted out. */
export function paletteBindings(scopes: readonly KeyScope[]): Binding[] {
  return bindingsInScope(scopes).filter(b => b.palette !== false);
}

/** The binding a chord fires, if any. */
export function matchBinding(chord: string, scopes: readonly KeyScope[]): Binding | undefined {
  return active.find(b => inScope(b, scopes) && b.keys.includes(chord));
}

/** The chord a given action answers to — what a target draws on its badge. */
export function chordFor(id: string): string | undefined {
  return active.find(b => b.id === id)?.keys[0];
}

/** Whether a clash can be settled by swapping: a fixed action keeps its keys
 *  whatever is written for it, so a swap onto one would leave two actions on
 *  the same key. */
export function canSwap(clashes: readonly Binding[]): boolean {
  return clashes.every(b => !FIXED_BINDINGS.has(b.id));
}

/** What giving ``id`` the keys ``keys`` would collide with, in the bindings in
 *  force: the other actions sharing one of those keys where both are live. */
export function conflictsFor(id: string, keys: readonly string[]): Binding[] {
  const self = active.find(b => b.id === id);
  if (!self) return [];
  const overlap = (b: Binding) => b.scope === self.scope || b.scope === "global" || self.scope === "global";
  return active.filter(b => b.id !== id && overlap(b) && b.keys.some(k => keys.includes(k)));
}

/** Two bindings collide if they share a chord in overlapping scopes, or reuse
 *  an action id. */
export function findConflicts(bindings: readonly Binding[] = KEYMAP): string[] {
  const conflicts: string[] = [];
  const seenIds = new Set<string>();
  for (const b of bindings) {
    if (seenIds.has(b.id)) conflicts.push(`duplicate action id "${b.id}"`);
    seenIds.add(b.id);
  }
  const overlap = (a: Binding, b: Binding) => a.scope === b.scope || a.scope === "global" || b.scope === "global";
  for (let i = 0; i < bindings.length; i += 1) {
    for (let j = i + 1; j < bindings.length; j += 1) {
      const a = bindings[i];
      const b = bindings[j];
      if (!overlap(a, b)) continue;
      for (const chord of a.keys) {
        if (b.keys.includes(chord)) conflicts.push(`${a.id} and ${b.id} both bind "${chord}"`);
      }
    }
  }
  return conflicts;
}

/** Vimium-style hint labels: uniform width, prefix-free (single char to multi-char as count grows). */
export function hintLabels(count: number, alphabet: string = HINT_ALPHABET): string[] {
  const chars = [...alphabet];
  if (count <= 0) return [];
  if (chars.length < 2) return chars.slice(0, count);

  let width = 1;
  while (chars.length ** width < count) width += 1;

  const labels: string[] = [];
  const build = (prefix: string) => {
    if (labels.length >= count) return;
    if (prefix.length === width) {
      labels.push(prefix);
      return;
    }
    for (const c of chars) build(prefix + c);
  };
  build("");
  return labels;
}
