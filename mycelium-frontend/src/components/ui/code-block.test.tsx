// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CodeBlock } from "@/components/ui/code-block";
import { TooltipProvider } from "@/components/ui/tooltip";
import { __resetClientSettingsCache, setClientSetting } from "@/lib/client-settings";

const LONG = "mycelium memory set context/review --as reviewer -m view=html -m uses=marked ".repeat(3);

const draw = (ui: React.ReactElement) => render(<TooltipProvider>{ui}</TooltipProvider>);
const pre = (container: HTMLElement, i = 0) => container.querySelectorAll("pre")[i] as HTMLElement;

beforeEach(() => {
  window.localStorage.clear();
  __resetClientSettingsCache();
});
afterEach(() => vi.restoreAllMocks());

describe("<CodeBlock />", () => {
  it("wraps long lines by default", () => {
    const { container } = draw(<CodeBlock text={LONG} />);
    expect(pre(container)).toHaveClass("whitespace-pre-wrap");
    expect(screen.getByRole("button", { name: "Wrap long lines" })).toHaveAttribute("aria-pressed", "true");
  });

  it("keeps lines whole when the reader's setting says so", () => {
    setClientSetting("code.wrap", false);
    const { container } = draw(<CodeBlock text={LONG} />);
    expect(pre(container)).toHaveClass("whitespace-pre", "overflow-x-auto");
    expect(screen.getByRole("button", { name: "Wrap long lines" })).toHaveAttribute("aria-pressed", "false");
  });

  it("flips wrapping for its own block only, and leaves the setting alone", async () => {
    const { container } = draw(
      <>
        <CodeBlock text={LONG} />
        <CodeBlock text={LONG} />
      </>,
    );
    await userEvent.click(screen.getAllByRole("button", { name: "Wrap long lines" })[0]);
    expect(pre(container, 0)).toHaveClass("whitespace-pre");
    expect(pre(container, 0)).not.toHaveClass("whitespace-pre-wrap");
    expect(pre(container, 1)).toHaveClass("whitespace-pre-wrap");
    __resetClientSettingsCache();
    expect(JSON.parse(window.localStorage.getItem("mycelium.settings") ?? "{}")["code.wrap"]).toBeUndefined();
  });

  it("copies its text, not what it draws", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    draw(
      <CodeBlock text='{"a": 1}'>
        <span>highlighted</span>
      </CodeBlock>,
    );
    expect(screen.getByText("highlighted")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Copy" }));
    expect(writeText).toHaveBeenCalledWith('{"a": 1}');
    expect(await screen.findByRole("button", { name: "Copied" })).toBeInTheDocument();
  });

  it("has no Copy of its own where its frame already has one", () => {
    draw(<CodeBlock text={LONG} copy={false} />);
    expect(screen.queryByRole("button", { name: "Copy" })).toBeNull();
    expect(screen.getByRole("button", { name: "Wrap long lines" })).toBeInTheDocument();
  });
});

describe("<CodeBlock code /> its language", () => {
  const PY = "def refund(order):\n    return None";

  it("draws a fence's language in its colors, with the language beside wrap", async () => {
    const { container } = draw(<CodeBlock code fence="py" text={PY} />);
    expect(screen.getByRole("button", { name: "Language: Python" })).not.toHaveClass("italic");
    await waitFor(() => expect(container.querySelector(".token.keyword")).toHaveTextContent("def"));
    expect(pre(container)).toHaveTextContent(PY.replace(/\s+/g, " "), { normalizeWhitespace: true });
  });

  it("shows a guess as a guess, and a block with no clear answer as plain text", () => {
    draw(
      <>
        <CodeBlock code text={PY} />
        <CodeBlock code text="refund tests pass on staging" />
      </>,
    );
    expect(screen.getByRole("button", { name: "Language: Python" })).toHaveClass("italic");
    expect(screen.getByRole("button", { name: "Language: Plain text" })).toBeInTheDocument();
  });

  it("keeps a fence's own name it doesn't highlight, drawn plain", () => {
    const { container } = draw(<CodeBlock code fence="cobol" text={PY} />);
    expect(screen.getByRole("button", { name: "Language: cobol" })).toBeInTheDocument();
    expect(container.querySelector(".token")).toBeNull();
  });

  it("leaves a long paste plain, past the length or the lines that are colored, with the picker still there", async () => {
    const long = `${PY}\n${"x = 1\n".repeat(2_001)}`;
    const wide = `${PY}\n${"#".repeat(50_001)}`;
    const { container } = draw(
      <>
        <CodeBlock code fence="python" text={long} />
        <CodeBlock code fence="python" text={wide} />
        <CodeBlock code fence="python" text={PY} />
      </>,
    );
    expect(screen.getAllByRole("button", { name: "Language: Python" })).toHaveLength(3);
    // The short one colors, so Prism has loaded; the long ones stay plain.
    await waitFor(() => expect(container.querySelectorAll("pre")[2].querySelector(".token")).not.toBeNull());
    expect(container.querySelectorAll("pre")[0].querySelector(".token")).toBeNull();
    expect(container.querySelectorAll("pre")[1].querySelector(".token")).toBeNull();
  });

  it("draws a block as the language picked, for this reader, and keeps it after a reload", async () => {
    const first = draw(<CodeBlock code fence="python" text={PY} />);
    await userEvent.click(screen.getByRole("button", { name: "Language: Python" }));
    await userEvent.click(await screen.findByRole("button", { name: "Plain text" }));
    expect(screen.getByRole("button", { name: "Language: Plain text" })).toBeInTheDocument();
    expect(first.container.querySelector(".token")).toBeNull();
    first.unmount();
    draw(<CodeBlock code fence="python" text={PY} />);
    expect(await screen.findByRole("button", { name: "Language: Plain text" })).toBeInTheDocument();
  });
});
