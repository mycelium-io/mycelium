// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useCurrentUser } from "@/components/current-user";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import {
  resetRoomSetting,
  setRoomPrivate,
  setRoomSetting,
  setRoomTitle,
  type RoomSetting,
} from "@/lib/api";
import { settingHref } from "@/lib/client-settings";
import { useRoom, useRoomSettings, useRooms } from "@/lib/room-data";
import { ROOM_SETTINGS, type RoomSettingCopy } from "@/lib/room-settings";
import { CHAT_EVENT_GROUPS, chatEventDefaults, chatShowsOf } from "@/lib/chat-events";
import { RoomConnection } from "./room-connection";
import { CheckChips, Confirm, Note, Row, Section, Segmented, SettingsPage, Toggle } from "./settings-ui";

function describeValue(copy: RoomSettingCopy, value: unknown): string {
  if (copy.kind === "bool") return value ? "on" : "off";
  if (copy.kind === "set" && Array.isArray(value)) {
    return value.map((v) => copy.optionLabels?.[v] ?? v).join(", ") || "none";
  }
  if (copy.kind === "choice") return copy.optionLabels?.[String(value)] ?? String(value);
  return String(value);
}

/** Who set a room setting, and when, from its memory. */
function provenance(s: RoomSetting): string | null {
  if (s.source !== "room") return null;
  const who = s.updated_by ? `@${s.updated_by.replace(/^@/, "")}` : "someone";
  const when = s.updated_at ? new Date(s.updated_at).toLocaleDateString() : null;
  return `Set by ${who}${when ? ` on ${when}` : ""}${s.version ? ` · version ${s.version}` : ""}`;
}

const THREAD_LABELS: Record<string, string> = { each: "Every message", latest: "Latest only", off: "Off" };

/** The room's `chat-events`: one row per group of kinds, each kind on or off
 *  (a thread's messages: every message, latest only, or off), saved as one
 *  setting. A group's reset puts its kinds back to their defaults. */
