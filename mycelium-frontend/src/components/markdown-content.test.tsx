// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/lib/view-assets", () => ({
  loadViewAsset: vi.fn(() => Promise.resolve("/* mermaid, inlined */")),
}));
// The page's renderer, standing in for Mermaid: it draws any diagram but one
// that says "nope". Its own round trip is tested in mermaid-frame.test.tsx.
vi.mock("@/lib/mermaid-renderer", () => ({
  renderMermaid: vi.fn((source: string) =>
    source.trim() === "nope"
      ? Promise.reject(new Error("couldn't draw this diagram"))
      : Promise.resolve(`<svg viewBox="0 0 120 40"><text>${source.split("\n")[0]}</text></svg>`),
  ),
}));

import { MarkdownContent, isExternalHref } from "@/components/markdown-content";

describe("<MarkdownContent inline />", () => {
  it("keeps inline marks and unwraps blocks into one line", () => {
    const { container } = render(<MarkdownContent inline>{"# Ship **it**\n\n- with `flag`"}</MarkdownContent>);
    expect(container.firstElementChild?.tagName).toBe("SPAN");
    expect(container.querySelector("strong")?.textContent).toBe("it");
    expect(container.querySelector("code")?.textContent).toBe("flag");
    expect(container.querySelector("h1, ul, li, p")).toBeNull();
  });
});

describe("<MarkdownContent /> with a quote the composer wrote", () => {
  it("keeps a quoted paste's paragraphs in one quote, and the reply after it outside", () => {
    // What `lib/composer-quotes` leaves: a bare `>` between paragraphs, and a
    // blank line before the reply.
    const { container } = render(<MarkdownContent>{"> Para one.\n>\n> Para two.\n\nagreed"}</MarkdownContent>);
    const quotes = container.querySelectorAll("blockquote");
    expect(quotes).toHaveLength(1);
    expect(quotes[0].querySelectorAll("p")).toHaveLength(2);
    expect(quotes[0].textContent).not.toContain("agreed");
    expect(container.textContent).toContain("agreed");
  });
});

describe("<MarkdownContent /> with what a member wrote", () => {
  it("shows HTML in a message as its text, never as elements", () => {
    const { container } = render(
      <MarkdownContent>{'hi <img src=x onerror="alert(1)"> <script>alert(2)</script> <iframe src="/"></iframe>'}</MarkdownContent>,
    );
    expect(container.querySelector("img, script, iframe, [onerror]")).toBeNull();
  });

  it("drops a link's address when it would run script or load a document of its own", () => {
    const { container } = render(
      <MarkdownContent>
        {"[a](javascript:alert(1)) [b](JaVaScRiPt:alert(1)) [c](data:text/html,<b>x</b>) [d](vbscript:x) [e](mycelium://update)"}
      </MarkdownContent>,
    );
    const hrefs = [...container.querySelectorAll("a")].map((a) => a.getAttribute("href") ?? "");
    expect(hrefs).toHaveLength(5);
    for (const href of hrefs) expect(href).toBe("");
  });

  it("drops an image's address when it would run script", () => {
    const { container } = render(<MarkdownContent>{"![x](javascript:alert(1))"}</MarkdownContent>);
    expect(container.querySelector("img")?.getAttribute("src") ?? "").toBe("");
  });
});

describe("<MarkdownContent /> links", () => {
  it("opens a link to another site in a new tab", () => {
    render(<MarkdownContent>{"see [the PR](https://github.com/riverbus/exporter/pull/504)"}</MarkdownContent>);
    const link = screen.getByRole("link", { name: "the PR" });
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
  });

  it("keeps a link into this app in place", () => {
    render(<MarkdownContent>{"open [the room](/room/dependencies)"}</MarkdownContent>);
    expect(screen.getByRole("link", { name: "the room" })).not.toHaveAttribute("target");
  });

  it("tells links out of the hub from links into it", () => {
    const here = "https://hub.example.com";
    expect(isExternalHref("https://github.com/x", here)).toBe(true);
    expect(isExternalHref("mailto:team@example.com", here)).toBe(true);
    expect(isExternalHref("https://hub.example.com/room/dependencies", here)).toBe(false);
    expect(isExternalHref("/room/dependencies", here)).toBe(false);
    expect(isExternalHref(undefined, here)).toBe(false);
  });
});

