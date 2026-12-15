// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

import { useEffect, useMemo, useState } from "react";
import { ArrowUpRight, Braces, Check, Code, Copy, CornerDownLeft, Download, FileImage, FileText } from "lucide-react";
import { copyText } from "@/lib/clipboard";
import { highlightJson } from "@/lib/json-highlight";
import { MarkdownContent } from "@/components/markdown-content";
import { MemoryPageView } from "@/components/memory-page-view";
import { viewOf } from "@/lib/view-page";
import { CodeBlock } from "@/components/ui/code-block";
import { Expandable } from "@/components/ui/expandable";
import { fetchMemoryLinks, type MemoryLink } from "@/lib/api";
import { isJsonRawText, prettyPrintJsonRawText } from "@/lib/json-text";
import { linkErrorLabel } from "@/lib/memory-links";
import { fmtAgo } from "@/lib/metrics-format";
import { useRoomUploads } from "@/lib/room-data";
import { downloadUrl, formatBytes, isUploadKey, kindLabel } from "@/lib/uploads";
import { cn } from "@/lib/utils";
import { Tooltip } from "@/components/ui/tooltip";
import { DiagramCap } from "@/components/mermaid-frame";
import { FrozenBlocks } from "@/components/rendered-block";
import { frozenBlocksOf } from "@/lib/rendered-blocks";
import { DIAGRAM_CAP } from "@/lib/view-page";
import { TOOL_BUTTON, ToolButton } from "@/components/ui/tool-button";
import { UploadPreview, UploadPreviewDialog } from "@/components/uploads/upload-preview";

export interface MemoryLike {
  key: string;
  value: unknown;
  content_text?: string;
  version: number;
  created_by: string;
  updated_by?: string | null;
  updated_at?: string;
  file_path?: string;
  tags?: string[];
  /** Frontmatter the store doesn't own; `view: html` makes the memory a page. */
  meta?: Record<string, unknown> | null;
}

/** A memory that asks to be read top to bottom (`view: prose`). */
export function isProse(meta: Record<string, unknown> | null | undefined): boolean {
  return String(meta?.view ?? "").trim().toLowerCase() === "prose";
}

function formatValue(v: unknown): string {
  if (typeof v === "string") return v;
  if (typeof v === "object" && v !== null) {
    const obj = v as Record<string, unknown>;
    if ("text" in obj) return obj.text as string;
    return JSON.stringify(v, null, 2);
  }
  return String(v);
}

function linkTarget(link: MemoryLink): string {
  return link.anchor ? `${link.target}#${link.anchor}` : link.target;
}

function LinkRow({
  label,
  kind,
  error,
  onOpen,
}: {
  label: string;
  kind: string;
  error?: string | null;
  onOpen?: () => void;
}) {
  const cut = label.lastIndexOf("/") + 1;
  const content = (
    <>
      <FileText className="size-3.5 flex-shrink-0 text-faint" />
      <span className={cn("min-w-0 truncate font-mono text-label", error && "line-through decoration-red/60")}>
        <span className="text-muted-foreground">{label.slice(0, cut)}</span>
        <span className={cn("text-text", !error && onOpen && "group-hover:text-accent")}>{label.slice(cut)}</span>
      </span>
      {error ? (
        <span className="ml-auto flex-shrink-0 text-micro text-red">{linkErrorLabel(error)}</span>
      ) : (
        <span className="ml-auto flex-shrink-0 text-micro text-faint">{kind}</span>
      )}
    </>
  );

  const row = "-mx-2 flex h-7 w-[calc(100%+1rem)] items-center gap-2 rounded px-2";
  if (error || !onOpen) {
    return <div className={row}>{content}</div>;
  }
  return (
    <button onClick={onOpen} className={cn(row, "group text-left transition-colors hover:bg-hairline")}>
      {content}
    </button>
  );
}

/** A row's display text and the memory it opens — these differ by direction:
 *  an outbound row points at its target, a backlink points back at its source. */
interface LinkRowData {
  label: string;
  navKey: string;
  kind: string;
  error?: string | null;
}

