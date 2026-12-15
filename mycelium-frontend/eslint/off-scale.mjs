// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * A class with a made-up font size, line height or gap, which lint refuses
 * (eslint.config.mjs): `text-[11px]`, `leading-[1.4]`, `-mx-[9px]`, the
 * logical `ps-[14px]`, and a size with a made-up line height after a slash,
 * `text-label/[22px]`. Lengths only, so `text-[var(--x)]`, a color and a
 * viewport offset like `mt-[12vh]` aren't caught.
 *
 * As source text: ESLint's selector takes it inside a string.
 */
export const OFF_SCALE =
  "(^|[\\s\"'`:!])-?(" +
  // A bracketed length on a size, line-height or spacing utility.
  "(text|leading|[mp][trblxyse]?|gap(-[xy])?|space-[xy])-\\[-?[0-9.]+(px|rem|em)?\\]" +
  "|" +
  // A font size with a bracketed line height after a slash.
  "text-[a-z0-9-]+\\/\\[-?[0-9.]+(px|rem|em)?\\]" +
  ")";
