// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { render, screen } from "@testing-library/react";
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
