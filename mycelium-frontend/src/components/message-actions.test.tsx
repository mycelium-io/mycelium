// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

const createTask = vi.fn().mockResolvedValue({ key: "work/ship-it", episode: "urn:e:t9" });
const createThread = vi.fn().mockResolvedValue({ key: "threads/the-strcase-utils-pin-is-merged", episode: "urn:e:th1" });
const copyText = vi.fn().mockResolvedValue(undefined);

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  createTask: (...args: unknown[]) => createTask(...args),
  createThread: (...args: unknown[]) => createThread(...args),
}));
vi.mock("@/lib/clipboard", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/clipboard")>()),
  copyText: (text: string) => copyText(text),
}));
const roomUploads = vi.hoisted(() => ({ uploads: [] as import("@/lib/api").Upload[] }));
vi.mock("@/lib/room-data", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/room-data")>()),
  useRoomUploads: () => ({ uploads: roomUploads.uploads, loading: false }),
}));
const saved = vi.hoisted(() => [] as string[]);
vi.mock("@/lib/upload-zip", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/upload-zip")>()),
  zipUploads: async (uploads: { name: string }[]) => new Blob(uploads.map((u) => u.name)),
  saveBlob: (_blob: Blob, name: string) => void saved.push(name),
}));
vi.mock("@/components/current-user", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/components/current-user")>()),
  useCurrentUser: () => ({ principal: "julia" }),
}));

import { KeymapProvider, useKeyScope } from "@/components/keymap-provider";
import { MessageActions } from "@/components/message-actions";
import { COMPOSER_INSERT_EVENT, type ComposerInsert } from "@/lib/message-actions";
import type { MessageThread } from "@/lib/room-data";

// The room page declares its keys live; a message's keys are among them.
function InRoom() {
  useKeyScope("room");
  return null;
}

function Row(props: {
  onOpenThread?: (episode: string) => void;
  time?: string;
  threads?: boolean;
  thread?: MessageThread | null;
}) {
  return (
    <KeymapProvider>
      <InRoom />
      <div data-testid="row">
        <p>the strcase-utils pin is merged</p>
        <MessageActions roomName="demo" messageId="m1" content="the strcase-utils pin is merged" sender="builder" {...props} />
      </div>
    </KeymapProvider>
  );
}

function inserts(): ComposerInsert[] {
  const seen: ComposerInsert[] = [];
  window.addEventListener(COMPOSER_INSERT_EVENT, (e) => seen.push((e as CustomEvent<ComposerInsert>).detail));
  return seen;
}

beforeEach(() => {
  createTask.mockClear();
  createThread.mockClear();
  copyText.mockClear();
});

