// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

import { createElement, useEffect, useRef, useState, type ReactNode } from "react";
import { Skeleton } from "@/components/ui/skeleton";
import { fetchUploadBytes, type Upload } from "@/lib/api";
import { gltfJsonOf, keepDecodersInTheApp, modelProblem } from "@/lib/model-file";
import { extensionOf } from "@/lib/uploads";
import { cn } from "@/lib/utils";

type State =
  | { at: "waiting" }
  | { at: "ready"; src: string }
  | { at: "unavailable"; reason: string };

/** True once `ref` has been on screen; true at once where nothing can tell. */
function useSeen(ref: React.RefObject<HTMLElement | null>): boolean {
  const [seen, setSeen] = useState(() => typeof IntersectionObserver === "undefined");
  useEffect(() => {
    const el = ref.current;
    if (seen || !el) return;
    const observer = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting)) setSeen(true);
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, [ref, seen]);
  return seen;
}

/**
 * A 3D model to turn with the pointer. Nothing is loaded until it's on
 * screen: then the file is read, checked to need nothing but itself, and
 * the viewer (`@google/model-viewer`) is loaded and drawn from those bytes.
 * A model it can't draw shows `fallback` with the reason.
 *
 * `inline` is the size it has in a message: it turns but doesn't zoom, so
 * scrolling the thread past it still scrolls the thread.
 */
export function ModelPreview({
  upload,
  inline = false,
  className,
  fallback,
  overlay,
}: {
  upload: Upload;
  inline?: boolean;
  className?: string;
  fallback: (reason: string) => ReactNode;
  /** Drawn over the viewer, such as a caption or a button. */
  overlay?: ReactNode;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [viewer, setViewer] = useState<HTMLElement | null>(null);
  const seen = useSeen(box);
  const [state, setState] = useState<State>({ at: "waiting" });
  const [drawn, setDrawn] = useState(false);

  useEffect(() => {
    if (!seen) return;
    let live = true;
    let src: string | null = null;
    (async () => {
      const bytes = await fetchUploadBytes(upload);
      const problem = modelProblem(gltfJsonOf(bytes, upload.filename));
      if (problem) return { at: "unavailable", reason: problem } as const;
      keepDecodersInTheApp(self as unknown as { ModelViewerElement?: Record<string, unknown> });
      await import("@google/model-viewer");
      const type = extensionOf(upload.filename) === "gltf" ? "model/gltf+json" : "model/gltf-binary";
      src = URL.createObjectURL(new Blob([bytes], { type }));
      return { at: "ready", src } as const;
    })()
      .catch(() => ({ at: "unavailable", reason: "Couldn't load this model." }) as const)
      .then((next) => {
        if (live) setState(next);
        else if (src) URL.revokeObjectURL(src);
      });
    return () => {
      live = false;
      if (src) URL.revokeObjectURL(src);
    };
  }, [seen, upload]);

  // The viewer says when it has drawn the model, or that it couldn't.
  useEffect(() => {
    if (!viewer) return;
    const loaded = () => setDrawn(true);
    const failed = () => setState({ at: "unavailable", reason: "Couldn't draw this model." });
    viewer.addEventListener("load", loaded);
    viewer.addEventListener("error", failed);
    return () => {
      viewer.removeEventListener("load", loaded);
      viewer.removeEventListener("error", failed);
    };
  }, [viewer]);

  if (state.at === "unavailable") return <>{fallback(state.reason)}</>;

  return (
    <div ref={box} className={cn("relative", className)}>
      {!drawn && <Skeleton className="absolute inset-0" />}
      {state.at === "ready" &&
        createElement("model-viewer", {
          ref: setViewer,
          src: state.src,
          alt: `3D model ${upload.filename}`,
          "camera-controls": "",
          "disable-zoom": inline ? "" : undefined,
          "disable-pan": inline ? "" : undefined,
          "interaction-prompt": "none",
          "touch-action": "pan-y",
          "shadow-intensity": "0.6",
          style: { width: "100%", height: "100%", background: "transparent" },
        })}
      {overlay}
    </div>
  );
}
