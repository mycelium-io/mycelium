// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { describe, expect, it } from "vitest";

import { gltfJsonOf, keepDecodersInTheApp, modelProblem, modelViewFor } from "@/lib/model-file";

/** A binary glTF holding `doc` as its JSON chunk. */
export function glb(doc: object): ArrayBuffer {
  let json = JSON.stringify(doc);
  while (json.length % 4) json += " ";
  const body = new TextEncoder().encode(json);
  const out = new ArrayBuffer(20 + body.length);
  const view = new DataView(out);
  view.setUint32(0, 0x46546c67, true); // "glTF"
  view.setUint32(4, 2, true);
  view.setUint32(8, out.byteLength, true);
  view.setUint32(12, body.length, true);
  view.setUint32(16, 0x4e4f534a, true); // "JSON"
  new Uint8Array(out, 20).set(body);
  return out;
}

const text = (s: string) => new TextEncoder().encode(s).buffer as ArrayBuffer;

describe("modelViewFor", () => {
  it("draws glTF files and offers anything else as a file", () => {
    expect(modelViewFor("chair.glb")).toBe("viewer");
    expect(modelViewFor("Chair.GLTF")).toBe("viewer");
    expect(modelViewFor("chair.usdz")).toBe("file");
  });
});

describe("gltfJsonOf", () => {
  it("reads the JSON chunk of a .glb and the whole of a .gltf", () => {
    const doc = { asset: { version: "2.0" } };
    expect(gltfJsonOf(glb(doc), "a.glb")).toEqual(doc);
    expect(gltfJsonOf(text(JSON.stringify(doc)), "a.gltf")).toEqual(doc);
  });

  it("reads nothing from bytes that aren't glTF", () => {
    expect(gltfJsonOf(text("PK\u0003\u0004 not a model at all"), "a.glb")).toBeNull();
    expect(gltfJsonOf(text("not json"), "a.gltf")).toBeNull();
  });
});

describe("modelProblem", () => {
  it("passes a model that carries everything inside it", () => {
    expect(modelProblem({ asset: { version: "2.0" }, buffers: [{ byteLength: 4 }] })).toBeNull();
    expect(modelProblem({ buffers: [{ uri: "data:application/octet-stream;base64,AAAA" }] })).toBeNull();
  });

  it("refuses a model that points at other files", () => {
    expect(modelProblem({ buffers: [{ uri: "chair.bin" }] })).toMatch(/points at other files/);
    expect(modelProblem({ images: [{ uri: "https://example.com/wood.png" }] })).toMatch(/points at other files/);
  });

  it("refuses compression whose decoder would come from outside the app", () => {
    expect(modelProblem({ extensionsUsed: ["KHR_draco_mesh_compression"] })).toMatch(/compressed/);
    expect(modelProblem({ extensionsRequired: ["EXT_meshopt_compression"] })).toMatch(/compressed/);
    expect(modelProblem({ extensionsUsed: ["KHR_materials_unlit"] })).toBeNull();
  });

  it("refuses compression a texture or mesh carries without listing it", () => {
    expect(modelProblem({ textures: [{ extensions: { KHR_texture_basisu: { source: 0 } } }] })).toMatch(/compressed/);
    const draco = { meshes: [{ primitives: [{ extensions: { KHR_draco_mesh_compression: {} } }] }] };
    expect(modelProblem(draco)).toMatch(/compressed/);
  });
});

describe("keepDecodersInTheApp", () => {
  it("points every decoder the viewer would fetch at a path in the app", () => {
    const scope: { ModelViewerElement?: Record<string, unknown> } = { ModelViewerElement: { powerPreference: "low-power" } };
    keepDecodersInTheApp(scope);
    const config = scope.ModelViewerElement!;
    expect(config.powerPreference).toBe("low-power");
    for (const key of ["dracoDecoderLocation", "ktx2TranscoderLocation", "lottieLoaderLocation"]) {
      expect(String(config[key])).toMatch(/^\/model-viewer-decoders-not-served\//);
    }
  });

  it("refuses what isn't a glTF document", () => {
    expect(modelProblem(null)).toMatch(/isn't a model/);
  });
});
