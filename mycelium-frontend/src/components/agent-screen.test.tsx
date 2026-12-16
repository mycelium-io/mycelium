// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Runner } from "@/lib/api";
import { renderWithSWR } from "@/test/swr";
import { parseAnsi } from "@/lib/ansi";
import { AgentScreen, STREAMED_LOCALLY, ScreenLines, cropScreen } from "./agent-screen";

let runners: Runner[] = [];
vi.mock("@/lib/runners", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/runners")>()),
  useRunners: () => ({ runners, connected: runners, loading: false, refresh: () => {} }),
}));

function runner(id: string, agents: { room: string; handle: string; pane: string }[]): Runner {
  return {
    id,
    label: id === "here" ? "julias-mbp" : "toms-laptop",
    owner: null,
    platform: "darwin-arm64",
    version: "3.0.0",
    herdr: true,
    roots: [],
    frameworks: [],
    agents: agents.map((a) => ({
      ...a,
      framework: "claude",
      status: "running",
      cwd: null,
      started_at: "",
      detail: null,
    })),
    connected: true,
    last_seen: "",
    started_at: "",
  };
}

const calls: [string, unknown][] = [];
/** What @builder's terminal shows on the app's next read. */
let builderScreen = "\x1b[32m● Reading package-lock.json\x1b[0m\r\n> ";

/**
 * The desktop app's own hub UI: its user agent, and the command bridge it
 * alone has. Its registry of agents holds @builder of dependencies; `machine` is
 * what it answers for which machine it is, null when it has no runner id.
 */
function inTheApp(machine: string | null = "here", refuse?: string) {
  vi.spyOn(navigator, "userAgent", "get").mockReturnValue("Mozilla/5.0 (Macintosh) MyceliumDesktop/3.0.0");
  (globalThis as Record<string, unknown>).__TAURI_INTERNALS__ = {
    invoke: async (command: string, args?: Record<string, unknown>) => {
      calls.push([command, args]);
      if (refuse) throw refuse;
      if (command === "this_machine") return machine;
      if (command === "agent_screen") {
        if (args?.room === "dependencies" && args?.handle === "builder")
          return { pane: "w3:p1", text: builderScreen };
        throw "That agent isn't running in a terminal on this machine.";
      }
      return null;
    },
  };
}

beforeEach(() => {
  calls.length = 0;
  runners = [];
  builderScreen = "\x1b[32m● Reading package-lock.json\x1b[0m\r\n> ";
});

afterEach(() => {
  vi.restoreAllMocks();
  delete (globalThis as Record<string, unknown>).__TAURI_INTERNALS__;
});

/** A full-screen interface drawn in the middle of a big terminal, the way
 *  OpenCode draws its start screen: blank rows and columns all round it. */
function centered(): string {
  const rows = Array.from({ length: 40 }, () => " ".repeat(160));
  rows[12] = " ".repeat(70) + "opencode";
  rows[13] = " ".repeat(70) + "v1.0";
  rows[20] = " ".repeat(60) + "\x1b[1m┃ Read your notes\x1b[0m";
  rows[38] = " ".repeat(140) + "~/exporter";
  return rows.join("\r\n");
}

describe("cropping a screen to what's drawn", () => {
  it("cuts the blank margins, and every run of blank rows inside down to one", () => {
    const { lines, cols } = cropScreen(parseAnsi(centered()));
    const text = lines.map((runs) => runs.map((r) => r.text).join("").trimEnd());
    expect(text).toEqual([
      "          opencode",
      "          v1.0",
      "",
      "┃ Read your notes",
      "",
      "                                                                                ~/exporter",
    ]);
    expect(cols).toBe(90);
    // Styles survive the cut.
    expect(lines[3].some((r) => r.text.includes("Read") && r.style.bold)).toBe(true);
  });

  it("is nothing for a screen with nothing drawn on it", () => {
    expect(cropScreen(parseAnsi(Array(30).fill(" ".repeat(120)).join("\r\n")))).toEqual({ lines: [], cols: 0 });
  });
});

