// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { splitContext } from "@/lib/message-context";

let LINKS: Record<string, string> | null = null;
let IN_APP = false;
const appCall = vi.fn();

vi.mock("@/lib/autolinks", async (importActual) => ({
  ...(await importActual<typeof import("@/lib/autolinks")>()),
  useLinks: () => LINKS,
}));
vi.mock("@/lib/desktop-app", () => ({
  useHasAppSettings: () => IN_APP,
  appCall: (...args: unknown[]) => appCall(...args),
}));

const { MessageContextChip } = await import("@/components/messages/message-context-chip");

const BLOCK = [
  "```mycelium-context",
  "ref: geumul:furniture-studio/scene/kitchen",
  "label: Kitchen scene",
  "url: https://geumul.example/open/furniture-studio/scene/kitchen",
  "change: 14",
  "agents: run geumul ref on this ref",
  "```",
].join("\n");

function chip(block = BLOCK) {
  const sent = splitContext(`the push-in drifts left\n\n${block}`);
  return render(<MessageContextChip block={sent.block!} context={sent.context!} />);
}

beforeEach(() => {
  LINKS = null;
  IN_APP = false;
  appCall.mockReset().mockResolvedValue({});
});

describe("<MessageContextChip />", () => {
  it("names the tool and the place, and opens the block as it was sent", async () => {
    chip();
    const open = screen.getByRole("button", { name: "Show the context sent with this message" });
    expect(open).toHaveTextContent("geumul");
    expect(open).toHaveTextContent("Kitchen scene");
    await userEvent.click(open);
    expect(await screen.findByText("Sent with this message")).toBeInTheDocument();
    expect(screen.getByText(/change: 14/)).toBeInTheDocument();
  });

  it("goes to the person's own [links] address first", () => {
    LINKS = { geumul: "https://mine.example/{id}" };
    chip();
    const go = screen.getByRole("link", { name: "Go to Kitchen scene" });
    expect(go).toHaveAttribute("href", "https://mine.example/furniture-studio%2Fscene%2Fkitchen");
    expect(go.className).toContain("text-accent");
  });

  it("goes to the block's own address, quietly, when there's no link of theirs", () => {
    chip();
    const go = screen.getByRole("link", { name: "Go to Kitchen scene" });
    expect(go).toHaveAttribute("href", "https://geumul.example/open/furniture-studio/scene/kitchen");
    expect(go.className).not.toContain("text-accent");
  });

  it("has nowhere to go without an address", () => {
    chip("```mycelium-context\nref: notebook:week-49/pricing-call\n```");
    expect(screen.queryByRole("link")).toBeNull();
    expect(screen.getByRole("button", { name: /Show the context/ })).toHaveTextContent("pricing-call");
  });

  it("offers to save the block's address only in the desktop app", async () => {
    chip();
    await userEvent.click(screen.getByRole("button", { name: /Show the context/ }));
    expect(screen.queryByRole("button", { name: /Use this address/ })).toBeNull();
  });

  it("saves the address as a [links] entry through the app, which asks first", async () => {
    IN_APP = true;
    chip();
    await userEvent.click(screen.getByRole("button", { name: /Show the context/ }));
    await userEvent.click(await screen.findByRole("button", { name: "Use this address for geumul links" }));
    expect(appCall).toHaveBeenCalledWith("save_link", {
      scheme: "geumul",
      address: "https://geumul.example/open/{id}",
    });
  });

  it("says why when the save didn't happen", async () => {
    IN_APP = true;
    appCall.mockRejectedValueOnce(new Error("geumul: only an http or https address is used"));
    chip();
    await userEvent.click(screen.getByRole("button", { name: /Show the context/ }));
    await userEvent.click(await screen.findByRole("button", { name: /Use this address/ }));
    expect(await screen.findByText("geumul: only an http or https address is used")).toBeInTheDocument();
  });
});
