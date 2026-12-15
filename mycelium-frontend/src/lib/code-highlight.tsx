// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

// Code drawn in its language's colors. Prism splits the text into tokens and
// each is drawn as a React span, so no HTML string is ever set. Prism and its
// grammars load with the first code block that needs them, not with the app.
// The colors are the app's tokens (`.token.*` in globals.css). Which language
// a block is, is `lib/code-language.ts`.

import { useEffect, useState, type ReactNode } from "react";

interface PrismToken {
  type: string;
  content: string | PrismToken | (string | PrismToken)[];
  alias?: string | string[];
}

export interface Prism {
  languages: Record<string, unknown>;
  tokenize(text: string, grammar: unknown): (string | PrismToken)[];
}

let loading: Promise<Prism> | null = null;

/** Prism with every grammar the selector offers. Its main file brings HTML,
 *  CSS and JavaScript; the rest load after it, each after what it builds on. */
export function loadPrism(): Promise<Prism> {
  loading ??= (async () => {
    // Manual, so Prism doesn't go looking for code on the page by itself.
    const scope = globalThis as { Prism?: unknown };
    scope.Prism = { manual: true };
    const prism = ((await import("prismjs")) as { default: Prism }).default;
    scope.Prism = prism;
    await import("prismjs/components/prism-typescript");
    await import("prismjs/components/prism-markdown");
    await import("prismjs/components/prism-go");
    await import("prismjs/components/prism-rust");
    await import("prismjs/components/prism-toml");
    await import("prismjs/components/prism-bash");
    await import("prismjs/components/prism-python");
    await import("prismjs/components/prism-json");
    await import("prismjs/components/prism-yaml");
    await import("prismjs/components/prism-sql");
    await import("prismjs/components/prism-diff");
    return prism;
  })();
  return loading;
}

/** Prism once it has loaded; null until then, and while `wanted` is false. */
export function usePrism(wanted: boolean): Prism | null {
  const [prism, setPrism] = useState<Prism | null>(null);
  useEffect(() => {
    if (!wanted || prism) return;
    let live = true;
    void loadPrism().then((p) => live && setPrism(p));
    return () => {
      live = false;
    };
  }, [wanted, prism]);
  return prism;
}

function draw(token: string | PrismToken | (string | PrismToken)[], key: number): ReactNode {
  if (typeof token === "string") return token;
  if (Array.isArray(token)) return token.map((t, i) => draw(t, i));
  const alias = Array.isArray(token.alias) ? token.alias.join(" ") : (token.alias ?? "");
  return (
    <span key={key} className={`token ${token.type} ${alias}`.trim()}>
      {draw(token.content, 0)}
    </span>
  );
}

/** `text` in `language`'s colors; the text as it is when Prism has no grammar for it. */
export function highlight(prism: Prism, text: string, language: string): ReactNode {
  const grammar = prism.languages[language];
  if (!grammar) return text;
  return prism.tokenize(text, grammar).map((t, i) => draw(t, i));
}
