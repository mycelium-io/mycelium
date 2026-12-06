// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

import {
  createContext,
  useContext,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
} from "react";
import { Maximize2, RotateCcw, X } from "lucide-react";
import { IconButton } from "@/components/ui/icon-button";
import { ModalDialog, MODAL_BACKDROP } from "@/components/ui/modal-dialog";
import { loadViewAsset } from "@/lib/view-assets";
import {
  DIAGRAM_CAP,
  DIAGRAM_MIN_HEIGHT,
  type DiagramFit,
  VIEW_SANDBOX,
  buildMermaidDocument,
  diagramFrameHeight,
  readDiagramMessage,
} from "@/lib/view-page";
import { useViewTheme } from "@/lib/view-theme";

/** A word the frame understands from the app. */
type FrameCommand = "mycelium:explore" | "mycelium:fit" | "mycelium:reset";

const NUDGE_KEYS = new Set(["+", "=", "-", "_", "0", "ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"]);

function command(frame: HTMLIFrameElement | null, type: FrameCommand) {
  frame?.contentWindow?.postMessage({ type }, "*");
}

/** The source, as a code block, when the diagram can't be drawn. */
function DiagramSource({ source }: { source: string }) {
  return (
    <div>
      <pre>
        <code>{source}</code>
      </pre>
      <p className="mt-1 text-micro text-faint">Couldn&apos;t draw this diagram.</p>
    </div>
  );
}

/**
 * One fenced mermaid diagram, in the sandboxed frame a memory page uses.
 *
 * The mermaid build is read when a diagram is actually on screen (the same
 * lazy asset a `view: html` page inlines), then drawn with `securityLevel`
 * strict and no network. The frame fills the column and grows to the diagram,
 * at least {@link DIAGRAM_MIN_HEIGHT}. Expand moves that same frame into a
 * modal dialog — a second copy would parse mermaid again, and taking the frame
 * out of the row with nothing left behind would collapse the row. Inside the
 * large view the wheel, a pinch, or the arrow keys move the diagram.
 */
/** How tall a diagram may be drawn in place where this renders: a message's
 *  cap by default, a memory page's under {@link DiagramCap}. */
const DiagramCapContext = createContext<number>(DIAGRAM_CAP.message);

/** Diagrams inside get a memory page's taller cap. */
export function DiagramCap({ height, children }: { height: number; children: ReactNode }) {
  return <DiagramCapContext.Provider value={height}>{children}</DiagramCapContext.Provider>;
}

/** The fade over a cropped edge: the right side, the foot, or both. */
function cropMask(fit: DiagramFit | null): string | undefined {
  if (!fit) return undefined;
  const fades = [
    fit.cropX ? "linear-gradient(to right, black calc(100% - 3rem), transparent)" : null,
    fit.cropY ? "linear-gradient(to bottom, black calc(100% - 3rem), transparent)" : null,
  ].filter(Boolean);
  return fades.length ? fades.join(", ") : undefined;
}