describe("<MarkdownContent /> memory links", () => {
  it("renders a wikilink as a clickable chip carrying its target", async () => {
    const onLinkClick = vi.fn();
    render(<MarkdownContent onLinkClick={onLinkClick}>{"See [[decisions/db]]."}</MarkdownContent>);

    await userEvent.click(screen.getByRole("button", { name: "decisions/db" }));

    expect(onLinkClick).toHaveBeenCalledWith("decisions/db");
  });

  it("wraps a long key with the sentence, and still opens from the keyboard", async () => {
    const onLinkClick = vi.fn();
    const key = "decisions/keep-the-old-card-form-as-a-fallback-during-the-rollout";
    render(<MarkdownContent onLinkClick={onLinkClick}>{`Filed as [[${key}]]. Builder has it.`}</MarkdownContent>);

    const chip = screen.getByRole("button", { name: key });
    // A span, not a button: a browser lays a button out as a box, which can't
    // break across lines, so a long key dropped to a line of its own.
    expect(chip.tagName).toBe("SPAN");

    chip.focus();
    await userEvent.keyboard("{Enter}");
    await userEvent.keyboard(" ");
    expect(onLinkClick).toHaveBeenCalledTimes(2);
    expect(onLinkClick).toHaveBeenCalledWith(key);
  });

  it("resolves a myc:// URI to the same key as its shorthand", async () => {
    const onLinkClick = vi.fn();
    render(
      <MarkdownContent onLinkClick={onLinkClick}>{"See myc://decisions/db."}</MarkdownContent>,
    );

    await userEvent.click(screen.getByRole("button", { name: "decisions/db" }));

    expect(onLinkClick).toHaveBeenCalledWith("decisions/db");
  });

  it("shows a link's label instead of its key when one is given", () => {
    render(<MarkdownContent>{"[[decisions/db|why we chose it]]"}</MarkdownContent>);

    expect(screen.getByText("why we chose it")).toBeInTheDocument();
  });

  it("keeps a broken link inert rather than offering a dead target", () => {
    const onLinkClick = vi.fn();
    render(
      <MarkdownContent onLinkClick={onLinkClick} brokenLinks={new Set(["gone"])}>
        {"See [[gone]]."}
      </MarkdownContent>,
    );

    expect(screen.queryByRole("button", { name: /gone/ })).not.toBeInTheDocument();
    expect(screen.getByText("gone")).toHaveAttribute("aria-description", "gone — no such memory");
  });

  it("renders links inert when no click handler is supplied", () => {
    render(<MarkdownContent>{"See [[decisions/db]]."}</MarkdownContent>);

    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(screen.getByText("decisions/db")).toBeInTheDocument();
  });

  it("leaves the agent skill's [[mycelium: …]] directive as plain text", () => {
    render(<MarkdownContent>{"[[mycelium: confidence=0.85 stance=accept]]"}</MarkdownContent>);

    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(screen.getByText(/confidence=0.85/)).toBeInTheDocument();
  });

  it("still highlights @mentions alongside links", () => {
    render(<MarkdownContent>{"@alice owns [[work/api]]"}</MarkdownContent>);

    expect(screen.getByText("@alice")).toBeInTheDocument();
    expect(screen.getByText("work/api")).toBeInTheDocument();
  });

  it("draws a silent @~mention apart from one that asks", () => {
    render(<MarkdownContent>{"@alice please check, cc @~bob and @~carol"}</MarkdownContent>);

    expect(screen.getByText("@alice")).toHaveClass("text-accent");
    const bob = screen.getByText("@~bob");
    expect(bob).toHaveClass("text-muted-foreground");
    expect(bob).toHaveAttribute("aria-description", "Mentioned silently, not notified");
    expect(screen.getByText("@~carol")).toBeInTheDocument();
    expect(document.querySelector("del")).toBeNull();
  });

  it("draws an interrupting @!mention whole, saying what it does", () => {
    render(<MarkdownContent>{"@!coder stop, wrong checkout"}</MarkdownContent>);
    const coder = screen.getByText("@!coder");
    expect(coder).toHaveClass("text-accent");
    expect(coder).toHaveAttribute(
      "aria-description",
      "Interrupts the agent if it's working, so it reads this now",
    );
  });

  it("makes a markdown link with a myc:// href navigable", async () => {
    const onLinkClick = vi.fn();
    render(
      <MarkdownContent onLinkClick={onLinkClick}>
        {"See [the call](myc://decisions/db)."}
      </MarkdownContent>,
    );

    await userEvent.click(screen.getByRole("button", { name: "the call" }));

    expect(onLinkClick).toHaveBeenCalledWith("decisions/db");
  });

  it("leaves an ordinary http link alone", () => {
    render(<MarkdownContent>{"See [the docs](https://example.com)."}</MarkdownContent>);

    expect(screen.getByRole("link", { name: "the docs" })).toHaveAttribute(
      "href",
      "https://example.com",
    );
  });

  it("marks a transclusion distinctly from a plain link", () => {
    const onLinkClick = vi.fn();
    render(<MarkdownContent onLinkClick={onLinkClick}>{"![[glossary/slim]]"}</MarkdownContent>);

    expect(screen.getByRole("button")).toHaveAttribute("aria-description", "Embeds glossary/slim");
  });

  it("renders a /skill reference as a chip that opens its skills/ memory", async () => {
    const onLinkClick = vi.fn();
    render(<MarkdownContent onLinkClick={onLinkClick}>{"run /demo-review now"}</MarkdownContent>);

    await userEvent.click(screen.getByRole("button", { name: "/demo-review" }));

    expect(onLinkClick).toHaveBeenCalledWith("skills/demo-review");
  });

  it("does not treat a slash inside a path or URL as a skill reference", () => {
    render(<MarkdownContent>{"see path/to/file and http://x.com/y"}</MarkdownContent>);

    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("leaves a wikilink/transclusion syntax example inside a code span inert", () => {
    // A glossary row like `` `![[key]]` embeds the target `` is prose *about*
    // the syntax, not a live link — it must not become a chip that navigates
    // to a literal memory named "key".
    render(
      <MarkdownContent onLinkClick={vi.fn()}>
        {"Transclusion: `![[key]]` embeds the target body, and `[[key]]` is a wikilink."}
      </MarkdownContent>,
    );

    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(screen.getByText(/!\[\[key\]\]/)).toBeInTheDocument();
  });

  it("renders a single newline as a line break, not a collapsed space", () => {
    // Agents post terminal-style prose with single newlines. Without remark-breaks
    // CommonMark folds these into one paragraph and the message walls up; with it
    // each line breaks. One <p> that carries a <br> between the two lines.
    const { container } = render(<MarkdownContent>{"Line one.\nLine two."}</MarkdownContent>);

    const paragraphs = container.querySelectorAll("p");
    expect(paragraphs).toHaveLength(1);
    expect(paragraphs[0].querySelector("br")).toBeInTheDocument();
  });
});

describe("<MarkdownContent /> headings", () => {
  it("renders every heading level as a heading element", () => {
    // h5/h6 have no entry in the component map unless one is declared, and
    // Tailwind's preflight resets headings to body size and weight — so a level
    // that falls out of the map renders as prose with a heading role and no
    // visible difference from the paragraph above it.
    render(
      <MarkdownContent>
        {"# One\n\n## Two\n\n### Three\n\n#### Four\n\n##### Five\n\n###### Six"}
      </MarkdownContent>,
    );

    for (const [level, text] of [
      [1, "One"],
      [2, "Two"],
      [3, "Three"],
      [4, "Four"],
      [5, "Five"],
      [6, "Six"],
    ] as const) {
      expect(screen.getByRole("heading", { level, name: text })).toBeInTheDocument();
    }
  });

  it("processes mentions and memory links inside a heading", () => {
    const onLinkClick = vi.fn();
    render(
      <MarkdownContent onLinkClick={onLinkClick}>
        {"###### @alice on [[work/api]]"}
      </MarkdownContent>,
    );

    const heading = screen.getByRole("heading", { level: 6 });
    expect(heading).toContainElement(screen.getByText("@alice"));
    expect(heading).toContainElement(screen.getByRole("button", { name: /work\/api/ }));
  });
});

describe("<MarkdownContent /> thread ids", () => {
  const episode = "urn:mycelium:episode:dependencies:251c83d6";
  const threads = new Map([["251c83d6", { episode, title: "Pin strcase-utils to 4.1.2" }]]);
  const draw = (text: string, onOpenThread = vi.fn()) => {
    render(
      <MarkdownContent threads={threads} onOpenThread={onOpenThread}>
        {text}
      </MarkdownContent>,
    );
    return onOpenThread;
  };

  it("follows a thread id that names a task here with an icon that opens it, keeping the id as written", async () => {
    const open = draw("Picked up in thread 251c83d6.");
    expect(screen.getByText("Picked up in thread 251c83d6.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Open “Pin strcase-utils to 4.1.2”" }));
    expect(open).toHaveBeenCalledWith(episode);
  });

  it("links a code span that is exactly a thread id, and keeps it code", () => {
    draw("Picked up `251c83d6` from the board.");
    expect(screen.getByText("251c83d6").tagName).toBe("CODE");
    expect(screen.getByRole("button", { name: /Pin strcase-utils/ })).toBeInTheDocument();
  });

  it("names the thread by its id where no single task does", () => {
    render(
      <MarkdownContent threads={new Map([["251c83d6", { episode, title: null }]])} onOpenThread={vi.fn()}>
        {"thread 251c83d6"}
      </MarkdownContent>,
    );
    expect(screen.getByRole("button", { name: "Open thread 251c83d6" })).toBeInTheDocument();
  });

  it("leaves a commit hash, or any id no thread here has, as plain text", () => {
    draw("Fixed in 9f3e1a7b, on top of 251c83d7.");
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.getByText("Fixed in 9f3e1a7b, on top of 251c83d7.")).toBeInTheDocument();
  });

  it("doesn't link an id inside longer code, a code block, a longer hash, a path or a URN", () => {
    draw(
      "`board resolve 251c83d6` and\n```\n251c83d6\n```\n251c83d6ab12, refs/251c83d6, urn:mycelium:episode:dependencies:251c83d6",
    );
    // The code block's own language, Wrap and Copy are the only buttons: no id is a link.
    const tools = (label: string) => ["Wrap long lines", "Copy"].includes(label) || label.startsWith("Language: ");
    const links = screen.queryAllByRole("button").filter((b) => !tools(b.getAttribute("aria-label") ?? ""));
    expect(links).toEqual([]);
  });

  it("doesn't link an id inside a link's own text", () => {
    draw("[251c83d6](https://github.com/acme/transit/commit/251c83d6)");
    expect(screen.getByRole("link", { name: "251c83d6" })).toBeInTheDocument();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("stays text with nothing to open it with", () => {
    render(<MarkdownContent threads={threads}>{"thread 251c83d6"}</MarkdownContent>);
    expect(screen.queryByRole("button")).toBeNull();
  });
});

describe("<MarkdownContent /> images", () => {
  const upload = "/api/rooms/dependencies/uploads/ci-log.png/raw";

  it("loads an image the room uploaded", () => {
    render(<MarkdownContent>{`![the CI log](${upload})`}</MarkdownContent>);
    expect(screen.getByRole("img", { name: "the CI log" })).toHaveAttribute("src", upload);
  });

  it("shows an image from another site as a link to it, and loads nothing from there", () => {
    const { container } = render(
      <MarkdownContent>{"![the chart](https://tracker.example/chart.png)"}</MarkdownContent>,
    );
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByRole("link", { name: "the chart" })).toHaveAttribute("href", "https://tracker.example/chart.png");
  });

  it("shows a path on the app that isn't an upload as a link, so no reader's app requests it", () => {
    const { container } = render(<MarkdownContent>{"![x](/api/runners/r1/jobs/next)"}</MarkdownContent>);
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByRole("link", { name: "x" })).toBeInTheDocument();
  });

  it("shows even the room's own upload as a link where every image must be one", () => {
    const { container } = render(<MarkdownContent imagesAsLinks>{`![the CI log](${upload})`}</MarkdownContent>);
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByRole("link", { name: "the CI log" })).toBeInTheDocument();
  });
});