/** One direction of a memory's links. A direction with nothing in it isn't drawn. */
function LinkGroup({
  title,
  icon: Icon,
  rows,
  onNavigate,
}: {
  title: string;
  icon: typeof ArrowUpRight;
  rows: LinkRowData[];
  onNavigate?: (key: string) => void;
}) {
  if (rows.length === 0) return null;
  return (
    <div className="min-w-0">
      <div className="mb-0.5 flex items-center gap-1.5 text-micro text-faint">
        <Icon className="size-3" />
        {title}
        <span className="tabular">{rows.length}</span>
      </div>
      {rows.map((row, i) => (
          <LinkRow
            key={i}
            label={row.label}
            kind={row.kind}
            error={row.error}
            onOpen={onNavigate ? () => onNavigate(row.navKey) : undefined}
          />
      ))}
    </div>
  );
}

interface Props {
  memory: MemoryLike;
  roomName?: string;
  /** Opens another memory by key — supplied by whatever owns the selection. */
  onNavigate?: (key: string) => void;
  /** Rail peek vs full-page wiki layout. */
  variant?: "rail" | "page";
  /** When set, Rendered mode shows expanded transclusions instead of raw
   *  `![[…]]` markers. */
  renderedBody?: string | null;
  /** Clamp a body taller than this many pixels behind an Expand button. Set by
   *  surfaces that put a conversation under the body, where a long body would
   *  otherwise push it out of reach. Unset renders the body whole. */
  collapseBodyAt?: number | null;
  /** The surface the body sits on, so its fade matches. */
  bodyFade?: "bg" | "paper" | "surface" | "elevated";
  /** Head it with a sticky toolbar naming the key, for a surface that shows it nowhere else. */
  showKey?: boolean;
  /** With `showKey`, something around it already names the memory (a tab, a
   *  drawer's title): the toolbar leads with the whole key, small, and its
   *  facts, instead of the icon and the key as the page's title. */
  named?: boolean;
  /** More controls at the end of the header (a tab's Edit and its own page). */
  actions?: React.ReactNode;
  /** Classes for everything under the header, so a page can center its body
   *  while the toolbar spans the width. */
  bodyClassName?: string;
  /** What leads the body, such as a task's own header. When it names the
   *  memory, `title` is that name, and a body that opens with it drops the line. */
  lead?: React.ReactNode;
  title?: string;
}

/** The body, clamped where the surface asked for it and untouched where it
 *  didn't — so a surface that renders the body alone keeps rendering it whole. */
function MaybeExpandable({
  collapseAt,
  fade,
  children,
}: {
  collapseAt: number | null;
  fade: "bg" | "paper" | "surface" | "elevated";
  children: React.ReactNode;
}) {
  if (!collapseAt) return <>{children}</>;
  return (
    <Expandable collapsedHeight={collapseAt} fade={fade} label="the task body">
      {children}
    </Expandable>
  );
}

/** How many characters of a key's name stay before its folder is cut too. */
const NAME_FLOOR = 8;

/**
 * A memory's whole key, its folder and its name, as one control that copies
 * it. It's what a person types after `[[`, passes to `mycelium memory get`, or
 * pastes to someone, so every view of a memory shows it. In a narrow pane the
 * name is cut short first, since the folder is what a tab's title can't show;
 * the copy is always the whole key.
 */
