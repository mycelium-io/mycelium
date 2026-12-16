import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";

vi.mock("@/components/account-menu", () => ({ AccountMenu: () => <span>account</span> }));
vi.mock("@/components/notification-bell", () => ({ NotificationBell: () => <span>bell</span> }));
vi.mock("@/components/key-badge", () => ({ KeyBadge: () => null }));
const pathname = vi.hoisted(() => ({ current: "/" }));
vi.mock("next/navigation", () => ({ usePathname: () => pathname.current }));
const openSearch = vi.hoisted(() => vi.fn());
vi.mock("@/components/global-search", () => ({ useOpenSearch: () => openSearch }));

import userEvent from "@testing-library/user-event";
import { TitleBar, hubLabel } from "./title-bar";

beforeEach(() => {
  pathname.current = "/";
});

describe("hubLabel", () => {
  it("names a hub on this computer, never by its port", () => {
    expect(hubLabel("localhost:59370", false)).toBe("This computer");
    expect(hubLabel("127.0.0.1:8000", true, "Mac")).toBe("This Mac");
    expect(hubLabel("127.0.0.1:8000", true, "computer")).toBe("This computer");
    expect(hubLabel("[::1]:3000", false)).toBe("This computer");
  });

  it("names any other hub by its host alone", () => {
    expect(hubLabel("hub.example.com:8443", false)).toBe("hub.example.com");
    expect(hubLabel("hub.example.com", true)).toBe("hub.example.com");
  });
});

describe("TitleBar", () => {
  it("leads home, then shows where you are, and who you are on the right", () => {
    render(<TitleBar crumb={<span>atlas</span>} right={<span>theme</span>} />);
    expect(screen.getByRole("link", { name: /Mycelium/ })).toHaveAttribute("href", "/");
    expect(screen.getByText("atlas")).toBeInTheDocument();
    expect(screen.getByText("/", { selector: "span[aria-hidden]" })).toBeInTheDocument();
    expect(screen.getByText("theme")).toBeInTheDocument();
    expect(screen.getByText("account")).toBeInTheDocument();
  });

  it("draws no separator without a page to name", () => {
    render(<TitleBar />);
    // The breadcrumb's separator, not the search bar's `/` keycap.
    expect(screen.queryByText("/", { selector: "span[aria-hidden]" })).not.toBeInTheDocument();
  });

  it("has a settings button on every screen that opens General", () => {
    for (const where of ["/", "/room/dependencies"]) {
      pathname.current = where;
      const { unmount } = render(<TitleBar />);
      const gear = screen.getByRole("link", { name: "Settings" });
      expect(gear).toHaveAttribute("href", "/settings/general");
      expect(gear).not.toHaveAttribute("aria-current");
      unmount();
    }
  });

  it("opens the search palette from the search bar, which takes no typing itself", async () => {
    openSearch.mockClear();
    render(<TitleBar />);
    const search = screen.getByRole("button", { name: "Search" });
    expect(search.tagName).toBe("BUTTON");
    await userEvent.click(search);
    expect(openSearch).toHaveBeenCalledTimes(1);
  });

  it("lights the settings button while a settings page is open", () => {
    pathname.current = "/settings/keys";
    render(<TitleBar />);
    expect(screen.getByRole("link", { name: "Settings" })).toHaveAttribute("aria-current", "page");
  });
});
