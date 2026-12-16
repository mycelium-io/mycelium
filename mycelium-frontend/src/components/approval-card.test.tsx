// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// An agent's ask: put to one person, answerable by anyone in the room, with a
// note on every kind. Approve sends a decision, choose the options picked, a
// question its text. Once answered it folds to the question with what was
// decided under it, and opens to the whole record.

import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { renderWithSWR } from "@/test/swr";
import type { ApprovalAsk, AskAnswer } from "@/lib/approvals";

const answerAsk = vi.fn().mockResolvedValue({});
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  answerAsk: (...args: unknown[]) => answerAsk(...args),
}));

let principal = "operator";
vi.mock("@/components/current-user", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/components/current-user")>()),
  useCurrentUser: () => ({ principal }),
}));
vi.mock("@/lib/people", () => ({
  useNames: () => new Map([["operator", "Beth Mercer"], ["tom", "Tom Becker"]]),
  nameOf: (names: Map<string, string>, handle: string) => names.get(handle),
}));

import { AskCard } from "@/components/approval-card";

const base = {
  id: "7e21c0a4",
  to: "operator",
  happens: null,
  why: null,
  undo: null,
  link: null,
  options: [],
  multiple: false,
  recommend: [],
  recommendsApprove: false,
  suggest: null,
  answer: null,
};
const approve = (over: Partial<ApprovalAsk> = {}): ApprovalAsk => ({
  ...base,
  kind: "approve",
  question: "Take strcase-utils 4.1.5 on Friday?",
  happens: "Every build installs 4.1.5.",
  undo: "Pin 4.1.2 again.",
  ...over,
});
const choose = (over: Partial<ApprovalAsk> = {}): ApprovalAsk => ({
  ...base,
  kind: "choose",
  question: "Which version do we pin?",
  options: [
    { id: "1", label: "4.1.2", detail: null },
    { id: "2", label: "4.1.5", detail: "Out four days." },
    { id: "3", label: "Wait a week", detail: null },
  ],
  recommend: ["1"],
  ...over,
});
const question = (over: Partial<ApprovalAsk> = {}): ApprovalAsk => ({
  ...base,
  kind: "question",
  question: "Which builds ran npm install?",
  ...over,
});
const answered = (over: Partial<AskAnswer>): AskAnswer => ({
  kind: "approve",
  question: "Take strcase-utils 4.1.5 on Friday?",
  for: "operator",
  by: "operator",
  at: "2026-10-30T10:42:00Z",
  decision: "approved",
  choices: [],
  chosen: [],
  text: null,
  ...over,
});

beforeEach(() => {
  principal = "operator";
  answerAsk.mockClear();
});

describe("an approve", () => {
  it("shows the question and only the facts the agent gave, as the asked person's", () => {
    renderWithSWR(<AskCard roomName="dependencies" ask={approve()} />);
    expect(screen.getByText("Needs your OK")).toBeInTheDocument();
    expect(screen.getByText("Take strcase-utils 4.1.5 on Friday?")).toBeInTheDocument();
    expect(screen.getByText("What happens")).toBeInTheDocument();
    expect(screen.queryByText("Why now")).toBeNull();
  });

  it("never approves on ⌘↵: the note may be a Decline's", async () => {
    renderWithSWR(<AskCard roomName="dependencies" ask={approve()} />);
    await userEvent.type(screen.getByRole("textbox", { name: "Note" }), "no, wait for the lockfile check{Meta>}{Enter}{/Meta}");
    expect(answerAsk).not.toHaveBeenCalled();
  });

  it("approves with the note typed beside it", async () => {
    renderWithSWR(<AskCard roomName="dependencies" ask={approve()} />);
    await userEvent.type(screen.getByRole("textbox", { name: "Note" }), "Ship it after the lockfile check");
    await userEvent.click(screen.getByRole("button", { name: /Approve/ }));
    expect(answerAsk).toHaveBeenCalledWith("dependencies", "7e21c0a4", {
      by: "operator",
      decision: "approved",
      text: "Ship it after the lockfile check",
    });
    expect(await screen.findByRole("button", { expanded: false })).toHaveTextContent("Approved · “Ship it after the lockfile check”");
  });

  it("declines, with no note needed", async () => {
    renderWithSWR(<AskCard roomName="dependencies" ask={approve()} />);
    await userEvent.click(screen.getByRole("button", { name: "Decline" }));
    expect(answerAsk).toHaveBeenCalledWith("dependencies", "7e21c0a4", { by: "operator", decision: "declined" });
  });

  it("says when the agent recommends going ahead", () => {
    renderWithSWR(<AskCard roomName="dependencies" ask={approve({ recommendsApprove: true })} />);
    expect(screen.getByText("recommended")).toBeInTheDocument();
  });
});