describe("<MarkdownContent /> with the person's own scheme:id links", () => {
  const links = { geumul: "http://127.0.0.1:5180/a/{id}", tracker: "https://tracker.example.com/issue/{id}" };

  it("links a scheme:id, version included, to its address in a new tab", () => {
    render(<MarkdownContent links={links}>{"see geumul:chair@v3 and tracker:1234."}</MarkdownContent>);
    const chair = screen.getByRole("link", { name: "geumul:chair@v3" });
    expect(chair).toHaveAttribute("href", "http://127.0.0.1:5180/a/chair%40v3");
    expect(chair).toHaveAttribute("target", "_blank");
    expect(screen.getByRole("link", { name: "tracker:1234" })).toHaveAttribute(
      "href",
      "https://tracker.example.com/issue/1234",
    );
    // The version is part of the link, never a mention.
    expect(screen.queryByText("@v3")).toBeNull();
  });

  it("leaves a scheme with no entry, a time, a label and an address as text", () => {
    const { container } = render(
      <MarkdownContent links={links}>
        {"note: geumul is up at 10:30, other:chair and https://example.com/geumul:chair stay as they are"}
      </MarkdownContent>,
    );
    const hrefs = [...container.querySelectorAll("a")].map((a) => a.getAttribute("href"));
    expect(hrefs).toEqual(["https://example.com/geumul:chair"]);
  });

  it("leaves a scheme:id in code as code", () => {
    const { container } = render(
      <MarkdownContent links={links}>{"run `geumul:chair` here\n\n```\ngeumul:table@v1\n```"}</MarkdownContent>,
    );
    expect(container.querySelector("a")).toBeNull();
    expect(container.querySelector("code")?.textContent).toBe("geumul:chair");
  });

  it("draws nothing as a link without the person's links", () => {
    const { container } = render(<MarkdownContent links={null}>{"geumul:chair@v3"}</MarkdownContent>);
    expect(container.querySelector("a")).toBeNull();
    expect(container.textContent).toContain("geumul:chair@v3");
  });
});

