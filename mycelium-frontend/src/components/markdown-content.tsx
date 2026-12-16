// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

import React from "react";
import { MessageSquareText } from "lucide-react";
import { MemoryMenu } from "@/components/menus/memory-menu";
import ReactMarkdown, { defaultUrlTransform } from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkBreaks from "remark-breaks";
import { MermaidFrame } from "@/components/mermaid-frame";
import { RenderFence } from "@/components/rendered-block";
import { RENDER_LANG } from "@/lib/rendered-blocks";
import { Tooltip } from "@/components/ui/tooltip";
import { MarkdownTable } from "@/components/markdown-table";
import { useHighlighter, type Highlight } from "@/components/ui/highlight-text";
import { EmbeddedPage, InlinePage, MessagePageContext } from "@/components/message-pages";
import { PAGE_LANG } from "@/lib/page-blocks";
import { CodeBlock } from "@/components/ui/code-block";
import { INTERRUPT_MENTION_SIGIL, SILENT_MENTION_SIGIL } from "@/lib/mentions";
import { codeSpanLink, findLinks, type LinkContext, type LinkSpan } from "@/lib/message-links";
import { typeset } from "@/lib/typeset";
import { loadsHere } from "@/lib/room-image";
import { linkHref, useLinks, type Links } from "@/lib/autolinks";
import { fileUrlPath, type PathResolver } from "@/lib/local-paths";
import { LocalPathLink } from "@/components/local-path-link";

// What prose links to (mentions, memory links, URLs, paths, skills, thread
// ids...) is found in one pass by `lib/message-links.ts`, the same for every
// place that draws or reads message text. GFM's own bare-URL links are turned
// back into text first (`literalLinksAsText`), so a URL is found there too,
// by the same rules, and never twice.

/**
 * A remark plugin: each link GFM made from a bare URL, `www.` address or email
 * goes back to being the text it was, for `lib/message-links.ts` to find with
 * everything else. A link written as `[text](url)` or `<url>` stays a link.
 */
function literalLinksAsText() {
  type Node = { type: string; value?: string; children?: Node[]; position?: { start: { offset?: number }; end: { offset?: number } } };
  return (tree: Node, file: { value: unknown }) => {
    const source = String(file.value);
    const walk = (node: Node) => {
      if (!node.children) return;
      const out: Node[] = [];
      for (const child of node.children) {
        const from = child.position?.start.offset;
        const to = child.position?.end.offset;
        const literal = child.type === "link" && from !== undefined && to !== undefined && source[from] !== "[" && source[from] !== "<";
        const next: Node = literal ? { type: "text", value: source.slice(from, to), position: child.position } : child;
        if (!literal) walk(child);
        // Text next to text is one run, so a span is never cut where GFM's link ended.
        const last = out[out.length - 1];
        if (next.type === "text" && last?.type === "text") out[out.length - 1] = { ...last, value: (last.value ?? "") + (next.value ?? "") };
        else out.push(next);
      }
      node.children = out;
    };
    walk(tree);
  };
}

/** A task a thread id in prose names: its thread, and what the task is called
 *  (null where several rows share the thread). */
export interface ThreadTarget {
  episode: string;
  title: string | null;
}

const SILENT_HINT = "Mentioned silently, not notified";
const INTERRUPT_HINT = "Interrupts the agent if it's working, so it reads this now";

/** A mention in prose: muted when silent, and a silent or interrupting one
 *  says what it does on hover. */
function MentionText({ text, marked }: { text: string; marked: (text: string) => React.ReactNode }) {
  if (text.startsWith(SILENT_MENTION_SIGIL) || text.startsWith(INTERRUPT_MENTION_SIGIL)) {
    const hint = text.startsWith(SILENT_MENTION_SIGIL) ? SILENT_HINT : INTERRUPT_HINT;
    return (
      <Tooltip content={hint}>
        <span
          aria-description={hint}
          className={`${hint === SILENT_HINT ? "text-muted-foreground" : "text-accent"} font-semibold`}
        >
          {marked(text)}
        </span>
      </Tooltip>
    );
  }
  return <span className="text-accent font-semibold">{marked(text)}</span>;
}

