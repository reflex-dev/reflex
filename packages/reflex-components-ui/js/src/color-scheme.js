// UI SDK's color scheme, kept by Reflex's color mode.
//
// `createColorScheme` keeps the scheme people choose in the storage it is
// given. Here that storage is Reflex's color mode: reading it reads the color
// mode, setting it sets the color mode, and a change of the color mode is
// heard by the scheme. Reflex saves the mode under its own key, `theme`, which
// the script UI SDK renders before hydration reads, so the attribute is right
// from the first paint. Nothing else holds the choice.

import { createColorScheme, createLocalStorage } from "@ui-sdk/core";
import { useEffect } from "react";

// Where Reflex saves the color mode, for what runs before the page hydrates.
const saved = createLocalStorage("theme");

/**
 * The color mode of the app, as `ColorModeContext` gives it.
 *
 * @typedef {object} ReflexColorMode
 * @property {string} rawColorMode The mode chosen: "system", "light" or "dark".
 * @property {(mode: string) => void} setColorMode Chooses a mode.
 */

/** @type {ReflexColorMode | null} The color mode, once a page holds it. */
let current = null;

/** @type {Set<(value: string | null) => void>} */
const listeners = new Set();

/**
 * UI SDK's storage of a value, over Reflex's color mode.
 *
 * @type {import("@ui-sdk/core").ValueStorage}
 */
export const reflexColorMode = {
  id: saved.id,
  kind: saved.kind,
  readsOnServer: false,
  // The saved mode on the attribute before hydration, from Reflex's key.
  script: (options) => saved.script(options),
  available: () => current !== null || saved.available(),
  get: () => (current === null ? saved.get() : current.rawColorMode),
  set: (value) => {
    if (current === null) return false;
    current.setColorMode(value);
    return true;
  },
  // Reflex keeps a mode at all times: "system" follows the browser.
  remove: () => reflexColorMode.set("system"),
  subscribe(listener) {
    listeners.add(listener);
    return () => {
      listeners.delete(listener);
    };
  },
};

/**
 * Hand the color mode of the page to the scheme, and each change of it.
 *
 * Called by every component that shows the scheme, with what
 * `useContext(ColorModeContext)` returns.
 *
 * @param {ReflexColorMode} colorMode The color mode of the app.
 */
export function useReflexColorMode(colorMode) {
  const { rawColorMode, setColorMode } = colorMode;
  useEffect(() => {
    const changed = current?.rawColorMode !== rawColorMode;
    current = { rawColorMode, setColorMode };
    if (changed) {
      for (const listener of [...listeners]) listener(rawColorMode);
    }
  }, [rawColorMode, setColorMode]);
}

/**
 * UI SDK's color scheme of the app, on `data-color-scheme` of `<html>`: what
 * `Preferences` shows and an agent or a person sets.
 */
export const colorScheme = createColorScheme({
  storage: reflexColorMode,
  global: true,
});
