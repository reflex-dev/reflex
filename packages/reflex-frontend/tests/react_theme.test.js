/**
 * `utils/react-theme.js` where the browser denies the page localStorage.
 */
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { app, registerApp } from "$/utils/context-registry";
import { ThemeProvider, useTheme } from "$/utils/react-theme";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let defaults;

beforeEach(() => {
  defaults = {
    defaultColorMode: app.defaultColorMode,
    isDevMode: app.isDevMode,
  };
  // jsdom has no matchMedia; report a light system preference.
  window.matchMedia = vi.fn(() => ({
    matches: false,
    addEventListener: () => {},
    removeEventListener: () => {},
  }));
  // What Chromium does for a cross-site iframe with third-party cookies
  // blocked: reading the property throws.
  vi.spyOn(window, "localStorage", "get").mockImplementation(() => {
    throw new DOMException(
      "Access is denied for this document.",
      "SecurityError",
    );
  });
});

afterEach(() => {
  vi.restoreAllMocks();
  delete window.matchMedia;
  registerApp(defaults);
  document.documentElement.className = "";
  document.body.replaceChildren();
});

/** Render a ThemeProvider and return the theme context it provides. */
const renderTheme = async (defaultTheme) => {
  const seen = {};
  const Probe = () => {
    Object.assign(seen, useTheme());
    return null;
  };
  const container = document.body.appendChild(document.createElement("div"));
  const root = createRoot(container);
  await act(async () => {
    root.render(
      createElement(ThemeProvider, { defaultTheme }, createElement(Probe)),
    );
  });
  return { seen, unmount: () => act(async () => root.unmount()) };
};

test.each([
  false,
  true,
])("the theme provider renders the default theme without storage (dev mode %s)", async (isDevMode) => {
  registerApp({ defaultColorMode: "dark", isDevMode });
  const { seen, unmount } = await renderTheme("dark");

  expect(seen.theme).toBe("dark");
  expect(document.documentElement.classList.contains("dark")).toBe(true);

  // A change still applies to the page; it just is not persisted.
  await act(async () => seen.setTheme("light"));
  expect(seen.theme).toBe("light");
  expect(document.documentElement.classList.contains("light")).toBe(true);
  await unmount();
});
