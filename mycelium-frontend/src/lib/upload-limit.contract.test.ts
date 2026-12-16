// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// The largest upload, one number for the hub, the app and the app's own
// server (contracts/uploads.json). The server's proxy cut a body at Next.js's
// 10 MB while the hub took more, so an 18 MB image reached the hub truncated
// and came back as a bare 422.

import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import nextConfig from "../../next.config";
import { detailOf } from "@/lib/api";
import { guardApi } from "@/lib/ui-guard";
import { API_BODY_MAX_BYTES, BODY_HEADROOM_BYTES, tooLarge, UPLOAD_MAX_BYTES } from "@/lib/upload-limit";
import { refusalFor } from "@/lib/uploads";

const contract = JSON.parse(
  readFileSync(path.resolve(__dirname, "../../../contracts/uploads.json"), "utf-8"),
) as { max_bytes: number; headroom_bytes: number };

const MB = 1024 * 1024;

describe("the upload limit", () => {
  it("is the contract's", () => {
    expect(UPLOAD_MAX_BYTES).toBe(contract.max_bytes);
    expect(BODY_HEADROOM_BYTES).toBe(contract.headroom_bytes);
  });

  it("is what the app's own server passes to the hub, with room for the form", () => {
    const proxied = (nextConfig.experimental as { proxyClientMaxBodySize?: number }).proxyClientMaxBodySize;
    expect(proxied).toBe(API_BODY_MAX_BYTES);
    expect(proxied).toBeGreaterThan(UPLOAD_MAX_BYTES);
  });
});

describe("a file past the limit", () => {
  it("is refused before it's sent, naming its size and the limit", () => {
    expect(tooLarge("lighting_comparison.png", 18 * MB)).toBeNull();
    expect(tooLarge("big.mov", 120 * MB)).toBe("big.mov is 120 MB, and the most a room takes is 100 MB.");
    // A hub set lower says so; one set higher is held to what this server passes.
    expect(tooLarge("a.png", 12 * MB, 10 * MB)).toBe("a.png is 12 MB, and the most a room takes is 10 MB.");
    expect(tooLarge("a.png", 120 * MB, 500 * MB)).not.toBeNull();
  });

  it("is refused on its chip in the composer", () => {
    expect(refusalFor({ name: "big.png", size: 120 * MB }, ["png"], 100 * MB)).toBe(
      "120 MB: larger than the 100 MB a room takes",
    );
    expect(refusalFor({ name: "big.png", size: 120 * MB }, ["png"], 500 * MB)).not.toBeNull();
    expect(refusalFor({ name: "ok.png", size: 18 * MB }, ["png"], 100 * MB)).toBeNull();
  });

  it("is refused by the app's server with the reason, not cut short", async () => {
    const big = new Request("http://localhost/api/rooms/r/uploads", {
      method: "POST",
      headers: {
        host: "localhost",
        "content-type": "multipart/form-data; boundary=x",
        "content-length": String(120 * MB),
      },
    });
    const res = guardApi(big, null, false);
    expect(res?.status).toBe(413);
    expect((await res!.json()).detail).toBe("This is 120 MB, and the most a room takes is 100 MB.");

    const fits = new Request("http://localhost/api/rooms/r/uploads", {
      method: "POST",
      headers: {
        host: "localhost",
        "content-type": "multipart/form-data; boundary=x",
        "content-length": String(18 * MB),
      },
    });
    expect(guardApi(fits, null, false)).toBeNull();
  });
});

describe("a refusal from the hub", () => {
  it("reads as its reason, whatever shape it comes in, and never a bare code", () => {
    expect(detailOf({ detail: "big.png is larger than 25 MB" }, 413, "Upload failed")).toBe(
      "big.png is larger than 25 MB",
    );
    expect(detailOf({ detail: [{ msg: "Field required", loc: ["body", "file"] }] }, 422, "Upload failed")).toBe(
      "Field required",
    );
    expect(detailOf({ detail: { error: "x", message: "Not here" } }, 409, "Upload failed")).toBe("Not here");
    expect(detailOf(null, 413, "Upload failed")).toBe("Upload failed: it's larger than the hub takes.");
  });
});