// `[[mycelium: confidence=0.85 stance=accept]]` is the agent skill's directive
// syntax, not a link. A word followed by a colon *and whitespace* is a
// directive; memory keys never contain ": ".
const DIRECTIVE_RE = /^[A-Za-z][\w-]*:\s/;

/** The plain text under a node.
 *
 *  A `[label](myc://key)` link is rendered as a chip, and the chip needs the
 *  label as a string — but by the time the component runs, the walk above it
 *  may already have replaced that text with the nodes it split it into. Reading
 *  the text back out is what keeps the label the author's word rather than
 *  whatever the last pass wrapped it in. */
function nodeText(node: React.ReactNode): string {
  if (node === null || node === undefined || typeof node === "boolean") return "";
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(nodeText).join("");
  if (React.isValidElement(node)) return nodeText((node.props as { children?: React.ReactNode }).children);
  return "";
}

interface ParsedLink {
  target: string;
  anchor: string | null;
  label: string | null;
  transclusion: boolean;
}

function slugify(text: string): string {
  return text
    .trim()
    .toLowerCase()
    .replace(/[^\w\s-]/g, "")
    .replace(/[\s_]+/g, "-")
    .replace(/^-+|-+$/g, "");
}

/** Whether a link leads out of this hub: an absolute http(s) or mailto URL on
 *  another origin. A relative link, or one to this hub, stays in the app. */
export function isExternalHref(href: string | undefined, origin?: string): boolean {
  if (!href) return false;
  let url: URL;
  try {
    url = new URL(href);
  } catch {
    return false; // relative: a path in this app
  }
  if (url.protocol === "mailto:") return true;
  if (url.protocol !== "http:" && url.protocol !== "https:") return false;
  const here = origin ?? (typeof window === "undefined" ? "" : window.location.origin);
  return url.origin !== here;
}

/** Normalize a link target to a memory key — mirrors the backend resolver. */
function normalizeKey(target: string): string {
  let key = target.trim();
  if (key.startsWith("myc://")) key = key.slice("myc://".length);
  key = key.replace(/^\/+/, "");
  if (key.startsWith("./")) key = key.slice(2);
  if (key.endsWith(".md")) key = key.slice(0, -".md".length);
  return key.replace(/\/+$/, "");
}

/** Parse one link token, or null when it isn't a link. */
function parseLink(token: string): ParsedLink | null {
  const transclusion = token.startsWith("![[");
  let inner: string;
  if (transclusion) inner = token.slice(3, -2);
  else if (token.startsWith("[[")) inner = token.slice(2, -2);
  else if (token.startsWith("myc://")) inner = token.slice("myc://".length);
  // Anything else isn't a link: `orb/bead` would otherwise lose six letters
  // to a `myc://` it never had and open a memory named `ad`.
  else return null;

  if (!inner.trim() || DIRECTIVE_RE.test(inner.trim())) return null;

  let label: string | null = null;
  const pipe = inner.indexOf("|");
  if (pipe !== -1) {
    label = inner.slice(pipe + 1).trim() || null;
    inner = inner.slice(0, pipe);
  }
  let anchor: string | null = null;
  const hash = inner.indexOf("#");
  if (hash !== -1) {
    anchor = slugify(inner.slice(hash + 1)) || null;
    inner = inner.slice(0, hash);
  }

  const target = normalizeKey(inner);
  return target ? { target, anchor, label, transclusion } : null;
}

interface LinkProps {
  link: ParsedLink;
  broken: boolean;
  onClick?: (key: string) => void;
  /** The room the memory is in, for its right-click menu; without it, none. */
  room?: string;
}