describe("a choose", () => {
  it("starts on the agent's pick, and sends the one picked", async () => {
    renderWithSWR(<AskCard roomName="dependencies" ask={choose()} />);
    expect(screen.getByText("Pick one")).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /4\.1\.2/ })).toBeChecked();
    await userEvent.click(screen.getByRole("radio", { name: /4\.1\.5/ }));
    expect(screen.getByRole("radio", { name: /4\.1\.2/ })).not.toBeChecked();
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(answerAsk).toHaveBeenCalledWith("dependencies", "7e21c0a4", { by: "operator", choices: ["2"] });
  });

  it("takes several when it says so, and counts them on the button", async () => {
    renderWithSWR(<AskCard roomName="dependencies" ask={choose({ multiple: true, recommend: ["1", "3"] })} />);
    expect(screen.getByText("Pick any")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("checkbox", { name: /4\.1\.5/ }));
    await userEvent.click(screen.getByRole("button", { name: "Send 3" }));
    expect(answerAsk).toHaveBeenCalledWith("dependencies", "7e21c0a4", { by: "operator", choices: ["1", "2", "3"] });
  });

  it.each([
    ["one", false],
    ["several", true],
  ])("can be answered with none of its options when it takes %s, with a note", async (_takes, multiple) => {
    // The agent's pick is ticked; None of these still sends none.
    renderWithSWR(<AskCard roomName="dependencies" ask={choose({ multiple })} />);
    await userEvent.type(screen.getByRole("textbox", { name: "Note" }), "neither is safe yet");
    await userEvent.click(screen.getByRole("button", { name: "None of these" }));
    expect(answerAsk).toHaveBeenCalledWith("dependencies", "7e21c0a4", {
      by: "operator",
      choices: [],
      text: "neither is safe yet",
    });
    // It folds to the question, with what was answered under it.
    expect(await screen.findByText(/^Chose none of the options/)).toHaveTextContent("neither is safe yet");
  });

  it("sends what's ticked on ⌘↵", async () => {
    renderWithSWR(<AskCard roomName="dependencies" ask={choose()} />);
    await userEvent.type(screen.getByRole("textbox", { name: "Note" }), "{Meta>}{Enter}{/Meta}");
    expect(answerAsk).toHaveBeenCalledWith("dependencies", "7e21c0a4", expect.objectContaining({ choices: expect.any(Array) }));
  });

  it("won't send with nothing ticked: none is its own button", async () => {
    renderWithSWR(<AskCard roomName="dependencies" ask={choose({ multiple: true, recommend: [] })} />);
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "None of these" })).toBeEnabled();
  });
});

describe("a question", () => {
  it("starts from the agent's draft, and sends the text", async () => {
    renderWithSWR(<AskCard roomName="dependencies" ask={question({ suggest: "The nightly build." })} />);
    const box = screen.getByRole("textbox", { name: "Your answer" });
    expect(box).toHaveValue("The nightly build.");
    await userEvent.type(box, " It ran on Tuesday.");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(answerAsk).toHaveBeenCalledWith("dependencies", "7e21c0a4", {
      by: "operator",
      text: "The nightly build. It ran on Tuesday.",
    });
  });

  it("won't send an empty answer", () => {
    renderWithSWR(<AskCard roomName="dependencies" ask={question()} />);
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  });
});

describe("markdown", () => {
  it("renders the question, the facts and the options as markdown", () => {
    const { container } = renderWithSWR(
      <AskCard
        roomName="dependencies"
        ask={choose({
          question: "Which **version** first?\n\n- fewer installs\n- known clean",
          why: "The `nightly` build runs Friday",
          options: [
            { id: "1", label: "**4.1.2**, as today", detail: null },
            { id: "2", label: "4.1.5 with `npm ci`", detail: null },
          ],
        })}
      />,
    );
    expect(container.querySelector("strong")?.textContent).toBe("version");
    expect(screen.getByText("fewer installs").tagName).toBe("LI");
    expect(screen.getByText("nightly").tagName).toBe("CODE");
    // An option stays one line: inline marks render, and nothing becomes a block.
    const option = screen.getByText("4.1.2").closest("label");
    expect(option?.querySelector("strong")).not.toBeNull();
    expect(option?.querySelector("p, ul, li")).toBeNull();
    expect(screen.getByText("npm ci").tagName).toBe("CODE");
  });

  it("folds to the question as one plain line", () => {
    renderWithSWR(
      <AskCard
        roomName="dependencies"
        ask={approve({
          question: "Take **strcase-utils 4.1.5** for the `nightly` build?\n\n- 212 installs, none ran the script",
          answer: {
            kind: "approve",
            question: "",
            for: "operator",
            by: "operator",
            at: "",
            decision: "approved",
            choices: [],
            chosen: [],
            text: null,
          },
        })}
      />,
    );
    // Its first paragraph, the question itself; the detail under it opens with the card.
    expect(screen.getByText("Take strcase-utils 4.1.5 for the nightly build?")).toBeInTheDocument();
  });
});

