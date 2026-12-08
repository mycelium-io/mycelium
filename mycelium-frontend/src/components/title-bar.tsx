// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

import type { ReactNode } from "react";
import Image from "next/image";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Search, Settings } from "lucide-react";
import { AccountMenu } from "@/components/account-menu";
import { KeyBadge } from "@/components/key-badge";
import { useOpenSearch } from "@/components/global-search";
import { KbdChord } from "@/components/ui/kbd";
import { NotificationBell } from "@/components/notification-bell";
import { iconButtonClass } from "@/components/ui/icon-button";
import { Tooltip } from "@/components/ui/tooltip";
import { settingHref } from "@/lib/client-settings";
import { desktopMachine, useIsDesktop } from "@/lib/desktop";
import { useHubAddress } from "@/lib/hub-address";

/**
 * Which hub this is, as the title bar names it: a hub on this computer by
 * that ("This Mac" in the app on a Mac), any other by its host name. Never a port,
 * which says nothing to a person. Empty while rendering on the server.
 */
export function hubLabel(host: string, desktop: boolean, machine: string = desktopMachine()): string {
  const name = host.replace(/:\d+$/, "");
  if (/^(127\.0\.0\.1|localhost|\[::1\])$/.test(name)) return desktop ? `This ${machine}` : "This computer";
  return name;
}

export function useHubLabel(): string {
  const desktop = useIsDesktop();
  const address = useHubAddress();
  return hubLabel(address.replace(/^[a-z]+:\/\//, ""), desktop);
}

/** The way into Settings from every screen. Lit while a settings page is open. */
function SettingsButton() {
  const onSettings = (usePathname() ?? "").startsWith("/settings");
  return (
    <Tooltip content="Settings" side="bottom">
      <Link
        href={settingHref("general")}
        aria-label="Settings"
        aria-current={onSettings ? "page" : undefined}
        className={iconButtonClass("md", "aria-[current=page]:bg-hairline")}
      >
        <Settings />
      </Link>
    </Tooltip>
  );
}

/**
 * Drawn like a text field in the middle of the title bar, so search is where
 * people look for it. It is a button: clicking it opens the search palette
 * (the same as `/`), which is where typing happens. Hidden where the bar is too
 * narrow to hold it beside the breadcrumb, and outside the app's search.
 */
function SearchBar() {
  const openSearch = useOpenSearch();
  if (!openSearch) return null;
  return (
    <button
      type="button"
      onClick={openSearch}
      aria-label="Search"
      className="absolute left-1/2 top-1/2 hidden h-6 w-[min(26rem,34vw)] -translate-x-1/2 -translate-y-1/2 items-center gap-2 rounded-md border border-border bg-bg px-2 text-left text-faint transition-colors hover:border-border2 hover:text-muted-foreground lg:flex"
    >
      <Search className="size-3.5 flex-shrink-0" />
      <span className="min-w-0 flex-1 truncate">Search</span>
      <KbdChord size="xs" tone="muted" action="search.open" />
    </button>
  );
}

/**
 * The strip across the top of every screen, the way an editor draws one:
 * where you are on the left (the hub, then the page), and who you are on the
 * right. Thin, and the same in a browser and in the desktop app.
 */
export function TitleBar({ crumb, right }: { crumb?: ReactNode; right?: ReactNode }) {
  const hub = useHubLabel();
  return (
    <header className="relative flex h-9 flex-shrink-0 items-center gap-1 border-b border-border bg-surface px-2 text-label">
      <Link
        href="/"
        className="relative flex min-w-0 items-center gap-2 rounded-md px-1.5 py-1 text-muted-foreground transition-colors hover:bg-hairline hover:text-text"
      >
        <Image src="/logo-128.png" alt="Mycelium" width={16} height={16} className="flex-shrink-0 opacity-90" />
        <span className="truncate font-medium">{hub || "Mycelium"}</span>
        <KeyBadge action="nav.home" />
      </Link>
      {crumb && (
        <>
          <span aria-hidden className="text-faint">
            /
          </span>
          <div className="flex min-w-0 items-center gap-1 text-text">{crumb}</div>
        </>
      )}
      <SearchBar />
      <div className="ml-auto flex flex-shrink-0 items-center gap-0.5">
        {right}
        <SettingsButton />
        <NotificationBell />
        <AccountMenu />
      </div>
    </header>
  );
}