function MemoryLinkChip({ link, broken, onClick, room }: LinkProps) {
  const text = link.label ?? (link.anchor ? `${link.target}#${link.anchor}` : link.target);
  // Inline, like the words around it: a long key wraps where the line ends
  // rather than dropping to a line of its own as a box. The rounding and
  // padding follow it onto the next line.
  const base =
    "inline rounded px-1 font-mono text-code transition-colors [overflow-wrap:anywhere] [box-decoration-break:clone]";

  if (broken) {
    return (
      <Tooltip content={`${link.target} — no such memory`}>
        <span
          aria-description={`${link.target} — no such memory`}
          className={`${base} text-muted-foreground line-through decoration-red/60`}
        >
          {link.transclusion && <span aria-hidden className="mr-1 not-italic">⧉</span>}
          {text}
        </span>
      </Tooltip>
    );
  }

  const body = (
    <>
      {link.transclusion && <span aria-hidden className="mr-1 not-italic">⧉</span>}
      {text}
    </>
  );

  if (!onClick) {
    return <span className={`${base} text-accent`}>{body}</span>;
  }
  const action = link.transclusion ? `Embeds ${link.target}` : `Open ${link.target}`;
  const open = () => onClick(link.target);
  const chip = (
    // A span, not a button: a browser lays a button out as a box whatever
    // its display, so it couldn't wrap with the text. It still takes focus
    // and opens on Enter or Space, as a button would.
    // aria-description is ARIA 1.3 — jsx-a11y doesn't recognize it yet.
    // eslint-disable-next-line jsx-a11y/role-supports-aria-props
    <span
        role="button"
        tabIndex={0}
        onClick={open}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            open();
          }
        }}
        aria-description={action}
        className={`${base} cursor-pointer text-accent outline-none hover:bg-accent-soft hover:underline focus-visible:ring-1 focus-visible:ring-accent`}
      >
        {body}
      </span>
  );
  if (!room) return <Tooltip content={action}>{chip}</Tooltip>;
  // In a room, a right-click gives the memory's own menu, as in the Memory rail.
  return (
    <MemoryMenu room={room} memoryKey={link.target} onOpen={open} hint={action}>
      {chip}
    </MemoryMenu>
  );
}

/** One memory key drawn as the chip a `[[key]]` in prose becomes, for a line
 *  that names a memory outside any markdown. */
export function MemoryKeyLink({ memoryKey, onClick }: { memoryKey: string; onClick?: (key: string) => void }) {
  const link = { target: normalizeKey(memoryKey), anchor: null, label: null, transclusion: false };
  return <MemoryLinkChip link={link} broken={false} onClick={onClick} />;
}

interface Props {
  children: string;
  className?: string;
  /** Makes memory links clickable. Without it they still render, inert. */
  onLinkClick?: (key: string) => void;
  /** Targets known not to resolve, styled as broken rather than navigable. */
  brokenLinks?: Set<string>;
  /** A find-in-page query to mark in the prose. `active` says this is the
   *  message the find bar has stepped to, so its marks are drawn louder. */
  highlight?: Highlight;
  /** The room's threads by short id. A thread id in the prose that names one
   *  gets a link to its task beside it; any other (a commit hash, say) stays text. */
  threads?: ReadonlyMap<string, ThreadTarget>;
  /** Opens a thread; without it, thread ids stay text. */
  onOpenThread?: (episode: string) => void;
  /** Draws every image as a link to it rather than loading it, even the
   *  room's own uploads: for text an agent wrote on this machine, which
   *  shouldn't make the page fetch whatever it names. Without it, only an
   *  image from another site is drawn as a link. */
  imagesAsLinks?: boolean;
  /** One line: bold, code, links and mentions render, and blocks (paragraphs,
   *  lists, headings) unwrap into the line. For text that must stay a line,
   *  such as an ask's option. */
  inline?: boolean;
  /** The `scheme:id` links to draw, in place of the desktop app's own
   *  (`useLinks`); null draws none. */
  links?: Links | null;
  /** What to draw just after a link out of the app: where the thing it points
   *  at stands ("CI failing"), when that is known. */
  linkStatus?: (href: string) => React.ReactNode;
  /** The room the text is in. A memory link in it then has a right-click
   *  menu: open it, copy its key, and Copy path and Show in Finder. */
  room?: string;
  /** Turns a file path in the text into one to show in the file manager
   *  (`lib/local-paths.ts`). Without it, or where it gives null, paths stay text. */
  localPaths?: PathResolver | null;
  /** The room's memory keys. A path-shaped name that is one of them
   *  (`releases/v3.2.2`), bare or in a code span, is drawn as a link to the
   *  memory, as `[[key]]` is, and never as a file path. */
  memoryKeys?: ReadonlySet<string>;
}