function ChatEventsRows({
  room,
  copy,
  setting,
  onSaved,
}: {
  room: string;
  copy: RoomSettingCopy;
  setting: RoomSetting | undefined;
  onSaved: () => void;
}) {
  const { principal } = useCurrentUser();
  const [error, setError] = useState<string | null>(null);
  const shows = chatShowsOf(setting ? [setting] : []);
  const defaults = chatEventDefaults();
  const write = async (changes: Record<string, string>) => {
    setError(null);
    try {
      // Only the kinds that differ from their default are the room's choice;
      // the rest follow the default, even if it changes later.
      const next = { ...shows, ...changes };
      const chosen = Object.fromEntries(Object.entries(next).filter(([id, v]) => v !== defaults[id]));
      await setRoomSetting(room, copy.id, chosen, principal, setting?.version ?? null);
      onSaved();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };
  // A room's own choice has a memory; one carried over from the three chat
  // settings this replaced has none until it's next changed.
  const saved = setting?.source === "room" && setting.version !== null;
  const carried = setting?.source === "room" && setting.version === null;
  const by = saved && setting ? provenance(setting) : null;
  return (
    <>
      <Row
        id={copy.id}
        label={copy.label}
        help={copy.help}
        below={
          <>
            {by && (
              <p className="mt-1 text-micro text-faint">
                {by}
                {setting?.reason ? ` · “${setting.reason}”` : ""} ·{" "}
                <Link
                  href={`/room/${encodeURIComponent(room)}/memory/settings/${copy.id}`}
                  className="text-accent hover:underline"
                >
                  History and discussion
                </Link>
              </p>
            )}
            {carried && (
              <p className="mt-1 text-micro text-faint">Carried over from this room&apos;s earlier chat settings.</p>
            )}
            {error && <Note tone="error">{error}</Note>}
          </>
        }
      />
      {CHAT_EVENT_GROUPS.map((group) => {
        const changed = group.kinds.some((k) => shows[k.id] !== defaults[k.id]);
        const reset = () => void write(Object.fromEntries(group.kinds.map((k) => [k.id, k.default])));
        const describe = group.kinds
          .filter((k) => k.default !== "off")
          .map((k) => (k.values.length > 2 ? THREAD_LABELS[k.default] : k.label))
          .join(", ");
        const [only] = group.kinds;
        return (
          <Row
            key={group.id}
            id={`${copy.id}.${group.id}`}
            label={group.label}
            help={group.kinds.length === 1 ? only.label : undefined}
            changed={changed}
            onReset={setting ? reset : undefined}
            defaultLabel={describe || "none"}
          >
            {group.kinds.length === 1 && only.values.length > 2 ? (
              <Segmented
                label={only.label}
                value={shows[only.id]}
                options={only.values.map((v) => ({ value: v, label: THREAD_LABELS[v] ?? v }))}
                onChange={(v) => void write({ [only.id]: v })}
              />
            ) : (
              <CheckChips
                label={group.label}
                value={group.kinds.filter((k) => shows[k.id] === "on").map((k) => k.id)}
                options={group.kinds.map((k) => ({ value: k.id, label: k.label }))}
                onChange={(on) =>
                  void write(Object.fromEntries(group.kinds.map((k) => [k.id, on.includes(k.id) ? "on" : "off"])))
                }
              />
            )}
          </Row>
        );
      })}
    </>
  );
}

function SettingRow({
  room,
  copy,
  setting,
  onSaved,
}: {
  room: string;
  copy: RoomSettingCopy;
  setting: RoomSetting | undefined;
  onSaved: () => void;
}) {
  const { principal } = useCurrentUser();
  const [error, setError] = useState<string | null>(null);
  const [draft, setDraft] = useState<string | null>(null);
  if (!setting) return <Row id={copy.id} label={copy.label} help={copy.help} />;

  const write = async (value: unknown) => {
    setError(null);
    try {
      await setRoomSetting(room, copy.id, value, principal, setting.version);
      setDraft(null);
      onSaved();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };
  const reset = async () => {
    setError(null);
    try {
      await resetRoomSetting(room, copy.id);
      setDraft(null);
      onSaved();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const inherited = setting.source !== "room";
  const fromHub = setting.inherits !== null;
  const defaultLabel = fromHub
    ? `the hub's, ${describeValue(copy, setting.hub_value)}`
    : describeValue(copy, setting.hub_value);
  const memoryKey = `settings/${copy.id}`;
  const by = provenance(setting);

  return (
    <Row
      id={copy.id}
      label={copy.label}
      help={copy.help}
      changed={!inherited}
      onReset={reset}
      defaultLabel={defaultLabel}
      tag={fromHub && inherited ? "from the hub" : undefined}
      below={
        <>
          {by && (
            <p className="mt-1 text-micro text-faint">
              {by}
              {setting.reason ? ` · “${setting.reason}”` : ""} ·{" "}
              <Link
                href={`/room/${encodeURIComponent(room)}/memory/${memoryKey}`}
                className="text-accent hover:underline"
              >
                History and discussion
              </Link>
            </p>
          )}
          {error && <Note tone="error">{error}</Note>}
        </>
      }
    >
      {copy.kind === "bool" && (
        <Toggle label={copy.label} checked={Boolean(setting.value)} onChange={(v) => void write(v)} />
      )}
      {copy.kind === "set" && (
        <CheckChips
          label={copy.label}
          value={Array.isArray(setting.value) ? (setting.value as string[]) : []}
          options={(copy.options ?? []).map((o) => ({ value: o, label: copy.optionLabels?.[o] ?? o }))}
          onChange={(v) => void write(v)}
        />
      )}
      {copy.kind === "choice" && (
        <Segmented
          label={copy.label}
          value={String(setting.value)}
          options={(copy.options ?? []).map((o) => ({ value: o, label: copy.optionLabels?.[o] ?? o }))}
          onChange={(v) => void write(v)}
        />
      )}
      {copy.kind === "int" && (
        <>
          <Input
            type="number"
            aria-label={copy.label}
            min={setting.min ?? undefined}
            max={setting.max ?? undefined}
            value={draft ?? (inherited ? "" : String(setting.value))}
            placeholder={inherited ? `${String(setting.value)} · hub's value` : undefined}
            onChange={(e) => setDraft(e.target.value)}
            className="h-8 w-36 placeholder:italic"
          />
          <Button
            size="sm"
            variant="outline"
            disabled={draft === null || draft === "" || Number(draft) === setting.value}
            onClick={() => void write(Number(draft))}
          >
            {inherited ? "Set for this room" : "Save"}
          </Button>
        </>
      )}
    </Row>
  );
}

/** One room's own settings. The values live in the room as memories under
 *  `settings/`, so they are versioned, discussed and readable by agents; the
 *  hub checks every one against its table, here and from the CLI alike. */
export function RoomSettingsPage({ room: asked }: { room: string | null }) {
  const router = useRouter();
  const { principal } = useCurrentUser();
  const { rooms, refresh: refreshRooms } = useRooms();
  const room = asked ?? rooms[0]?.name ?? "";
  // Without a room named, open the first one so the address says which it is.
  useEffect(() => {
    if (!asked && room) router.replace(settingHref("room", undefined, room));
  }, [asked, room, router]);
  const { room: info, refresh: refreshRoom } = useRoom(room);
  const { settings, refresh } = useRoomSettings(room);
  const [title, setTitle] = useState<string | null>(null);
  const [titleError, setTitleError] = useState<string | null>(null);
  const [confirmPrivate, setConfirmPrivate] = useState(false);
  const [busy, setBusy] = useState(false);
  const [visibilityError, setVisibilityError] = useState<string | null>(null);

  if (!room) {
    return (
      <SettingsPage title="Room" scope="Shared with everyone in the room.">
        <Note>There are no rooms yet. Create one from the rooms list.</Note>
      </SettingsPage>
    );
  }

  const isPrivate = info ? !info.is_public : false;
  const shownTitle = title ?? info?.title ?? "";

  const saveTitle = async () => {
    setTitleError(null);
    try {
      await setRoomTitle(room, shownTitle.trim());
      setTitle(null);
      refreshRoom();
      refreshRooms();
    } catch (err) {
      setTitleError(err instanceof Error ? err.message : String(err));
    }
  };
  const changeVisibility = async (makePrivate: boolean) => {
    setBusy(true);
    setVisibilityError(null);
    try {
      await setRoomPrivate(room, makePrivate, principal);
      setConfirmPrivate(false);
      refreshRoom();
      refreshRooms();
    } catch (err) {
      setVisibilityError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const sections = ["Chat", "Board", "Agents"] as const;

  return (
    <SettingsPage
      title={
        <span className="flex items-center gap-1.5">
          Room ·
          <Select
            aria-label="Which room"
            value={room}
            onChange={(e) => router.push(settingHref("room", undefined, e.target.value))}
            variant="ghost"
            selectClassName="font-medium text-[length:inherit] [field-sizing:content]"
          >
            {rooms.map((r) => (
              <option key={r.name} value={r.name}>
                {r.name}
              </option>
            ))}
            {!rooms.some((r) => r.name === room) && <option value={room}>{room}</option>}
          </Select>
        </span>
      }
      scope="Shared with everyone in this room, and kept in the room as memories under settings/."
      actions={
        <Link href={`/room/${encodeURIComponent(room)}`} className="text-micro text-accent hover:underline">
          Open the room
        </Link>
      }
    >
      <Section title="The room">
        <Row
          id="room.title"
          label="Name"
          help="Shown above the room instead of its address."
          below={titleError ? <Note tone="error">{titleError}</Note> : null}
        >
          <Input
            aria-label="Room name"
            value={shownTitle}
            placeholder={room}
            onChange={(e) => setTitle(e.target.value)}
            className="h-8 w-56"
          />
          <Button size="sm" variant="outline" disabled={title === null} onClick={() => void saveTitle()}>
            Save
          </Button>
        </Row>
        <Row
          id="room.visibility"
          label="Who can see it"
          help={
            isPrivate
              ? "Listed only for its owner and members."
              : "Listed for everyone on this hub."
          }
          below={
            <>
              {confirmPrivate && (
                <Confirm
                  title={`Make ${room} private?`}
                  confirmLabel="Make private"
                  busy={busy}
                  onConfirm={() => void changeVisibility(true)}
                  onCancel={() => setConfirmPrivate(false)}
                >
                  It disappears from everyone else&apos;s rooms list. Its members, and agents already in it, keep
                  working.
                </Confirm>
              )}
              {visibilityError && <Note tone="error">{visibilityError}</Note>}
            </>
          }
        >
          <Segmented
            label="Who can see it"
            value={isPrivate ? "private" : "shared"}
            options={[
              { value: "shared", label: "Shared" },
              { value: "private", label: "Private" },
            ]}
            onChange={(v) => {
              if (v === "private" && !isPrivate) {
                if (!principal) {
                  setVisibilityError("Pick who you are in Profile first: a private room is listed for its owner.");
                  return;
                }
                setConfirmPrivate(true);
              } else if (v === "shared" && isPrivate) {
                void changeVisibility(false);
              }
            }}
          />
        </Row>
      </Section>

      {sections.map((section) => (
        <Section key={section} title={section}>
          {ROOM_SETTINGS.filter((c) => c.section === section).map((copy) => {
            const Rows = copy.kind === "events" ? ChatEventsRows : SettingRow;
            return (
              <Rows
                key={copy.id}
                room={room}
                copy={copy}
                setting={settings.find((s) => s.id === copy.id)}
                onSaved={refresh}
              />
            );
          })}
        </Section>
      ))}

      <RoomConnection room={room} />
    </SettingsPage>
  );
}
