// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import type { Metadata } from "next";
import "./globals.css";
// MOCK: the proposed type and spacing rhythm, on with ?rhythm=1.
import "./rhythm-mock.css";
import { ThemeProvider } from "@/components/theme-provider";
import { CustomThemeStyle, ThemeFileSync } from "@/components/custom-theme";
import { WindowThemeSync } from "@/components/window-theme-sync";
import { WindowHiddenMark } from "@/components/window-hidden-mark";
import { THEME_CLASSES, THEME_IDS } from "@/lib/themes";
import { CurrentUserProvider } from "@/components/current-user";
import { MachineFromUrl } from "@/components/machine-from-url";
import { AuthSessionProvider } from "@/components/auth-session";
import { LoginGate } from "@/components/login-gate";
import { NamePrompt } from "@/components/name-prompt";
import { HandlePicker } from "@/components/handle-picker";
import { KeymapProvider } from "@/components/keymap-provider";
import { NotificationsProvider } from "@/components/notifications-provider";
import { StrayDropGuard } from "@/components/stray-drop-guard";
import { SWRProvider } from "@/components/swr-provider";
import { TooltipProvider } from "@/components/ui/tooltip";

export const metadata: Metadata = {
  title: "mycelium",
  description: "Multi-agent coordination + persistent memory",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="dark" suppressHydrationWarning>
      <head>
        {/* MOCK: ?rhythm=1 turns the proposed rhythm on for this tab, and it
            stays on as the tab moves around the app; ?rhythm=0 turns it off. */}
        <script
          dangerouslySetInnerHTML={{
            __html:
              "try{var r=new URLSearchParams(location.search).get('rhythm');if(r!==null)sessionStorage.setItem('rhythm',r);if(sessionStorage.getItem('rhythm')==='1')document.documentElement.dataset.rhythm='1'}catch(e){}",
          }}
        />
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        {/* The next/next/no-page-custom-font rule targets the Pages Router; this is the App Router. */}
        {/* Plex is the variable face, upright and italic: every weight the app
            asks for (a heading's 700, prose's 430) and a real italic, so
            nothing is synthesized from the upright. */}
        {/* eslint-disable-next-line @next/next/no-page-custom-font */}
        <link
          href="https://fonts.googleapis.com/css2?family=Cormorant+Garamond:ital,wght@1,600&family=IBM+Plex+Sans:ital,wght@0,100..700;1,100..700&family=Geist+Mono:wght@400;500;600;700&display=swap"
          rel="stylesheet"
        />
      </head>
      <body className="min-h-screen bg-bg text-text antialiased">
        <ThemeProvider
          attribute="class"
          themes={THEME_IDS}
          value={THEME_CLASSES}
          defaultTheme="dark"
          enableSystem
          disableTransitionOnChange
        >
          {/* One cache for every room read below, above the router so it
              survives navigation between rooms. */}
          <SWRProvider>
            {/* Inside the cache: a custom theme can be one of this machine's
                theme files, and the app follows the one picked there. */}
            <CustomThemeStyle />
            <ThemeFileSync />
            {/* In the desktop app, the title bar follows the theme. */}
            <WindowThemeSync />
            {/* Nothing animates while the window can't be seen. */}
            <WindowHiddenMark />
            {/* A file dropped outside the composer is ignored, not opened in
                place of the app. */}
            <StrayDropGuard />
            <CurrentUserProvider>
              <MachineFromUrl />
              <AuthSessionProvider>
                {/* Gate the whole app: when the backend requires auth and
                    there's no session, this renders the sign-in screen instead
                    of the shell (and its silently-empty room lists). Inert when
                    the gate is off. */}
                <LoginGate>
                  <NotificationsProvider>
                    {/* Tooltips group their delay app-wide, so moving along a
                        toolbar doesn't re-wait per control. */}
                    <TooltipProvider>
                      {/* Above the pages, not inside a page's shell: a page
                          registers its own bindings, so it has to sit under
                          the provider. */}
                      <KeymapProvider>
                        {children}
                        {/* Asks a browser that hasn't said who it is, once. */}
                        <NamePrompt />
                        {/* Asks a signed-in person whose sign-in gives no handle to pick one. */}
                        <HandlePicker />
                      </KeymapProvider>
                    </TooltipProvider>
                  </NotificationsProvider>
                </LoginGate>
              </AuthSessionProvider>
            </CurrentUserProvider>
          </SWRProvider>
        </ThemeProvider>
      </body>
    </html>
  );
}