/** What a line of `inline` markdown keeps; anything else unwraps to its text. */
const INLINE_ELEMENTS = ["p", "a", "strong", "em", "del", "code", "br"];

/** The language and text of a fenced block, once markdown has made it a `<code>`. */
function fencedCode(children: React.ReactNode): { lang: string; source: string } | null {
  const element = React.Children.toArray(children).find((node) => React.isValidElement(node));
  if (!React.isValidElement(element)) return null;
  const props = element.props as { className?: string; children?: React.ReactNode };
  const lang = /language-([\w+-]+)/.exec(props.className ?? "")?.[1];
  if (!lang) return null;
  return { lang, source: nodeText(props.children).replace(/\n$/, "") };
}

// A code block, drawn as a diagram when it's a mermaid fence. These are
// components of their own, not made inside the render: a new function each
// render is a new component to React, which would remount the diagram's frame
// (and reload it) every time the message around it re-renders.
function BlockPre({ children }: { children?: React.ReactNode }) {
  const fence = fencedCode(children);
  if (fence?.lang === "mermaid") return <MermaidFrame source={fence.source} />;
  // A command's output, frozen when the memory was saved (`lib/rendered-blocks`).
  if (fence?.lang === RENDER_LANG) return <RenderFence source={fence.source} />;
  // A page written in the message, drawn in its sandboxed frame (`lib/page-blocks`).
  if (fence?.lang === PAGE_LANG) return <InlinePage source={fence.source} />;
  // Code in its language's colors, with a picker beside wrap (`ui/code-block`).
  return <CodeBlock code fence={fence?.lang ?? null} text={nodeText(children).replace(/\n$/, "")} />;
}

function PlainPre({ children }: { children?: React.ReactNode }) {
  return <pre>{children}</pre>;
}

/** What a paragraph needs from the body it's in: its text's links and
 *  mentions drawn (`process`), whether the body is one inline line, and its room. */
const ParagraphContext = React.createContext<{ process: (node: React.ReactNode) => React.ReactNode; inline: boolean; room?: string }>({
  process: (node) => node,
  inline: false,
});

// A paragraph, as a component of its own for the same reason as `BlockPre`:
// one made inside the render is a new component each time, so the page a
// paragraph can hold would be torn down and loaded again on every re-render.
function Paragraph({ children }: { children?: React.ReactNode }) {
  const { process, inline, room } = React.useContext(ParagraphContext);
  if (inline) return <>{process(children)}</>;
  const paragraph = <p>{process(children)}</p>;
  // `![[key]]` alone on its line embeds a page memory in place; for any other
  // memory the line stays as it was.
  const line = nodeText(children).trim();
  const embed = room && /^!\[\[[^\]\n]+\]\]$/.test(line) ? parseLink(line) : null;
  return embed ? <EmbeddedPage memoryKey={embed.target}>{paragraph}</EmbeddedPage> : paragraph;
}

/** A thread id that names a task: the id exactly as written, then a small
 *  thread icon that is the link, showing the task on hover and opening its
 *  thread on a click. The app's mark, not words in the agent's mouth. */
function ThreadIdLink({
  id,
  target,
  onOpen,
  code = false,
}: {
  id: string;
  target: ThreadTarget;
  onOpen: (episode: string) => void;
  /** It was written as a code span, and stays one. */
  code?: boolean;
}) {
  return (
    <>
      {code ? <code>{id}</code> : id}
      <Tooltip
        content={
          <span className="flex items-center gap-1.5">
            <MessageSquareText aria-hidden className="size-3 shrink-0" />
            {target.title ?? "Open its thread"}
          </span>
        }
      >
        <button
          type="button"
          onClick={() => onOpen(target.episode)}
          aria-label={`Open ${target.title ? `“${target.title}”` : `thread ${id}`}`}
          // Centered on the line's lowercase letters, not sitting on the baseline.
          className="ml-0.5 inline-flex size-[1.15em] items-center justify-center rounded align-[-0.075em] text-accent/80 transition-colors hover:bg-accent-soft hover:text-accent"
        >
          <MessageSquareText aria-hidden className="size-[0.8em]" />
        </button>
      </Tooltip>
    </>
  );
}