export function MermaidFrame({ source }: { source: string }) {
  const theme = useViewTheme();
  const cap = useContext(DiagramCapContext);
  const [fit, setFit] = useState<DiagramFit | null>(null);
  const frameRef = useRef<HTMLIFrameElement>(null);
  const slotRef = useRef<HTMLDivElement>(null);
  const stageRef = useRef<HTMLDivElement>(null);
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [asset, setAsset] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const [drawn, setDrawn] = useState(source);
  const [height, setHeight] = useState(DIAGRAM_MIN_HEIGHT);
  const [open, setOpen] = useState(false);

  // A new source is a new diagram. A failure belongs to the source that failed,
  // so a memory edited from a bad diagram to a good one draws again.
  if (drawn !== source) {
    setDrawn(source);
    setFailed(false);
  }

  const blank = source.trim() === "";

  useEffect(() => {
    if (blank) return;
    let live = true;
    loadViewAsset("mermaid")
      .then((src) => {
        if (live) setAsset(src);
      })
      .catch(() => {
        if (live) setFailed(true);
      });
    return () => {
      live = false;
    };
  }, [blank]);

  const doc = useMemo(
    () => (theme && asset && !blank ? buildMermaidDocument(source, theme, asset, cap) : null),
    [theme, asset, blank, source, cap],
  );

  const park = () => {
    const frame = frameRef.current;
    const slot = slotRef.current;
    if (frame && slot && frame.parentElement !== slot) slot.appendChild(frame);
  };

  const dismiss = () => {
    park();
    command(frameRef.current, "mycelium:fit");
    setOpen(false);
  };

  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      if (!frameRef.current || event.source !== frameRef.current.contentWindow) return;
      const msg = readDiagramMessage(event.data);
      if (!msg) return;
      switch (msg.type) {
        case "mycelium:size":
          setHeight(diagramFrameHeight(msg.height));
          return;
        case "mycelium:diagram-size":
          // Kept only when it changed: a new object each time would re-render
          // the frame for nothing on every report.
          setFit((prev) =>
            prev &&
            prev.width === msg.width &&
            prev.height === msg.height &&
            prev.cropX === msg.cropX &&
            prev.cropY === msg.cropY
              ? prev
              : msg,
          );
          return;
        case "mycelium:diagram-error":
          setFailed(true);
          setOpen(false);
          return;
        case "mycelium:expand":
          setOpen(true);
          return;
        case "mycelium:close": {
          const frame = frameRef.current;
          const slot = slotRef.current;
          if (frame && slot && frame.parentElement !== slot) slot.appendChild(frame);
          command(frame, "mycelium:fit");
          setOpen(false);
          return;
        }
        default: {
          const unreachable: never = msg;
          return unreachable;
        }
      }
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, []);

  // The dialog is already open (its own effect ran first). Move the one frame
  // into it, and put the frame back before the dialog leaves the document.
  useLayoutEffect(() => {
    if (!open) return;
    const frame = frameRef.current;
    const stage = stageRef.current;
    const slot = slotRef.current;
    if (frame && stage && frame.parentElement !== stage) stage.appendChild(frame);
    // The frame still has the column's size until the dialog lays out. Explore
    // again on the next frame, once it has the overlay's size.
    const id = requestAnimationFrame(() => command(frame, "mycelium:explore"));
    return () => {
      cancelAnimationFrame(id);
      if (frame && slot && frame.parentElement !== slot) slot.appendChild(frame);
      command(frame, "mycelium:fit");
    };
  }, [open]);

  const onDialogKey = (event: KeyboardEvent<HTMLDialogElement>) => {
    if (event.key === "Escape") {
      // The dialog closes itself. Stop the key here so a thread or a drawer
      // listening on window doesn't close too.
      event.stopPropagation();
      return;
    }
    if (!NUDGE_KEYS.has(event.key)) return;
    event.preventDefault();
    event.stopPropagation();
    frameRef.current?.contentWindow?.postMessage({ type: "mycelium:nudge", key: event.key }, "*");
  };

  if (blank || failed) return <DiagramSource source={source} />;
  if (!doc) return <div aria-busy="true" className="my-[0.5em] w-full" style={{ minHeight: DIAGRAM_MIN_HEIGHT }} />;

  return (
    <div data-testid="mermaid-frame" className="group/diagram relative my-[0.5em] w-full">
      {/* The frame is the column's width; the diagram is drawn in it at its
          own size, top left, and the slot is as tall as what's shown. A
          cropped edge fades, which says there's more in the large view. */}
      <div
        ref={slotRef}
        className="relative w-full"
        style={{
          height: fit ? fit.height : height,
          minHeight: fit ? undefined : DIAGRAM_MIN_HEIGHT,
          maskImage: cropMask(fit),
          WebkitMaskImage: cropMask(fit),
        }}
      >
        <iframe
          ref={frameRef}
          title="Diagram"
          sandbox={VIEW_SANDBOX}
          srcDoc={doc}
          referrerPolicy="no-referrer"
          className="block h-full w-full border-0 bg-transparent"
          onLoad={() => {
            // Moving the frame into the top layer reloads it. Explore once that
            // document is listening; a frame still in the column stays fitted.
            if (open) command(frameRef.current, "mycelium:explore");
            else command(frameRef.current, "mycelium:fit");
          }}
        />
      </div>
      {/* Beside the drawing's top right corner, not on it, and only while the
          pointer is on the diagram or the button has focus. A wide diagram
          leaves no room beside it, so the button sits on its faded edge.
          Without a pointer to hover, a tap on the diagram opens it. */}
      <IconButton
        label="Expand diagram"
        size="sm"
        className="absolute top-0 z-10 bg-popover/90 opacity-0 transition-opacity group-hover/diagram:opacity-100 focus-visible:opacity-100"
        style={{ left: fit && !fit.cropX ? `min(${fit.width + 4}px, calc(100% - 1.75rem))` : "calc(100% - 1.75rem)" }}
        onClick={(event) => {
          event.stopPropagation();
          setOpen(true);
        }}
      >
        <Maximize2 />
      </IconButton>
      {open && (
        <ModalDialog
          ref={dialogRef}
          aria-label="Diagram"
          data-autofocus
          tabIndex={-1}
          onClose={dismiss}
          onKeyDown={onDialogKey}
          className={`flex h-[calc(100dvh-1.5rem)] w-[calc(100vw-1.5rem)] flex-col overflow-hidden rounded-xl border border-border bg-popover p-0 shadow-xl outline-none open:flex sm:h-[calc(100dvh-3rem)] sm:w-[calc(100vw-3rem)] ${MODAL_BACKDROP}`}
        >
          <div className="flex items-center gap-2 border-b border-border px-3 py-1.5">
            <p className="text-micro text-muted-foreground">Scroll or pinch to zoom. Drag or use the arrow keys to pan.</p>
            <div className="ml-auto flex items-center gap-1">
              <IconButton label="Reset zoom" size="sm" onClick={() => command(frameRef.current, "mycelium:reset")}>
                <RotateCcw />
              </IconButton>
              <IconButton label="Close diagram" size="sm" onClick={() => dialogRef.current?.close()}>
                <X />
              </IconButton>
            </div>
          </div>
          <div ref={stageRef} className="min-h-0 flex-1" />
        </ModalDialog>
      )}
    </div>
  );
}