describe("<MarkdownContent /> mermaid", () => {
  const diagram = "```mermaid\nflowchart LR\n  a --> b\n```";

  it("draws a mermaid fence in the sandboxed frame", async () => {
    render(<MarkdownContent>{diagram}</MarkdownContent>);
    const frame = await screen.findByTitle("Diagram");
    expect(frame.tagName).toBe("IFRAME");
    expect(frame).toHaveAttribute("sandbox", "allow-scripts");
    const doc = frame.getAttribute("srcdoc") ?? "";
    // Only the drawing: Mermaid itself lives in the page's one renderer frame.
    expect(doc).toContain("flowchart LR");
    expect(doc).not.toContain("/* mermaid, inlined */");
    expect(doc).not.toMatch(/https?:/);
    expect(screen.getByRole("button", { name: "Expand diagram" })).toBeInTheDocument();
  });

  it("leaves every other fence as code", () => {
    const { container } = render(<MarkdownContent>{"```ts\nconst mermaid = 1\n```"}</MarkdownContent>);
    expect(container.querySelector("iframe")).toBeNull();
    expect(container.querySelector("pre code")?.textContent).toContain("const mermaid = 1");
  });

  it("falls back to the code when the diagram can't be drawn", async () => {
    const { container } = render(<MarkdownContent>{"```mermaid\nnope\n```"}</MarkdownContent>);
    expect(await screen.findByText("Couldn't draw this diagram.")).toBeInTheDocument();
    expect(container.querySelector("iframe")).toBeNull();
    expect(container.querySelector("pre code")?.textContent).toContain("nope");
  });

  it("opens the diagram across the viewport and closes it", async () => {
    const user = userEvent.setup();
    render(<MarkdownContent>{diagram}</MarkdownContent>);
    await user.click(await screen.findByRole("button", { name: "Expand diagram" }));
    const dialog = screen.getByRole("dialog", { name: "Diagram" });
    expect(dialog).toBeInTheDocument();
    expect(dialog.tagName).toBe("DIALOG");
    // Centered: the base styles zero a modal dialog's own `margin: auto`.
    expect(dialog.className.split(" ")).toContain("m-auto");
    expect(screen.getByRole("button", { name: "Reset zoom" })).toBeInTheDocument();
    expect(screen.getByText(/Scroll or pinch to zoom/)).toBeInTheDocument();
    expect(screen.getAllByTitle("Diagram")).toHaveLength(1);

    const other = vi.fn();
    window.addEventListener("keydown", other);
    await user.keyboard("{Escape}");
    window.removeEventListener("keydown", other);
    expect(other).not.toHaveBeenCalled();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Expand diagram" }));
    await user.click(screen.getByRole("button", { name: "Close diagram" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("ignores a message that did not come from the diagram", async () => {
    render(<MarkdownContent>{diagram}</MarkdownContent>);
    const frame = await screen.findByTitle("Diagram");
    window.dispatchEvent(new MessageEvent("message", { data: { type: "mycelium:expand" } }));
    window.dispatchEvent(
      new MessageEvent("message", { data: { type: "mycelium:diagram-error" }, source: window }),
    );
    window.dispatchEvent(
      new MessageEvent("message", { data: { type: "mycelium:size", height: 900 }, source: window }),
    );
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.queryByText("Couldn't draw this diagram.")).not.toBeInTheDocument();
    expect(frame).toBeInTheDocument();
  });
});

describe("<MarkdownContent /> file paths", () => {
  const here = (path: string) => (path.startsWith("/") ? path : `/home/me/claude/${path}`);

  it("marks a path as written, and its menu shows it in its folder", async () => {
    const invoke = vi.fn<(command: string, args?: unknown) => Promise<null>>(() => Promise.resolve(null));
    (globalThis as Record<string, unknown>).__TAURI_INTERNALS__ = { invoke };
    try {
      render(<MarkdownContent localPaths={here}>{"It's at build/gallery/room_identity.html, with pictures."}</MarkdownContent>);
      expect(screen.getByText(/build\/gallery\/room_identity\.html/)).toBeInTheDocument();
      // The app's own links answer first and the text is drawn again.
      await waitFor(() => expect(invoke).toHaveBeenCalledWith("links", undefined));
      // The path itself opens the menu: no icon beside it.
      const path = await screen.findByRole("button", { name: "/home/me/claude/build/gallery/room_identity.html" });
      expect(path).toHaveTextContent("build/gallery/room_identity.html");
      await userEvent.click(path);
      await userEvent.click(await screen.findByRole("menuitem", { name: /^Show in / }));
      expect(invoke).toHaveBeenCalledWith("reveal_path", { path: "/home/me/claude/build/gallery/room_identity.html" });
    } finally {
      delete (globalThis as Record<string, unknown>).__TAURI_INTERNALS__;
    }
  });

  it("copies the whole path from its menu", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    render(<MarkdownContent localPaths={here}>{"It's at build/gallery/room_identity.html."}</MarkdownContent>);
    await userEvent.click(screen.getByRole("button", { name: "/home/me/claude/build/gallery/room_identity.html" }));
    await userEvent.click(await screen.findByRole("menuitem", { name: "Copy path" }));
    expect(writeText).toHaveBeenCalledWith("/home/me/claude/build/gallery/room_identity.html");
  });

  it("marks a path written as code, keeping its code look", () => {
    const { container } = render(<MarkdownContent localPaths={here}>{"See `src/app.ts` for it."}</MarkdownContent>);
    expect(container.querySelector("code")?.textContent).toBe("src/app.ts");
    expect(screen.getByRole("button", { name: "/home/me/claude/src/app.ts" })).toContainElement(container.querySelector("code"));
  });

  it("shows the file a file:// URL names, written bare or as a link", () => {
    const { container } = render(
      <MarkdownContent localPaths={here}>
        {"@chris file:///home/chris/gallery/room_identity.html and [the gallery](file:///home/chris/g%20a/index.html)."}
      </MarkdownContent>,
    );
    expect(container.textContent).toContain("file:///home/chris/gallery/room_identity.html and the gallery.");
    expect(container.querySelector("a")).toBeNull();
    expect(screen.getByRole("button", { name: "/home/chris/gallery/room_identity.html" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "/home/chris/g a/index.html" })).toBeInTheDocument();
  });

  it("leaves paths as text where they can't be shown", () => {
    render(<MarkdownContent localPaths={() => null}>{"It's at build/gallery/room_identity.html."}</MarkdownContent>);
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    render(<MarkdownContent>{"Also /etc/hosts and and/or."}</MarkdownContent>);
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("reads an absolute path whole rather than as a skill", () => {
    render(<MarkdownContent onLinkClick={() => {}}>{"Edit /etc/hosts first."}</MarkdownContent>);
    expect(screen.queryByText("/etc")).not.toBeInTheDocument();
    expect(screen.getByText(/Edit \/etc\/hosts first/)).toBeInTheDocument();
  });

  it("still makes a lone /skill a skill", () => {
    render(<MarkdownContent onLinkClick={() => {}}>{"Run /deploy now."}</MarkdownContent>);
    expect(screen.getByText("/deploy")).toBeInTheDocument();
  });
});

describe("<MarkdownContent /> words with a slash", () => {
  const here = (path: string) => (/^[/~]/.test(path) ? path : `/home/me/claude/${path}`);

  it("leaves two words joined by a slash as prose, not a link to part of them", () => {
    for (const text of ["Sure lets do an orb/bead whatever", "and/or", "i/o", "read/write"]) {
      const { container, unmount } = render(
        <MarkdownContent onLinkClick={() => {}} localPaths={here} memoryKeys={new Set(["releases/v3.2.2"])}>
          {text}
        </MarkdownContent>,
      );
      expect(screen.queryByRole("button"), text).toBeNull();
      expect(container.textContent, text).toBe(text);
      unmount();
    }
  });

  it("still links a path, a home path, a memory key, a skill and a myc:// link", async () => {
    const onLinkClick = vi.fn();
    render(
      <MarkdownContent onLinkClick={onLinkClick} localPaths={here} memoryKeys={new Set(["releases/v3.2.2"])}>
        {"Built build/gallery/index.html and ~/code/x, notes in releases/v3.2.2, run /task, see myc://decisions/db."}
      </MarkdownContent>,
    );
    expect(screen.getByRole("button", { name: "/home/me/claude/build/gallery/index.html" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "~/code/x" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "releases/v3.2.2" }));
    expect(onLinkClick).toHaveBeenCalledWith("releases/v3.2.2");
    await userEvent.click(screen.getByRole("button", { name: "/task" }));
    expect(onLinkClick).toHaveBeenCalledWith("skills/task");
    await userEvent.click(screen.getByRole("button", { name: "decisions/db" }));
    expect(onLinkClick).toHaveBeenCalledWith("decisions/db");
  });
});

describe("<MarkdownContent /> links found in one pass", () => {
  it("links a bare URL once, without its sentence's full stop, and a written link stays a link", () => {
    render(<MarkdownContent links={null}>{"See https://example.com/a/b. Or [the docs](https://example.com/docs)."}</MarkdownContent>);
    expect(screen.getByRole("link", { name: "https://example.com/a/b" })).toHaveAttribute("href", "https://example.com/a/b");
    expect(screen.getByRole("link", { name: "the docs" })).toHaveAttribute("href", "https://example.com/docs");
    expect(screen.getAllByRole("link")).toHaveLength(2);
  });

  it("links www. addresses and emails, and draws no mention inside a word", () => {
    const { container } = render(<MarkdownContent links={null}>{"Try www.example.com, mail julia@example.com, and a@b stays."}</MarkdownContent>);
    expect(screen.getByRole("link", { name: "www.example.com" })).toHaveAttribute("href", "https://www.example.com");
    expect(screen.getByRole("link", { name: "julia@example.com" })).toHaveAttribute("href", "mailto:julia@example.com");
    expect(container.querySelector(".font-semibold")).toBeNull();
  });
});

describe("<MarkdownContent /> memory keys that look like paths", () => {
  const here = (path: string) => (/^[/~]/.test(path) ? path : `/home/me/claude/${path}`);

  it("opens a memory named in a code span, not a folder", async () => {
    const onLinkClick = vi.fn();
    const keys = new Set(["releases/v3.2.2"]);
    render(
      <MarkdownContent localPaths={here} memoryKeys={keys} onLinkClick={onLinkClick}>
        {"Notes are in `releases/v3.2.2`."}
      </MarkdownContent>,
    );
    expect(screen.queryByRole("button", { name: /\/home\/me/ })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "releases/v3.2.2" }));
    expect(onLinkClick).toHaveBeenCalledWith("releases/v3.2.2");
  });

  it("opens a memory named bare in prose", async () => {
    const onLinkClick = vi.fn();
    render(
      <MarkdownContent localPaths={here} memoryKeys={new Set(["notes/2026.12"])} onLinkClick={onLinkClick}>
        {"See notes/2026.12 for it."}
      </MarkdownContent>,
    );
    await userEvent.click(screen.getByRole("button", { name: "notes/2026.12" }));
    expect(onLinkClick).toHaveBeenCalledWith("notes/2026.12");
  });

  it("takes the memory over a path when a key has a real extension", async () => {
    const onLinkClick = vi.fn();
    render(
      <MarkdownContent localPaths={here} memoryKeys={new Set(["views/report.html"])} onLinkClick={onLinkClick}>
        {"It's in `views/report.html`."}
      </MarkdownContent>,
    );
    expect(screen.queryByRole("button", { name: "/home/me/claude/views/report.html" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "views/report.html" }));
    expect(onLinkClick).toHaveBeenCalledWith("views/report.html");
  });

  it("leaves a version-named key that isn't a memory as text", () => {
    render(<MarkdownContent localPaths={here} memoryKeys={new Set()}>{"Notes are in `releases/v3.2.2`."}</MarkdownContent>);
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("still shows a real path that isn't a memory in its folder", () => {
    render(
      <MarkdownContent localPaths={here} memoryKeys={new Set(["releases/v3.2.2"])}>
        {"Built `build/gallery/index.html` and ~/code/x."}
      </MarkdownContent>,
    );
    expect(screen.getByRole("button", { name: "/home/me/claude/build/gallery/index.html" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "~/code/x" })).toBeInTheDocument();
  });
});