export function MarkdownContent({
  children,
  className,
  onLinkClick,
  brokenLinks,
  highlight,
  threads,
  onOpenThread,
  imagesAsLinks,
  inline = false,
  links,
  linkStatus,
  room,
  localPaths,
  memoryKeys,
}: Props) {
  const marked = useHighlighter(highlight);
  const ownLinks = useLinks();
  const linksProp = links === undefined ? ownLinks : links;

  // Plain prose, drawn with typographic punctuation (`lib/typeset.ts`); the
  // source keeps what was typed.
  const renderProse = React.useCallback(
    (part: string, key: number): React.ReactNode => {
      const text = typeset(part);
      return highlight?.query ? <React.Fragment key={key}>{marked(text)}</React.Fragment> : text;
    },
    [marked, highlight?.query],
  );

  // What the room knows, for the links that need evidence (`lib/message-links.ts`).
  const linkContext = React.useMemo<LinkContext>(
    () => ({
      links: linksProp,
      hasThread: (id) => Boolean(onOpenThread && threads?.has(id)),
      memoryKeys,
    }),
    [linksProp, onOpenThread, threads, memoryKeys],
  );

  // One link the recognizer found, drawn as its kind. `linkThreads` is off
  // inside a link's own text, where only a mention keeps its look.
  const renderSpan = React.useCallback(
    (span: LinkSpan, i: number, linkThreads: boolean): React.ReactNode => {
      const part = span.text;
      if (!linkThreads && span.kind !== "mention") return renderProse(part, i);
      switch (span.kind) {
        case "mention":
          return <MentionText key={i} text={part} marked={marked} />;
        // One of the person's own `scheme:id` links, opened beside the app like
        // any link out of it.
        case "ref": {
          const href = linkHref(linksProp, part);
          return href ? (
            <a key={i} href={href} target="_blank" rel="noopener noreferrer">
              {marked(part)}
            </a>
          ) : (
            renderProse(part, i)
          );
        }
        case "url":
        case "email": {
          const href = span.kind === "email" ? `mailto:${part}` : part.startsWith("www.") ? `https://${part}` : part;
          return (
            <React.Fragment key={i}>
              <a href={href} target="_blank" rel="noopener noreferrer">
                {marked(part)}
              </a>
              {span.kind === "url" && linkStatus?.(href)}
            </React.Fragment>
          );
        }
        // A thread id stays as written, with the thread icon after it.
        case "thread": {
          const target = threads?.get(part);
          return target && onOpenThread ? (
            <ThreadIdLink key={i} id={part} target={target} onOpen={onOpenThread} />
          ) : (
            renderProse(part, i)
          );
        }
        // A `file://` URL: the path it names, shown in its folder like one.
        case "file-url": {
          const path = fileUrlPath(part);
          const target = path ? localPaths?.(path) : null;
          return target ? <LocalPathLink key={i} path={target}>{marked(part)}</LocalPathLink> : renderProse(part, i);
        }
        // A file path: a link that shows it in its folder, where the page can.
        case "path": {
          const target = localPaths?.(part);
          return target ? <LocalPathLink key={i} path={target}>{marked(part)}</LocalPathLink> : renderProse(part, i);
        }
        // A memory in this room, named the way a path is.
        case "memory-key":
          return (
            <MemoryLinkChip
              key={i}
              link={{ target: part, anchor: null, label: null, transclusion: false }}
              broken={false}
              onClick={onLinkClick}
              room={room}
            />
          );
        // A `/name` skill reference. A skill is a `skills/name` memory, so it's
        // a chip that opens that memory; the label stays `/name`.
        case "skill": {
          const target = `skills/${part.slice(1)}`;
          return (
            <MemoryLinkChip
              key={i}
              link={{ target, anchor: null, label: part, transclusion: false }}
              broken={brokenLinks?.has(target) ?? false}
              onClick={onLinkClick}
            />
          );
        }
        case "wikilink":
        case "myc": {
          const link = parseLink(part);
          if (!link) return renderProse(part, i);
          return (
            <MemoryLinkChip key={i} link={link} broken={brokenLinks?.has(link.target) ?? false} onClick={onLinkClick} room={room} />
          );
        }
      }
    },
    [renderProse, marked, linksProp, linkStatus, threads, onOpenThread, localPaths, onLinkClick, room, brokenLinks],
  );

  const renderText = React.useCallback(
    (text: string, linkThreads = true): React.ReactNode => {
      const out: React.ReactNode[] = [];
      let at = 0;
      for (const span of findLinks(text, linkContext)) {
        if (span.start > at) out.push(renderProse(text.slice(at, span.start), out.length));
        out.push(renderSpan(span, out.length, linkThreads));
        at = span.end;
      }
      if (at < text.length) out.push(renderProse(text.slice(at), out.length));
      return out;
    },
    [linkContext, renderProse, renderSpan],
  );

  const processNode = React.useCallback(
    // `linkThreads` is off inside a link's own text, which a button can't sit in.
    function walk(node: React.ReactNode, linkThreads = true): React.ReactNode {
      if (typeof node === "string") return renderText(node, linkThreads);
      if (Array.isArray(node))
        return node.map((n, i) => <React.Fragment key={i}>{walk(n, linkThreads)}</React.Fragment>);
      if (React.isValidElement(node)) {
        // A code span/block is prose *about* syntax, not a link — e.g. a
        // glossary row showing `![[key]]` as an example must stay inert text,
        // not become a chip that navigates to a literal memory named "key".
        // The one exception (`codeSpanLink`): a code span that is exactly a
        // memory key, a path or a thread id, the way agents quote one, links
        // like the bare one. Nothing inside a longer code span ever does.
        if (node.type === "code" && linkThreads) {
          const text = (node.props as { children?: React.ReactNode }).children;
          const span = typeof text === "string" ? codeSpanLink(text, linkContext) : null;
          if (span?.kind === "memory-key") {
            return (
              <MemoryLinkChip
                link={{ target: span.text, anchor: null, label: null, transclusion: false }}
                broken={false}
                onClick={onLinkClick}
                room={room}
              />
            );
          }
          const thread = span?.kind === "thread" ? threads?.get(span.text) : undefined;
          if (span && thread && onOpenThread) return <ThreadIdLink id={span.text} target={thread} onOpen={onOpenThread} code />;
          const path = span?.kind === "path" ? localPaths?.(span.text) : null;
          if (span && path) return <LocalPathLink path={path} code>{span.text}</LocalPathLink>;
        }
        if (node.type === "code" || node.type === "pre") return node;
        const props = node.props as { children?: React.ReactNode; href?: string };
        return React.cloneElement(
          node as React.ReactElement<{ children?: React.ReactNode }>,
          undefined,
          // A link's own text is walked here, before the link draws it.
          walk(props.children, linkThreads && props.href === undefined),
        );
      }
      return node;
    },
    [renderText, threads, onOpenThread, localPaths, linkContext, onLinkClick, room],
  );

  // `[label](myc://key)` is an ordinary markdown link whose scheme no browser
  // can follow. The backend counts it as an edge, so render it as one too.
  const renderAnchor = React.useCallback(
    ({ href, children }: { href?: string; children?: React.ReactNode }) => {
      if (href?.startsWith("myc://")) {
        const link = parseLink(href);
        if (link) {
          const labeled = { ...link, label: link.label ?? (nodeText(children) || link.target) };
          return (
            <MemoryLinkChip
              link={labeled}
              broken={brokenLinks?.has(link.target) ?? false}
              onClick={onLinkClick}
              room={room}
            />
          );
        }
      }
      // A `file://` link can't be followed from the page: its text, then the
      // button that shows the file in its folder where the page can.
      if (href?.startsWith("file://")) {
        const path = fileUrlPath(href);
        const target = path ? localPaths?.(path) : null;
        const text = processNode(children, false);
        return target ? <LocalPathLink path={target}>{text}</LocalPathLink> : <>{text}</>;
      }
      // A link out of the app opens beside it rather than replacing it; one
      // back into this hub (a room, a memory page) stays in place.
      return isExternalHref(href) ? (
        <>
          <a href={href} target="_blank" rel="noopener noreferrer">
            {processNode(children, false)}
          </a>
          {href && linkStatus?.(href)}
        </>
      ) : (
        <a href={href}>{processNode(children, false)}</a>
      );
    },
    [processNode, onLinkClick, brokenLinks, linkStatus, room, localPaths],
  );

  const pageContext = React.useMemo(() => ({ room, onOpen: onLinkClick }), [room, onLinkClick]);
  const Wrapper = inline ? "span" : "div";
  const body = (
    <Wrapper className={`markdown-body ${inline ? "markdown-inline" : ""} ${className ?? ""}`}>
      <ReactMarkdown
        allowedElements={inline ? INLINE_ELEMENTS : undefined}
        unwrapDisallowed={inline}
        // `remark-breaks` turns a single newline into a line break, the way chat
        // apps do. Agents post terminal-style prose with single newlines; without
        // this CommonMark collapses them into one paragraph and every message walls
        // up. Blank-line paragraph breaks and lists are unaffected. Strikethrough
        // takes `~~`, so two silent `@~` mentions on a line never strike it out.
        remarkPlugins={[[remarkGfm, { singleTilde: false }], remarkBreaks, literalLinksAsText]}
        // `myc://` is an internal scheme the default sanitizer would strip to
        // an empty href; every other URL keeps the stock protocol filtering.
        urlTransform={url => (url.startsWith("myc://") || url.startsWith("file://") ? url : defaultUrlTransform(url))}
        components={{
          a: renderAnchor,
          p: Paragraph,
          li: ({ children }) => <li>{processNode(children)}</li>,
          strong: ({ children }) => <strong>{processNode(children)}</strong>,
          em: ({ children }) => <em>{processNode(children)}</em>,
          // The table's own Markdown, sliced from the source by its position,
          // so Copy keeps links, code and emphasis in the cells as written.
          table: ({ children: rows, node }) => {
            const start = node?.position?.start.offset;
            const end = node?.position?.end.offset;
            const source = start !== undefined && end !== undefined ? children.slice(start, end) : undefined;
            return <MarkdownTable source={source}>{rows}</MarkdownTable>;
          },
          // `style` carries the column's alignment (`:--:`, `--:`).
          td: ({ children, style }) => <td style={style}>{processNode(children)}</td>,
          th: ({ children, style }) => <th style={style}>{processNode(children)}</th>,
          h1: ({ children }) => <h1>{processNode(children)}</h1>,
          h2: ({ children }) => <h2>{processNode(children)}</h2>,
          h3: ({ children }) => <h3>{processNode(children)}</h3>,
          h4: ({ children }) => <h4>{processNode(children)}</h4>,
          h5: ({ children }) => <h5>{processNode(children)}</h5>,
          h6: ({ children }) => <h6>{processNode(children)}</h6>,
          // An image loads only when it's the room's own upload (`loadsHere`).
          // One from another site is a link, so reading it tells that site nothing.
          // A mermaid fence is a diagram. Every other fence stays a code block.
          // Inline text unwraps fences, so an ask's option never draws one.
          pre: inline ? PlainPre : BlockPre,
          img: ({ src, alt }) =>
            typeof src !== "string" || !src ? (
              <>{alt}</>
            ) : imagesAsLinks || !loadsHere(src) ? (
              <a href={src} target="_blank" rel="noreferrer">
                {alt || src}
              </a>
            ) : (
              // eslint-disable-next-line @next/next/no-img-element -- the hub's bytes, not a static asset
              <img src={src} alt={alt ?? ""} />
            ),
        }}
      >
        {children}
      </ReactMarkdown>
    </Wrapper>
  );
  // A page in the text needs the room and how to open a memory.
  return (
    <MessagePageContext.Provider value={pageContext}>
      <ParagraphContext.Provider value={{ process: processNode, inline, room }}>{body}</ParagraphContext.Provider>
    </MessagePageContext.Provider>
  );
}
