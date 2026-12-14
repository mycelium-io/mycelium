// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { describe, expect, it } from "vitest";
import { fileUrlPath, isPath, resolvePath } from "@/lib/local-paths";

describe("isPath", () => {
  it("takes a relative path to a file, and rooted ones", () => {
    for (const path of [
      "palisade-wt/qa-room-identity/build/room-identity/gallery/room_identity.html",
      "src/app.ts",
      "/etc/hosts",
      "~/Documents/notes",
      "./build/out",
      "../shared/readme.md",
    ]) {
      expect(isPath(path), path).toBe(true);
    }
  });

  it("leaves words, fractions and single names alone", () => {
    for (const text of ["and/or", "1/2", "read/write", "/remote-control", "notes.md", "https://example.com/a.html"]) {
      expect(isPath(text), text).toBe(false);
    }
  });
});

describe("resolvePath", () => {
  it("reads a relative path in the sender's folder", () => {
    expect(resolvePath("palisade-wt/a/gallery.html", "/home/me/claude")).toBe("/home/me/claude/palisade-wt/a/gallery.html");
    expect(resolvePath("./build/x.html", "/home/me/claude/")).toBe("/home/me/claude/build/x.html");
    expect(resolvePath("../other/x.html", "/home/me/claude")).toBe("/home/me/other/x.html");
  });

  it("keeps an absolute or home path as written", () => {
    expect(resolvePath("/etc/hosts", null)).toBe("/etc/hosts");
    expect(resolvePath("~/notes/a.md", "/somewhere")).toBe("~/notes/a.md");
  });

  it("has nothing to show for a relative path with no folder", () => {
    expect(resolvePath("build/x.html", null)).toBeNull();
  });
});

describe("fileUrlPath", () => {
  it("gives the path a file URL on this computer names, decoded", () => {
    expect(fileUrlPath("file:///home/me/a%20b/x.html")).toBe("/home/me/a b/x.html");
    expect(fileUrlPath("file://localhost/etc/hosts")).toBe("/etc/hosts");
  });

  it("has none for another host or a broken URL", () => {
    expect(fileUrlPath("file://server/share/x")).toBeNull();
    expect(fileUrlPath("file:///bad%zz")).toBeNull();
  });
});
