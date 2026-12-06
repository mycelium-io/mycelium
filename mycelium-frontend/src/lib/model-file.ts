// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// Reading a 3D model upload before it's drawn. The app draws a glTF model
// (`.glb`, or a `.gltf` that carries everything inside it) from its own bytes,
// so the viewer never asks for anything else: a model that would need another
// file, or a decoder fetched from outside the app, is shown as a file to
// download instead.

import { extensionOf } from "@/lib/uploads";

/** How a model upload is shown: drawn as a model to turn, or as a file card. */
export type ModelView = "viewer" | "file";

/** `.glb` and `.gltf` can be drawn; a `.usdz` (or any other model) can't. */
export function modelViewFor(filename: string): ModelView {
  const ext = extensionOf(filename);
  return ext === "glb" || ext === "gltf" ? "viewer" : "file";
}

/** Extensions whose decoder the viewer would load from outside the app. */
const OUTSIDE_DECODERS = ["KHR_draco_mesh_compression", "KHR_texture_basisu", "EXT_meshopt_compression"];

/** Where the viewer looks for the decoders it would otherwise fetch from
 *  Google's and jsDelivr's servers: a path in the app that serves nothing, so a
 *  model that gets past {@link modelProblem} fails to draw rather than reaching
 *  outside. It must not be empty, since the viewer reads empty as "use the
 *  default". Set before the viewer is loaded. */
export const NO_DECODER = "/model-viewer-decoders-not-served/";

export function keepDecodersInTheApp(scope: { ModelViewerElement?: Record<string, unknown> }): void {
  scope.ModelViewerElement = {
    ...scope.ModelViewerElement,
    dracoDecoderLocation: NO_DECODER,
    ktx2TranscoderLocation: NO_DECODER,
    lottieLoaderLocation: `${NO_DECODER}lottie.js`,
  };
}

/** The glTF JSON inside a model's bytes: the whole file for `.gltf`, the
 *  first chunk for `.glb`. `null` when it can't be read. */
export function gltfJsonOf(bytes: ArrayBuffer, filename: string): unknown {
  try {
    if (extensionOf(filename) === "gltf") return JSON.parse(new TextDecoder().decode(bytes));
    const view = new DataView(bytes);
    // Header: magic "glTF", version 2, length; then the JSON chunk's length and type.
    if (bytes.byteLength < 20 || view.getUint32(0, true) !== 0x46546c67 || view.getUint32(4, true) !== 2) return null;
    const length = view.getUint32(12, true);
    if (view.getUint32(16, true) !== 0x4e4f534a || 20 + length > bytes.byteLength) return null;
    return JSON.parse(new TextDecoder().decode(new Uint8Array(bytes, 20, length)));
  } catch {
    return null;
  }
}

/** Why a model can't be drawn from its own bytes, in a sentence, or `null`
 *  when it can. */
export function modelProblem(doc: unknown): string | null {
  if (!doc || typeof doc !== "object") return "This file isn't a model the app can read.";
  const gltf = doc as {
    buffers?: unknown;
    images?: unknown;
    textures?: unknown;
    meshes?: unknown;
    extensionsUsed?: unknown;
    extensionsRequired?: unknown;
  };
  const list = (value: unknown): unknown[] => (Array.isArray(value) ? value : []);
  const uris = [...list(gltf.buffers), ...list(gltf.images)].map((part) => (part as { uri?: unknown } | null)?.uri);
  if (uris.some((uri) => typeof uri === "string" && !uri.startsWith("data:"))) {
    return "This model points at other files, so it can't be shown on its own.";
  }
  // Listed at the top, or carried by a texture or a mesh without being listed:
  // the loader acts on a texture's own extension either way.
  const extensionsOf = (part: unknown) => Object.keys((part as { extensions?: object } | null)?.extensions ?? {});
  const primitives = list(gltf.meshes).flatMap((mesh) => list((mesh as { primitives?: unknown } | null)?.primitives));
  const used = [
    ...list(gltf.extensionsUsed),
    ...list(gltf.extensionsRequired),
    ...list(gltf.textures).flatMap(extensionsOf),
    ...primitives.flatMap(extensionsOf),
  ];
  if (used.some((ext) => typeof ext === "string" && OUTSIDE_DECODERS.includes(ext))) {
    return "This model is compressed in a way the app can't draw.";
  }
  return null;
}
