import { act, createElement, useState } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

/** @type {import("react-dom/client").Root | null} */
let root = null;

beforeEach(() => {
  vi.resetModules();
  localStorage.clear();
});

afterEach(() => {
  act(() => root?.unmount());
  root = null;
});

/**
 * Load the module afresh: it holds the color mode of the page.
 *
 * @returns {Promise<typeof import("../src/color-scheme.js")>} The module.
 */
const load = () => import("../src/color-scheme.js");

/**
 * Render a page whose color mode is a state, as Reflex's provider keeps it.
 *
 * @param {(colorMode: {rawColorMode: string, setColorMode: (mode: string) => void}) => void} use
 *   The hook of the module, given the color mode.
 * @param {string} initial The mode the page starts in.
 * @returns {{ modes: string[] }} Each mode the page was set to.
 */
function page(use, initial) {
  const modes = /** @type {string[]} */ ([]);
  function Page() {
    const [rawColorMode, setMode] = useState(initial);
    use({
      rawColorMode,
      setColorMode: (mode) => {
        modes.push(mode);
        setMode(mode);
      },
    });
    return null;
  }
  const container = document.createElement("div");
  act(() => {
    root = createRoot(container);
    root.render(createElement(Page));
  });
  return { modes };
}

test("before a page holds the color mode, the scheme reads the one Reflex saved and sets none", async () => {
  localStorage.setItem("theme", "dark");
  const { reflexColorMode, colorScheme } = await load();
  expect([reflexColorMode.get(), reflexColorMode.set("light")]).toEqual([
    "dark",
    false,
  ]);
  expect(colorScheme.attribute).toBe("data-color-scheme");
  expect(colorScheme.global).toBe(true);
});

test("the scheme is the color mode: it reads it, sets it, and hears it change", async () => {
  const { colorScheme, useReflexColorMode } = await load();
  const stop = colorScheme.subscribe(() => {});
  const { modes } = page(useReflexColorMode, "light");
  await act(async () => {});
  expect(colorScheme.get()).toEqual({
    value: "light",
    system: "unknown",
    resolved: "light",
  });

  await act(async () => {
    colorScheme.set("dark");
  });
  expect(modes).toEqual(["dark"]);
  expect(colorScheme.get()).toEqual({
    value: "dark",
    system: "unknown",
    resolved: "dark",
  });

  // Back to the browser's scheme, Reflex's "system", which jsdom does not know.
  await act(async () => {
    colorScheme.set("system");
  });
  expect(modes).toEqual(["dark", "system"]);
  expect(colorScheme.get()).toEqual({
    value: "system",
    system: "unknown",
    resolved: "unknown",
  });
  stop();
});

test("a change of the color mode elsewhere reaches the scheme", async () => {
  const { colorScheme, reflexColorMode, useReflexColorMode } = await load();
  const heard = /** @type {(string | null)[]} */ ([]);
  const stop = reflexColorMode.subscribe((value) => heard.push(value));
  /** @type {(mode: string) => void} */
  let setColorMode = () => {};
  page((colorMode) => {
    setColorMode = colorMode.setColorMode;
    useReflexColorMode(colorMode);
  }, "system");
  await act(async () => {});
  await act(async () => {
    setColorMode("dark");
  });
  expect(heard).toEqual(["system", "dark"]);
  expect(reflexColorMode.get()).toBe("dark");
  expect(colorScheme.get()).toEqual({
    value: "dark",
    system: "unknown",
    resolved: "dark",
  });
  stop();
});