describe("<MessageActions /> a selection in the message", () => {
  function TwoRows() {
    return (
      <KeymapProvider>
        <InRoom />
        {(["m1", "m2"] as const).map((id) => (
          <div key={id} data-testid={id}>
            <div data-message-text="">
              <p>{id === "m1" ? "@reviewer the refund retries keep the key" : "second message here"}</p>
            </div>
            <MessageActions roomName="demo" messageId={id} content="whole message" sender="builder" />
          </div>
        ))}
      </KeymapProvider>
    );
  }

  /** Selects `from`..`to` of the text in message `id` (the end in `toId`'s, when given), as a drag ends. */
  async function select(id: string, from: number, to: number, toId = id) {
    const textOf = (m: string) => screen.getByTestId(m).querySelector("p")!.firstChild!;
    const range = document.createRange();
    range.setStart(textOf(id), from);
    range.setEnd(textOf(toId), to);
    const s = document.getSelection()!;
    s.removeAllRanges();
    s.addRange(range);
    document.dispatchEvent(new Event("selectionchange"));
    await new Promise((r) => requestAnimationFrame(r));
  }

  beforeEach(() => document.getSelection()?.removeAllRanges());

  it("swaps the hover bar for the selection's bar, in that message only", async () => {
    render(<TwoRows />);
    fireEvent.mouseEnter(screen.getByTestId("m1"));
    expect(screen.getByRole("toolbar", { name: "Message actions" })).toBeInTheDocument();
    await select("m1", 14, 28);
    const bar = await screen.findByRole("toolbar", { name: "Selection actions" });
    expect(screen.getByTestId("m1")).toContainElement(bar);
    expect(screen.queryByRole("toolbar", { name: "Message actions" })).toBeNull();
    expect(screen.getAllByRole("toolbar")).toHaveLength(1);
  });

  it("draws no bar for a selection across two messages", async () => {
    render(<TwoRows />);
    await select("m1", 14, 6, "m2");
    expect(screen.queryByRole("toolbar", { name: "Selection actions" })).toBeNull();
  });

  it("quotes the selection, its mentions silenced, and asks with the member list's @", async () => {
    const seen = inserts();
    render(<TwoRows />);
    await select("m1", 0, 28);
    fireEvent.click(await screen.findByRole("button", { name: "Quote" }));
    expect(seen.at(-1)?.text).toBe("> @~builder: @~reviewer the refund retries\n\n");
    await select("m1", 14, 28);
    fireEvent.click(await screen.findByRole("button", { name: "Ask someone about it" }));
    expect(seen.at(-1)?.text).toBe("> @~builder: refund retries\n\n@");
  });

  it("copies the selection, makes a task of it, and finds it", async () => {
    const found: string[] = [];
    window.addEventListener("mycelium:find-text", (e) => found.push((e as CustomEvent<{ text: string }>).detail.text));
    render(<TwoRows />);
    await select("m1", 14, 28);
    fireEvent.click(await screen.findByRole("button", { name: "Copy" }));
    expect(copyText).toHaveBeenCalledWith("refund retries");
    fireEvent.click(screen.getByRole("button", { name: "Find in the room" }));
    // One phrase, so find looks for the words together.
    expect(found).toEqual(['"refund retries"']);
    await select("m1", 14, 28);
    fireEvent.click(await screen.findByRole("button", { name: "Make a task" }));
    await waitFor(() => expect(createTask).toHaveBeenCalled());
    const [, task] = createTask.mock.calls[0] as [string, { title: string; content: string }];
    expect(task.title).toBe("refund retries");
    expect(task.content).toContain("> refund retries");
  });
});

describe("<MessageActions /> files", () => {
  const file = (name: string) => ({
    name,
    key: `uploads/${name}`,
    filename: name,
    kind: "text" as const,
    content_type: "text/plain",
    size: 10,
    sha256: name,
    created_by: "julia",
    created_at: "2026-11-14T12:00:00Z",
    url: `/api/rooms/demo/uploads/${name}/raw`,
  });

  function withFiles(names: string[]) {
    roomUploads.uploads = names.map(file);
    render(
      <KeymapProvider>
        <InRoom />
        <div data-testid="row">
          <MessageActions
            roomName="demo"
            messageId="m2"
            content={`the notes ${names.map((n) => `[[uploads/${n}]]`).join(" ")}`}
            sender="builder"
          />
        </div>
      </KeymapProvider>,
    );
    fireEvent.mouseEnter(screen.getByTestId("row"));
  }

  it("offers no Download all for a message with one file", () => {
    withFiles(["notes.md"]);
    expect(screen.queryByRole("button", { name: /Download all/ })).toBeNull();
  });

  it("saves a message's files as one zip from beside Copy link", async () => {
    saved.length = 0;
    withFiles(["notes.md", "lockfile.csv"]);
    const names = screen.getAllByRole("button").map((b) => b.getAttribute("aria-label"));
    expect(names.indexOf("Download all 2 files")).toBe(names.indexOf("Copy link") + 1);
    fireEvent.click(screen.getByRole("button", { name: "Download all 2 files" }));
    await waitFor(() => expect(saved).toHaveLength(1));
    expect(saved[0]).toMatch(/^demo-\d{4}-\d{2}-\d{2}-\d{4}\.zip$/);
  });
});

