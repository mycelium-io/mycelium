// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<object>()),
  fetchMemory: vi.fn(),
  fetchMemoryLinks: vi.fn(async (_room: string, key: string) => ({ key, outbound: [], backlinks: [] })),
}));
vi.mock("@/lib/view-assets", () => ({
  loadViewAsset: vi.fn(async (name: string) => `window.${name} = {};`),
}));

import { MarkdownContent } from "@/components/markdown-content";
import { fetchMemory } from "@/lib/api";
import { PAGE_CAP } from "@/lib/page-blocks";
import { renderWithSWR } from "@/test/swr";

const page = (source: string) => "```mycelium-html\n" + source + "\n```";

/** Says something to the app as the frame titled `title` would. */
function fromFrame(title: string, data: unknown) {
  const frame = screen.getByTitle(title) as HTMLIFrameElement;
  act(() => {
    window.dispatchEvent(new MessageEvent("message", { data, source: frame.contentWindow as Window }));
  });
  return frame;
}

/** Runs the page waiting in a message, and gives its frame. */
async function run(title: string) {
  await userEvent.click(await screen.findByRole("button", { name: "Run" }));
  return (await screen.findByTitle(title)) as HTMLIFrameElement;
}

describe("a page written in a message", () => {
  it("waits for a click to run, showing its alt line until then", async () => {
    renderWithSWR(<MarkdownContent room="checkout">{page("alt: Open PRs by status.\n<table></table>")}</MarkdownContent>);
    expect(await screen.findByText("Open PRs by status.")).toBeInTheDocument();
    expect(screen.queryByTitle("Open PRs by status.")).toBeNull();
    await run("Open PRs by status.");
    expect(screen.queryByRole("button", { name: "Run" })).toBeNull();
  });

  it("is held to the chat's look: its font, size and headings are the chat's", async () => {
    renderWithSWR(<MarkdownContent room="checkout">{page("alt: Big heading.\n<h1 style=\"font-size:60px\">Hi</h1>")}</MarkdownContent>);
    const frame = await run("Big heading.");
    const doc = frame.getAttribute("srcdoc") ?? "";
    // The message's own style comes after the page's defaults and wins over the page's.
    expect(doc).toMatch(/h1 \{ font-size: 1\.2em !important; \}/);
    expect(doc).toMatch(/font-size: 14px !important/);
  });

  it("draws in the page frame, named by its alt", async () => {
    renderWithSWR(<MarkdownContent room="checkout">{page("alt: Open PRs by status.\n<table></table>")}</MarkdownContent>);
    const frame = await run("Open PRs by status.");
    expect(frame.getAttribute("sandbox")).toBe("allow-scripts");
    expect(frame.getAttribute("srcdoc")).toContain("<table></table>");
    // The key lines are the app's, not the page's.
    expect(frame.getAttribute("srcdoc")).not.toContain("alt: Open PRs");
  });

  it("offers to open what it asks for, and opens it only on a click", async () => {
    const onLinkClick = vi.fn();
    renderWithSWR(
      <MarkdownContent room="checkout" onLinkClick={onLinkClick}>
        {page("alt: A chart.\n<button>go</button>")}
      </MarkdownContent>,
    );
    await run("A chart.");
    fromFrame("A chart.", { type: "mycelium:open", key: "work/fix-refunds" });
    expect(onLinkClick).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Open work/fix-refunds" }));
    expect(onLinkClick).toHaveBeenCalledWith("work/fix-refunds");
  });

  it("is capped in a message, and Show all lifts the cap", async () => {
    renderWithSWR(<MarkdownContent room="checkout">{page("alt: A long table.\n<table></table>")}</MarkdownContent>);
    await run("A long table.");
    const frame = fromFrame("A long table.", { type: "mycelium:size", height: 1400 });
    expect(frame.style.height).toBe(`${PAGE_CAP}px`);
    await userEvent.click(screen.getByRole("button", { name: "Show all" }));
    expect(frame.style.height).toBe("1400px");
  });
});

describe("a page memory embedded in a message", () => {
  beforeEach(() => {
    vi.mocked(fetchMemory).mockReset();
  });

  it("draws the page of a view: html memory named alone on a line", async () => {
    vi.mocked(fetchMemory).mockResolvedValue({
      key: "views/open-prs",
      value: "Open PRs.\n\n```html\n<ul id=\"prs\"></ul>\n```",
      version: 3,
      created_by: "lead",
      meta: { view: "html" },
    } as never);
    const onLinkClick = vi.fn();
    renderWithSWR(
      <MarkdownContent room="checkout" onLinkClick={onLinkClick}>
        {"Here's where they stand:\n\n![[views/open-prs]]"}
      </MarkdownContent>,
    );
    // Until it runs, it reads as its description's first line.
    expect(await screen.findByText("Open PRs.")).toBeInTheDocument();
    const frame = await run("views/open-prs, a page");
    expect(frame.getAttribute("srcdoc")).toContain('<ul id="prs"></ul>');
    // A tall one is capped, and Show all opens the memory in its tab.
    fromFrame("views/open-prs, a page", { type: "mycelium:size", height: 2000 });
    await userEvent.click(screen.getByRole("button", { name: "Show all" }));
    expect(onLinkClick).toHaveBeenCalledWith("views/open-prs");
  });

  it("leaves any other memory as the link it always was", async () => {
    vi.mocked(fetchMemory).mockResolvedValue({ key: "context/goal", value: "Ship it.", version: 1, created_by: "lead", meta: {} } as never);
    renderWithSWR(<MarkdownContent room="checkout">{"![[context/goal]]"}</MarkdownContent>);
    await waitFor(() => expect(fetchMemory).toHaveBeenCalledWith("checkout", "context/goal"));
    expect(screen.queryByTitle(/a page/)).toBeNull();
    expect(screen.getByText("context/goal")).toBeInTheDocument();
  });

  it("leaves a plain [[link]] to a page a link", () => {
    renderWithSWR(<MarkdownContent room="checkout">{"See [[views/open-prs]]."}</MarkdownContent>);
    expect(fetchMemory).not.toHaveBeenCalled();
    expect(screen.queryByTitle(/a page/)).toBeNull();
  });
});