export function MemoryKey({
  memoryKey,
  size = "label",
  heading = false,
}: {
  memoryKey: string;
  size?: "label" | "micro";
  /** The page's own title, so it's its heading too. */
  heading?: boolean;
}) {
  const [copied, setCopied] = useState(false);
  const slash = memoryKey.lastIndexOf("/");
  const folder = slash >= 0 ? memoryKey.slice(0, slash + 1) : "";
  const name = memoryKey.slice(slash + 1);
  const copy = async () => {
    await copyText(memoryKey);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };
  const Tag = heading ? "h1" : "span";
  return (
    <Tag className="flex min-w-0">
      <button
        type="button"
        onClick={() => void copy()}
        title={`Copy ${memoryKey}`}
        aria-label={`Copy ${memoryKey}`}
        className={cn(
          "group/key flex min-w-0 items-center rounded font-mono hover:text-text focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-accent",
          size === "label" ? "text-label" : "text-micro",
        )}
      >
        {/* The name gives way first, down to a few characters; only then
            does a deep folder (`context/summary/work/`) get cut too. */}
        {folder && <span className="min-w-0 truncate text-muted-foreground">{folder}</span>}
        <span
          className={cn("min-w-0 shrink-[1000] truncate", size === "label" ? "text-text" : "text-muted-foreground")}
          style={{ minWidth: name.length > NAME_FLOOR ? `${NAME_FLOOR}ch` : undefined }}
        >
          {name}
        </span>
        {copied ? (
          <Check className="ml-1 size-3 flex-shrink-0 text-green" aria-hidden />
        ) : (
          <Copy className="ml-1 size-3 flex-shrink-0 text-faint opacity-0 transition-opacity group-hover/key:opacity-100 group-focus-visible/key:opacity-100" aria-hidden />
        )}
      </button>
    </Tag>
  );
}

/** Copies the memory's whole body as stored, with no frontmatter: what
 *  `mycelium memory get <key> --body` prints. It says Copied for a moment. */
function CopyMemory({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    await copyText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };
  return (
    <ToolButton label={copied ? "Copied" : "Copy memory"} onClick={() => void copy()}>
      {copied ? <Check className="size-3.5 text-green" /> : <Copy className="size-3.5" />}
    </ToolButton>
  );
}

