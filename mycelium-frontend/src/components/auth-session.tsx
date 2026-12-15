// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import { useCurrentUser } from "./current-user";
import { appCall, hasAppSettings } from "@/lib/desktop-app";

/**
 * Browser session state for the OIDC tier. Polls `/api/auth/session` (which
 * reads the backend's /health gate + our cookie), and — when signed in — syncs
 * the self-asserted "acting as" handle to the token's handle, so a gated hub
 * never sees a body handle that disagrees with the token (a 403 in waiting).
 *
 * When the gate is off this is inert: `authRequired` is false and the app
 * renders exactly as before.
 */
interface AuthSessionState {
  loading: boolean;
  authRequired: boolean;
  oidcConfigured: boolean;
  /** Why a hub that asks for sign-in can't be signed in to from here, in plain words. */
  signInProblem: string | null;
  signedIn: boolean;
  handle: string | null;
  /** Signed in, but the hub has no handle for this sign-in yet: the person
   *  picks one (`HandlePicker`) before anything else. */
  needsHandle: boolean;
  /** With `needsHandle`, the handle their sign-in would have given. */
  suggested: string | null;
}

interface AuthSession extends AuthSessionState {
  login: () => void;
  logout: () => Promise<void>;
  refresh: () => Promise<void>;
}

const Ctx = createContext<AuthSession | null>(null);

const INITIAL: AuthSessionState = {
  loading: true,
  authRequired: false,
  oidcConfigured: false,
  signInProblem: null,
  signedIn: false,
  handle: null,
  needsHandle: false,
  suggested: null,
};

export function AuthSessionProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthSessionState>(INITIAL);
  const { setPrincipal } = useCurrentUser();

  const refresh = useCallback(async () => {
    try {
      const res = await fetch("/api/auth/session", { cache: "no-store" });
      const d = (await res.json()) as Partial<AuthSessionState>;
      const next: AuthSessionState = {
        loading: false,
        authRequired: Boolean(d.authRequired),
        oidcConfigured: Boolean(d.oidcConfigured),
        signInProblem: d.signInProblem ?? null,
        signedIn: Boolean(d.signedIn),
        handle: d.handle ?? null,
        needsHandle: Boolean(d.needsHandle),
        suggested: d.suggested ?? null,
      };
      setState(next);
      if (next.signedIn && next.handle) setPrincipal(next.handle);
    } catch {
      setState((s) => ({ ...s, loading: false }));
    }
  }, [setPrincipal]);

  useEffect(() => {
    // Async fetch; setState happens in refresh()'s .then(), not the effect body.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    refresh();
  }, [refresh]);

  // A 401 from any API call (e.g. an access token that expired mid-session)
  // re-checks the session, so the gate re-engages instead of silently emptying.
  useEffect(() => {
    const onUnauthorized = () => refresh();
    window.addEventListener("mycelium:auth-required", onUnauthorized);
    return () => window.removeEventListener("mycelium:auth-required", onUnauthorized);
  }, [refresh]);

  const login = useCallback(async () => {
    const returnTo = window.location.pathname + window.location.search;
    // Asked for by this page (a navigation couldn't prove it came from the
    // app), then a full-page navigation to the IdP, which comes back to the
    // callback, where the session is kept.
    let to: string;
    try {
      const res = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ return_to: returnTo }),
      });
      const body = (await res.json()) as { url?: string; detail?: string };
      to = body.url ?? `/?auth_error=${encodeURIComponent(body.detail ?? "sign-in could not start")}`;
    } catch {
      to = `/?auth_error=${encodeURIComponent("sign-in could not start")}`;
    }
    // In the desktop app the window never leaves the app's own pages, except
    // for a sign-in it was told about first: say so before going to the IdP.
    if (hasAppSettings() && new URL(to, window.location.href).origin !== window.location.origin) {
      await appCall("expect_sign_in").catch(() => {});
    }
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination
    window.location.href = to;
  }, []);

  const logout = useCallback(async () => {
    await fetch("/api/auth/logout", { method: "POST" });
    setPrincipal("");
    // Full-page reload, so no React state survives the cleared session cookie.
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination
    window.location.href = "/";
  }, [setPrincipal]);

  return <Ctx.Provider value={{ ...state, login, logout, refresh }}>{children}</Ctx.Provider>;
}

export function useAuthSession(): AuthSession {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error("useAuthSession must be used within an AuthSessionProvider");
  return ctx;
}