describe("<MessageActions /> threads", () => {
  const started: MessageThread = {
    key: "threads/the-strcase-utils-pin-is-merged",
    episode: "urn:e:th1",
    title: "the strcase-utils pin is merged",
    from: "m1",
    replies: { replies: 2, repliers: ["reviewer"] },
    task: null,
  };

  it("orders the bar reaction, reply, quote, task, thread, then copy and link", () => {
    render(<Row threads />);
    fireEvent.mouseEnter(screen.getByTestId("row"));
    const names = screen.getAllByRole("button").map((b) => b.getAttribute("aria-label") ?? b.textContent);
    expect(names.slice(0, 7)).toEqual([
      "Add a reaction",
      "Reply to @builder",
      "Quote",
      "Make a task",
      "Start a thread",
      "Copy text",
      "Copy link",
    ]);
  });

  it("starts a thread from the message and opens it", async () => {
    const onOpenThread = vi.fn();
    render(<Row threads onOpenThread={onOpenThread} />);
    fireEvent.mouseEnter(screen.getByTestId("row"));
    await userEvent.click(screen.getByRole("button", { name: "Start a thread" }));
    await waitFor(() => expect(onOpenThread).toHaveBeenCalledWith("urn:e:th1"));
    expect(createThread).toHaveBeenCalledWith("demo", { from: "m1", handle: "julia" });
  });

  it("opens the thread a message already has, starting none", async () => {
    const onOpenThread = vi.fn();
    render(<Row threads thread={started} onOpenThread={onOpenThread} />);
    fireEvent.mouseEnter(screen.getByTestId("row"));
    await userEvent.click(screen.getByRole("button", { name: "Open the thread" }));
    expect(onOpenThread).toHaveBeenCalledWith("urn:e:th1");
    expect(createThread).not.toHaveBeenCalled();
  });

  it("says why when a thread can't be started", async () => {
    createThread.mockRejectedValueOnce(new Error("No message m1 in the channel"));
    render(<Row threads />);
    fireEvent.mouseEnter(screen.getByTestId("row"));
    await userEvent.click(screen.getByRole("button", { name: "Start a thread" }));
    expect(
      await screen.findByRole("button", { name: "Couldn't start the thread: No message m1 in the channel" }),
    ).toBeInTheDocument();
  });

  it("offers no thread inside one", () => {
    render(<Row />);
    fireEvent.mouseEnter(screen.getByTestId("row"));
    expect(screen.queryByRole("button", { name: "Start a thread" })).toBeNull();
  });
});

describe("<MessageActions />", () => {
  it("draws nothing until its message is hovered, and goes when the pointer leaves", () => {
    render(<Row />);
    expect(screen.queryByRole("toolbar")).toBeNull();
    fireEvent.mouseEnter(screen.getByTestId("row"));
    expect(screen.getByRole("toolbar", { name: "Message actions" })).toBeInTheDocument();
    fireEvent.mouseLeave(screen.getByTestId("row"));
    expect(screen.queryByRole("toolbar")).toBeNull();
  });

  it("replies and quotes into the room's composer", async () => {
    const seen = inserts();
    render(<Row />);
    fireEvent.mouseEnter(screen.getByTestId("row"));
    await userEvent.click(screen.getByRole("button", { name: "Reply to @builder" }));
    await userEvent.click(screen.getByRole("button", { name: "Quote" }));
    // A message in the channel, so the room's own composer takes them; each
    // says the row it came from, for a thread open in two places.
    const row = screen.getByTestId("row");
    expect(seen).toEqual([
      { room: "demo", episode: null, text: "@builder ", from: expect.any(HTMLElement) },
      {
        room: "demo",
        episode: null,
        text: "> @~builder: the strcase-utils pin is merged\n\n",
        from: expect.any(HTMLElement),
      },
    ]);
    expect(seen.every((d) => d.from && row.contains(d.from))).toBe(true);
  });

  it("answers R, Q and C only while its message is hovered", async () => {
    const seen = inserts();
    render(<Row />);
    await userEvent.keyboard("c");
    expect(copyText).not.toHaveBeenCalled();
    fireEvent.mouseEnter(screen.getByTestId("row"));
    await userEvent.keyboard("c");
    expect(copyText).toHaveBeenCalledWith("the strcase-utils pin is merged");
    await userEvent.keyboard("r");
    expect(seen.at(-1)).toMatchObject({ room: "demo", episode: null, text: "@builder " });
  });

  it("makes a task from the message and opens its thread", async () => {
    const onOpenThread = vi.fn();
    render(<Row onOpenThread={onOpenThread} />);
    fireEvent.mouseEnter(screen.getByTestId("row"));
    await userEvent.click(screen.getByRole("button", { name: "Make a task" }));
    await waitFor(() => expect(onOpenThread).toHaveBeenCalledWith("urn:e:t9"));
    expect(createTask).toHaveBeenCalledWith("demo", {
      title: "the strcase-utils pin is merged",
      content: expect.stringContaining("> the strcase-utils pin is merged\n\nFrom [a message](") as unknown as string,
      handle: "julia",
    });
  });

  it("shows a follow-up line's time in the bar", () => {
    render(<Row time="09:41" />);
    fireEvent.mouseEnter(screen.getByTestId("row"));
    expect(screen.getByRole("toolbar")).toHaveTextContent("09:41");
  });
});
