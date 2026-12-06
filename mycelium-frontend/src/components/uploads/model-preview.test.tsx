// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// A 3D model linked in a message is drawn as a model to turn when the app can
// draw it from its own bytes, and as a file card when it can't.

import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Upload } from "@/lib/api";
import { glb } from "@/lib/model-file.test";

const roomUploads = vi.hoisted(() => ({
  uploads: [] as Upload[],
  loading: false,
  recheck: (async () => true) as () => Promise<boolean>,
}));
vi.mock("@/lib/room-data", () => ({ useRoomUploads: () => roomUploads }));
vi.mock("@google/model-viewer", () => ({}));

import { AttachmentStrip } from "@/components/uploads/attachment-strip";
import { UploadPreview } from "@/components/uploads/upload-preview";

function model(filename: string): Upload {
  return {
    name: filename,
    key: `uploads/${filename}`,
    filename,
    kind: "model",
    content_type: "model/gltf-binary",
    size: 2048,
    sha256: "h1",
    created_by: "builder",
    created_at: "2026-12-05T12:00:00Z",
    url: `/api/rooms/r/uploads/${filename}/raw`,
  };
}

function serve(bytes: ArrayBuffer) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(bytes)),
  );
}

function strip(upload: Upload) {
  roomUploads.uploads = [upload];
  return render(<AttachmentStrip roomName="r" keys={[upload.key]} onOpen={() => {}} />);
}

beforeEach(() => {
  URL.createObjectURL = vi.fn(() => "blob:model");
  URL.revokeObjectURL = vi.fn();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("a 3D model in a message", () => {
  it("is drawn in the viewer from its own bytes", async () => {
    serve(glb({ asset: { version: "2.0" } }));
    const { container } = strip(model("chair.glb"));
    await waitFor(() => expect(container.querySelector("model-viewer")).not.toBeNull());
    const viewer = container.querySelector("model-viewer")!;
    expect(viewer.getAttribute("src")).toBe("blob:model");
    expect(viewer.hasAttribute("camera-controls")).toBe(true);
    // In the thread it turns but doesn't take the scroll wheel.
    expect(viewer.hasAttribute("disable-zoom")).toBe(true);
    expect(screen.getByRole("button", { name: "Open chair.glb" })).toBeInTheDocument();
  });

  it("is a file card when it points at files beside it", async () => {
    const gltf = new TextEncoder().encode(JSON.stringify({ asset: { version: "2.0" }, buffers: [{ uri: "chair.bin" }] }));
    serve(gltf.buffer as ArrayBuffer);
    const { container } = strip({ ...model("chair.gltf"), content_type: "model/gltf+json" });
    await screen.findByRole("button", { name: "Preview chair.gltf" });
    expect(container.querySelector("model-viewer")).toBeNull();
  });

  it("is a file card for a USDZ, without reading it", () => {
    const fetch = vi.fn();
    vi.stubGlobal("fetch", fetch);
    strip({ ...model("chair.usdz"), content_type: "model/vnd.usdz+zip" });
    expect(screen.getByRole("button", { name: "Preview chair.usdz" })).toHaveTextContent("3D model");
    expect(fetch).not.toHaveBeenCalled();
  });
});

describe("a 3D model in the preview window", () => {
  it("can be zoomed there", async () => {
    serve(glb({ asset: { version: "2.0" } }));
    const { container } = render(<UploadPreview upload={model("chair.glb")} />);
    await waitFor(() => expect(container.querySelector("model-viewer")).not.toBeNull());
    expect(container.querySelector("model-viewer")!.hasAttribute("disable-zoom")).toBe(false);
  });

  it("says why when the app can't draw it", () => {
    render(<UploadPreview upload={{ ...model("chair.usdz"), content_type: "model/vnd.usdz+zip" }} />);
    expect(screen.getByText(/can't show this kind of 3D model/)).toBeInTheDocument();
  });
});