describe("an agent's terminal, fitted into a small box", () => {
  it("shows what a full-screen interface drew, not its blank corner", async () => {
    inTheApp();
    builderScreen = centered();
    renderWithSWR(<AgentScreen room="dependencies" handle="builder" fit />);
    expect(await screen.findByText("opencode")).toBeInTheDocument();
    expect(screen.getByText("~/exporter")).toBeInTheDocument();
  });

  it("says it's starting up while its screen is still blank", async () => {
    inTheApp();
    builderScreen = Array(30).fill(" ".repeat(120)).join("\r\n");
    renderWithSWR(<AgentScreen room="dependencies" handle="builder" fit />);
    expect(await screen.findByText("Starting up")).toBeInTheDocument();
  });
});

describe("an agent's terminal", () => {
  it("shows live from this machine, and says nothing goes to the hub", async () => {
    inTheApp();
    runners = [runner("here", [{ room: "dependencies", handle: "builder", pane: "w3:p1" }])];
    renderWithSWR(<AgentScreen room="dependencies" handle="builder" />);

    expect(await screen.findByText("● Reading package-lock.json")).toBeInTheDocument();
    expect(screen.getByText(STREAMED_LOCALLY)).toBeInTheDocument();
    // Its info icon says what private means.
    expect(screen.getByRole("button", { name: /never goes to the hub/ })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Open its terminal/ })).toHaveAttribute(
      "href",
      "mycelium://terminal?pane=w3%3Ap1",
    );
    // Read from the app by naming the agent, never a pane, and from nowhere else.
    expect(calls).toContainEqual(["agent_screen", { room: "dependencies", handle: "builder" }]);
  });

  it("shows the screen whatever the hub's list says, when the app has the agent", async () => {
    // An app that hasn't got a runner id (its runner is someone else's, or
    // not up yet) still knows its own agents.
    inTheApp(null);
    renderWithSWR(<AgentScreen room="dependencies" handle="builder" />);
    expect(await screen.findByText("● Reading package-lock.json")).toBeInTheDocument();
  });

  it("keeps its usual text size in a wide view, and a dark terminal's colors readable on a light page", async () => {
    // A light page, a view 1200px wide and characters 6px wide at its usual 12px.
    const real = window.getComputedStyle;
    vi.spyOn(window, "getComputedStyle").mockImplementation(
      (el) =>
        ({
          color: "rgb(30, 30, 30)",
          backgroundColor: "rgb(250, 245, 230)",
          fontSize: "12px",
          fontFamily: "monospace",
          paddingLeft: "12px",
          paddingRight: "12px",
          getPropertyValue: (name: string) => real(el).getPropertyValue(name),
        }) as unknown as CSSStyleDeclaration,
    );
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(1200);
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue({ width: 120 } as DOMRect);
    inTheApp();
    renderWithSWR(<AgentScreen room="dependencies" handle="builder" />);

    const line = await screen.findByText("● Reading package-lock.json");
    // Short lines in a wide view are no reason to grow the text.
    expect(screen.getByLabelText("Its terminal").style.fontSize).toBe("");
    // The terminal's green, picked for a dark background, is darkened to be read on cream.
    await waitFor(() => expect(line.style.color).not.toBe("rgb(78, 154, 6)"));
    expect(line.style.color).toMatch(/^rgb\(/);
  });

  it("opens at the bottom of the scrollback, where the terminal is now", async () => {
    // A view over a terminal with more lines than fit shows the newest, not
    // the oldest lines it was handed.
    vi.spyOn(HTMLElement.prototype, "scrollHeight", "get").mockReturnValue(1000);
    vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(200);
    inTheApp();
    renderWithSWR(<AgentScreen room="dependencies" handle="builder" />);
    const view = await screen.findByLabelText("Its terminal");
    expect(view.scrollTop).toBe(1000);
  });

  it("holds what was on it while scrolled up, and follows again back at the bottom", async () => {
    vi.spyOn(HTMLElement.prototype, "scrollHeight", "get").mockReturnValue(1000);
    vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(200);
    inTheApp();
    renderWithSWR(<AgentScreen room="dependencies" handle="builder" />);
    const view = await screen.findByLabelText("Its terminal");
    await screen.findByText("● Reading package-lock.json");

    // Scrolled up to read; the terminal moves on meanwhile.
    view.scrollTop = 100;
    fireEvent.scroll(view);
    builderScreen = "● Running the tests\r\n> ";
    await waitFor(() => expect(calls.filter(([c]) => c === "agent_screen").length).toBeGreaterThan(1), {
      timeout: 3000,
    });
    expect(screen.getByText("● Reading package-lock.json")).toBeInTheDocument();
    expect(screen.queryByText("● Running the tests")).not.toBeInTheDocument();

    // Back at the bottom: where the terminal is now.
    view.scrollTop = 800;
    fireEvent.scroll(view);
    expect(await screen.findByText("● Running the tests")).toBeInTheDocument();
  });

  it("names your other machine when the app says the agent isn't here", async () => {
    inTheApp();
    runners = [runner("elsewhere", [{ room: "dependencies", handle: "api", pane: "w1:p1" }])];
    renderWithSWR(<AgentScreen room="dependencies" handle="api" />);

    expect(await screen.findByText(/@api runs on toms-laptop/)).toBeInTheDocument();
    expect(screen.queryByText(STREAMED_LOCALLY)).not.toBeInTheDocument();
  });

  it("in the app, on a page the app doesn't count as its own, says why", async () => {
    inTheApp("here", "Not available to this page.");
    renderWithSWR(<AgentScreen room="dependencies" handle="builder" />);
    expect(await screen.findByText(/connected to one elsewhere/)).toBeInTheDocument();
  });

  it("says someone else's agent's terminal is theirs", async () => {
    inTheApp();
    renderWithSWR(<AgentScreen room="dependencies" handle="web" runner="toms-runner" />);
    expect(await screen.findByText(/someone else's machine/)).toBeInTheDocument();
  });

  it("outside the desktop app, points there and reads nothing", () => {
    runners = [runner("here", [{ room: "dependencies", handle: "builder", pane: "w3:p1" }])];
    renderWithSWR(<AgentScreen room="dependencies" handle="builder" />);
    expect(screen.getByText(/shows in the desktop app, for agents on that computer/)).toBeInTheDocument();
    expect(screen.queryByText(STREAMED_LOCALLY)).not.toBeInTheDocument();
  });

  it("in the app on a hub elsewhere, says why and never to open the app", async () => {
    vi.spyOn(navigator, "userAgent", "get").mockReturnValue("Mozilla/5.0 (Macintosh) MyceliumDesktop/3.0.0");
    // Client mode: the page is another hub's, so it has no way to ask the app.
    runners = [runner("here", [{ room: "dependencies", handle: "builder", pane: "w3:p1" }])];
    renderWithSWR(<AgentScreen room="dependencies" handle="builder" />);
    expect(await screen.findByText(/connected to one elsewhere/)).toBeInTheDocument();
    expect(screen.queryByText(/desktop app/)).not.toBeInTheDocument();
  });
});

describe("the screen lines on an agent's card", () => {
  it("shows its last lines when it runs here, and opens its terminal on a click", async () => {
    inTheApp();
    const onOpen = vi.fn();
    renderWithSWR(<ScreenLines room="dependencies" handle="builder" onOpen={onOpen} />);
    expect(await screen.findByText("● Reading package-lock.json")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Open @builder's terminal" }));
    expect(onOpen).toHaveBeenCalled();
  });

  it("shows nothing for an agent that isn't on this machine", async () => {
    inTheApp();
    const { container } = renderWithSWR(<ScreenLines room="dependencies" handle="api" />);
    await vi.waitFor(() => expect(calls).toContainEqual(["agent_screen", { room: "dependencies", handle: "api" }]));
    expect(container).toBeEmptyDOMElement();
  });

  it("shows nothing outside the app, and asks it nothing", () => {
    const { container } = renderWithSWR(<ScreenLines room="dependencies" handle="builder" />);
    expect(container).toBeEmptyDOMElement();
    expect(calls).toEqual([]);
  });
});