/** The body without its first line when that line is the title shown above it. */
function withoutTitle(body: string, title: string): string {
  const lines = body.split("\n");
  const first = lines.findIndex((l) => l.trim() !== "");
  if (first < 0 || lines[first].replace(/^#+\s*/, "").trim() !== title.trim()) return body;
  return lines.slice(first + 1).join("\n").replace(/^\s+/, "");
}

/** Raw markdown, as a toggle that stays pressed while it's on. */
function ViewToggle({ raw, onChange }: { raw: boolean; onChange: (raw: boolean) => void }) {
  return (
    <ToolButton label="Raw" pressed={raw} onClick={() => onChange(!raw)}>
      <Code className="size-3.5" />
    </ToolButton>
  );
}

/** Read-only review/audit of one memory: metadata, its markdown body, its links. */
export function MemoryDetail({
  memory,
  roomName,
  onNavigate,
  variant = "rail",
  renderedBody = null,
  collapseBodyAt = null,
  bodyFade = "bg",
  showKey = false,
  named = false,
  actions,
  bodyClassName,
  lead,
  title,
}: Props) {
  const pad = variant === "page" ? "px-6 md:px-8" : "px-5";
  const [raw, setRaw] = useState(false);
  // An upload's file stands where its body would; the body (a line about the
  // file, or a text file's text) is still there under Raw.
  const isUpload = Boolean(roomName) && isUploadKey(memory.key);
  const { uploads, loading: uploadsLoading } = useRoomUploads(isUpload ? (roomName ?? "") : "");
  const upload = isUpload ? uploads.find((u) => u.key === memory.key) : undefined;
  const [lightbox, setLightbox] = useState(false);
  const [jsonView, setJsonView] = useState(false);
  const [outbound, setOutbound] = useState<MemoryLink[]>([]);
  const [backlinks, setBacklinks] = useState<MemoryLink[]>([]);
  const text = memory.content_text ?? formatValue(memory.value);
  const shownBody = !raw && renderedBody ? renderedBody : text;
  const displayText = !raw && title ? withoutTitle(shownBody, title) : shownBody;
  const rawIsJson = useMemo(() => isJsonRawText(text), [text]);
  // A `view: html` memory renders as its page; Raw still shows the markdown.
  const page = useMemo(() => viewOf(memory.meta, text), [memory.meta, text]);
  // jsonView only means anything in raw mode.
  const effectiveJsonView = raw && jsonView;
  const rawDisplay =
    effectiveJsonView && rawIsJson ? (prettyPrintJsonRawText(text) ?? text) : text;

  useEffect(() => {
    if (!roomName) return;
    let live = true;
    fetchMemoryLinks(roomName, memory.key).then(links => {
      if (!live) return;
      setOutbound(links.outbound);
      setBacklinks(links.backlinks);
    });
    return () => {
      live = false;
    };
  }, [roomName, memory.key]);

  const broken = useMemo(
    () => new Set(outbound.filter(l => !l.resolved).map(l => l.target)),
    [outbound],
  );

  const outboundRows = useMemo<LinkRowData[]>(
    () =>
      outbound.map(link => ({
        label: linkTarget(link),
        navKey: link.target,
        kind: link.relation ?? link.kind,
        error: link.error,
      })),
    [outbound],
  );

  const backlinkRows = useMemo<LinkRowData[]>(
    () =>
      backlinks.map(link => ({
        label: link.source ?? link.target,
        navKey: link.source ?? link.target,
        kind: link.relation ?? link.kind,
      })),
    [backlinks],
  );

  const hasLinks = outbound.length > 0 || backlinks.length > 0;

  const facts = (
    <span className="tabular" title={memory.file_path || undefined}>
      v{memory.version} · {memory.updated_by || memory.created_by}
      {memory.updated_at && (
        <>
          {" · "}
          <time dateTime={memory.updated_at} title={new Date(memory.updated_at).toLocaleString()}>
            {fmtAgo(memory.updated_at)}
          </time>
        </>
      )}
      {upload && ` · ${kindLabel(upload.kind)} · ${formatBytes(upload.size)}`}
    </span>
  );
  const tags = memory.tags?.map(tag => (
    <span key={tag} className="flex-shrink-0 rounded bg-hairline px-1.5 font-mono text-faint">
      {tag}
    </span>
  ));
  // A skill is just a `skills/…` memory — no special pane, just a tag.
  const skill = memory.key.startsWith("skills/") && (
    <span className="flex-shrink-0 rounded border border-accent/30 bg-accent-soft/40 px-1.5 text-micro font-medium text-accent">
      skill
    </span>
  );
  const controls = (
    <div className="ml-auto flex flex-shrink-0 items-center gap-1">
      {raw && rawIsJson && (
        <ToolButton label="Pretty-print JSON" pressed={effectiveJsonView} onClick={() => setJsonView(on => !on)}>
          <Braces className="size-3.5" />
        </ToolButton>
      )}
      <ViewToggle raw={raw} onChange={setRaw} />
      {!upload && <CopyMemory text={text} />}
      {upload && (
        <Tooltip content={`Download ${upload.filename}`}>
          <a href={downloadUrl(upload)} download={upload.filename} aria-label="Download" className={TOOL_BUTTON}>
            <Download className="size-3.5" />
          </a>
        </Tooltip>
      )}
      {actions}
    </div>
  );

  return (
    <div>
      {showKey ? (
        // The page's toolbar, the editor's header in read mode: the key as
        // breadcrumbs, what it is in a quiet line beside it, and the controls.
        <header className="sticky top-0 z-10 flex min-h-10 items-center gap-3 border-b border-border bg-paper/95 px-5 py-1.5 backdrop-blur-sm">
          {named ? (
            // The tab above shows the key's last part; this line has the whole
            // key, to read and copy, then the facts.
            <div className="flex min-w-0 flex-1 items-center gap-2 text-micro text-faint">
              {skill}
              <MemoryKey memoryKey={memory.key} size="micro" />
              <span className="hidden min-w-0 shrink-[100] truncate @xl:block">
                {facts}
                {memory.tags?.map(tag => (
                  <span key={tag} className="ml-2 rounded bg-hairline px-1.5 font-mono">
                    {tag}
                  </span>
                ))}
              </span>
            </div>
          ) : (
            <div className="flex min-w-0 flex-1 items-center gap-2">
              {upload ? (
                <FileImage className="size-3.5 flex-shrink-0 text-muted-foreground" />
              ) : (
                <FileText className="size-3.5 flex-shrink-0 text-muted-foreground" />
              )}
              <MemoryKey memoryKey={memory.key} heading />
              {skill}
              {/* Gives way before the key does. */}
              <span className="hidden min-w-0 shrink-[100] truncate text-micro text-faint @xl:block">
                {facts}
                {memory.tags?.map(tag => (
                  <span key={tag} className="ml-2 rounded bg-hairline px-1.5 font-mono">
                    {tag}
                  </span>
                ))}
              </span>
            </div>
          )}
          {controls}
        </header>
      ) : (
        <header className={`flex min-h-8 flex-wrap items-center gap-x-2 gap-y-1 border-b border-border ${pad} py-1 text-micro text-muted-foreground`}>
          <MemoryKey memoryKey={memory.key} size="micro" />
          {skill}
          {facts}
          {tags}
          {controls}
        </header>
      )}

      <div className={bodyClassName}>
      {lead && <div className={pad}>{lead}</div>}
      {isUpload && !raw && (
        <div className={`${pad} pt-4`}>
          {upload?.kind === "image" ? (
            // An image opens the lightbox here as it does in a message: full
            // size, zoomable, with its copy and download.
            <>
              <button
                type="button"
                onClick={() => setLightbox(true)}
                aria-label={`Preview ${upload.filename}`}
                className="block w-full cursor-zoom-in rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40"
              >
                <UploadPreview upload={upload} onOpenMemory={onNavigate} />
              </button>
              <UploadPreviewDialog
                upload={lightbox ? upload : null}
                onClose={() => setLightbox(false)}
                onOpenMemory={onNavigate}
              />
            </>
          ) : upload ? (
            <UploadPreview upload={upload} onOpenMemory={onNavigate} />
          ) : uploadsLoading ? null : (
            <p className="text-label text-muted-foreground">This upload&apos;s file isn&apos;t on the hub.</p>
          )}
        </div>
      )}

      <div className={`${pad} py-4`} hidden={isUpload && !raw}>
        <MaybeExpandable collapseAt={collapseBodyAt} fade={bodyFade}>
          {raw ? (
            <CodeBlock
              text={rawDisplay}
              className="rounded-lg border border-border bg-surface p-3 font-mono text-micro leading-relaxed text-text"
            >
              {effectiveJsonView ? highlightJson(rawDisplay) : rawDisplay}
            </CodeBlock>
          ) : page ? (
            <>
              {page.description && (
                <MarkdownContent
                  className="contrast mb-3 text-body leading-relaxed text-muted-foreground"
                  onLinkClick={onNavigate}
                  brokenLinks={broken}
                >
                  {page.description}
                </MarkdownContent>
              )}
              <MemoryPageView memory={memory} spec={page} roomName={roomName} onNavigate={onNavigate} />
            </>
          ) : (
            // A memory is read as a page, so its diagrams may run taller.
            <DiagramCap height={DIAGRAM_CAP.memory}>
              {/* Its `mycelium-render` fences draw what the CLI froze at save. */}
              <FrozenBlocks blocks={frozenBlocksOf(memory.meta)} room={roomName} memory={memory} onOpen={onNavigate}>
                <MarkdownContent
                  // `view: prose` asks for the reading layout (globals.css); every other memory stays dense.
                  className={`contrast leading-relaxed ${variant === "page" ? "text-body max-w-prose" : "text-body"}${isProse(memory.meta) ? " prose-reading" : ""}`}
                  onLinkClick={onNavigate}
                  brokenLinks={broken}
                >
                  {displayText}
                </MarkdownContent>
              </FrozenBlocks>
            </DiagramCap>
          )}
        </MaybeExpandable>
      </div>

      {hasLinks && (
        <section className={`border-t border-border ${pad} pt-4 pb-3`}>
          <h2 className="mb-2 text-label font-medium text-text">Links</h2>
          {/* Side by side when both directions have something and there's room. */}
          <div
            className={cn(
              "grid gap-x-8 gap-y-3",
              outbound.length > 0 && backlinks.length > 0 && "@2xl:grid-cols-2",
            )}
          >
            <LinkGroup title="Links to" icon={ArrowUpRight} rows={outboundRows} onNavigate={onNavigate} />
            <LinkGroup title="Referenced by" icon={CornerDownLeft} rows={backlinkRows} onNavigate={onNavigate} />
          </div>
        </section>
      )}
      </div>
    </div>
  );
}