describe("skipping", () => {
  it.each([
    ["an approve", approve],
    ["a choose", choose],
  ])("skips %s with its note, and sends no answer of its own", async (_kind, make) => {
    renderWithSWR(<AskCard roomName="dependencies" ask={make()} />);
    await userEvent.type(screen.getByRole("textbox", { name: "Note" }), "not mine to call");
    await userEvent.click(screen.getByRole("button", { name: "Skip" }));
    expect(answerAsk).toHaveBeenCalledWith("dependencies", "7e21c0a4", {
      by: "operator",
      skipped: true,
      text: "not mine to call",
    });
    expect(await screen.findByText(/^Skipped/)).toHaveTextContent("not mine to call");
  });

  it("skips a question without sending its text box as a note", async () => {
    renderWithSWR(<AskCard roomName="dependencies" ask={question({ suggest: "The nightly build." })} />);
    await userEvent.click(screen.getByRole("button", { name: "Skip" }));
    expect(answerAsk).toHaveBeenCalledWith("dependencies", "7e21c0a4", { by: "operator", skipped: true });
    expect(await screen.findByText(/^Skipped/)).toBeInTheDocument();
  });
});

describe("anyone else in the room", () => {
  it("sees whom it asks, and can answer it for them", async () => {
    principal = "tom";
    renderWithSWR(<AskCard roomName="dependencies" ask={approve()} />);
    expect(screen.getByText("Asks Beth Mercer")).toBeInTheDocument();
    expect(screen.queryByText("Needs your OK")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: /Approve/ }));
    expect(answerAsk).toHaveBeenCalledWith("dependencies", "7e21c0a4", { by: "tom", decision: "approved" });
  });
});

describe("an answered ask", () => {
  it("folds to the question, with what was decided under it, the note, who and for whom", async () => {
    principal = "operator";
    const ask = choose({ answer: answered({ kind: "choose", decision: null, choices: ["1"], chosen: ["4.1.2"], by: "tom", text: "revisit in spring" }) });
    renderWithSWR(<AskCard roomName="dependencies" ask={ask} />);
    const line = screen.getByRole("button", { expanded: false });
    const text = line.textContent ?? "";
    expect(text.indexOf("Which version do we pin?")).toBeLessThan(text.indexOf("Chose 4.1.2"));
    expect(line).toHaveTextContent("Chose 4.1.2");
    expect(line).toHaveTextContent("revisit in spring");
    expect(line).toHaveTextContent("Tom Becker for you");
    expect(screen.queryByRole("radio")).toBeNull();

    await userEvent.click(line);
    expect(screen.getByRole("radio", { name: /4\.1\.2/ })).toBeChecked();
    expect(screen.getByRole("radio", { name: /4\.1\.2/ })).toBeDisabled();
    expect(screen.getByText("“revisit in spring”")).toBeInTheDocument();
  });

  it("reads a declined approve as declined", () => {
    renderWithSWR(<AskCard roomName="dependencies" ask={approve({ answer: answered({ decision: "declined", text: "wait for CI" }) })} />);
    expect(screen.getByRole("button", { expanded: false })).toHaveTextContent("Declined");
  });
});

it("says so when the hub refuses the answer, and keeps the card open", async () => {
  answerAsk.mockRejectedValueOnce(new Error("Already approved by @tom"));
  renderWithSWR(<AskCard roomName="dependencies" ask={approve()} />);
  await userEvent.click(screen.getByRole("button", { name: /Approve/ }));
  await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Already approved by @tom"));
  expect(screen.getByRole("button", { name: /Approve/ })).toBeInTheDocument();
});

it("opens a linked memory in the room", async () => {
  const onOpenMemory = vi.fn();
  renderWithSWR(<AskCard roomName="dependencies" ask={approve({ link: "decisions/release-cooldown" })} onOpenMemory={onOpenMemory} />);
  await userEvent.click(screen.getByRole("button", { name: /decisions\/release-cooldown/ }));
  expect(onOpenMemory).toHaveBeenCalledWith("decisions/release-cooldown");
});
