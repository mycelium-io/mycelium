// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import coreWebVitals from "eslint-config-next/core-web-vitals";
import typescript from "eslint-config-next/typescript";

/** A class with a made-up font size, line height or gap: `text-[11px]`,
 *  `leading-[1.4]`, `-mx-[9px]`. Lengths only, so `text-[var(--x)]`, a color
 *  and a viewport offset like `mt-[12vh]` aren't caught. */
const OFF_SCALE =
  "/(^|[\\s\"'`:!])-?(text|leading|m[trblxy]?|p[trblxy]?|gap(-[xy])?|space-[xy])-\\[-?[0-9.]+(px|rem|em)?\\]/";

/**
 * `tsc --noEmit` covers types; this config adds checks a type checker cannot
 * see — chiefly react-hooks, whose dependency-array checks catch stale
 * closures in the SWR and CodeMirror wiring.
 */
const config = [
  { ignores: [".next/**", "node_modules/**", "out/**", "next-env.d.ts"] },
  ...coreWebVitals,
  ...typescript,
  {
    rules: {
      // Two react-hooks v7 rules that flag idioms used widely across the
      // components (seeding state from an effect, and the `ref.current =
      // latest` pattern for values read from stable callbacks). Left as
      // warnings rather than switched off, so the count is visible and new
      // code can be held to them.
      "react-hooks/set-state-in-effect": "warn",
      "react-hooks/refs": "warn",
    },
  },
  {
    // One type and spacing rhythm: a font size, a line height or a gap comes
    // from the scale (`text-micro`, `leading-5`, `mt-2`), never a number made
    // up in place (`text-[11px]`, `leading-[22px]`, `mt-[40px]`). The sizes
    // are the tokens in globals.css. A value the scale can't express, like an
    // offset that lines up under an icon's center, is declared where it's used
    // with an eslint-disable comment saying why.
    files: ["src/**/*.{ts,tsx}"],
    ignores: ["src/**/*.test.{ts,tsx}"],
    rules: {
      "no-restricted-syntax": [
        "error",
        {
          selector: `Literal[value=${OFF_SCALE}], TemplateElement[value.raw=${OFF_SCALE}]`,
          message:
            "Use the scale, not a one-off: a text-* token from globals.css, a leading-* step, or a spacing step like mt-2.",
        },
      ],
    },
  },
];

export default config;
