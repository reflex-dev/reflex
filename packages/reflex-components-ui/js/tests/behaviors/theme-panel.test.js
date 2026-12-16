// The theme panel: it reads the theme element around it, swaps the classes of
// an option on a choice, shows and hides itself with `T`, turns the
// appearance over with `D`, and copies the theme as code.
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import {
  themeCode,
  themePanel,
  themePanelEvent,
  themePanelKey,
  themePanelKeysWait,
} from "$/reflex-ui/behaviors/theme-panel.js";

// Class names as a page joins them: an accent shares the token of its group.
const TABLES = {
  accentColor: {
    blue: "a-blue g-accent",
    red: "a-red g-accent",
    gray: "a-gray g-accent",
  },
  grayColor: { gray: "gr-gray", slate: "gr-slate", mauve: "gr-mauve" },
  radius: { medium: "r-medium", full: "r-full" },
  scaling: { "100%": "s-100", "90%": "s-90" },
  panelBackground: { translucent: "p-t", solid: "p-s" },
  appearance: { light: "ap-light", dark: "ap-dark" },
  matching: { blue: "slate", red: "mauve", gray: "gray" },
  defaults: {
    accentColor: "blue",
    grayColor: "auto",
    radius: "medium",
    scaling: "100%",
    panelBackground: "translucent",
    appearance: "inherit",
  },
};

// The values each option can take in the panel of a test.
const VALUES = {
  accentColor: ["blue", "red", "gray"],
  grayColor: ["auto", "gray", "slate", "mauve"],
  appearance: ["light", "dark"],
  radius: ["medium", "full"],
  scaling: ["100%", "90%"],
  panelBackground: ["translucent", "solid"],
};

/** @type {(() => void) | undefined} */
let stop;

/**
 * Write the radio buttons of a panel, each with the tooltip that describes it.
 *
 * @returns {string} The markup.
 */
function controls() {
  return Object.entries(VALUES)
    .map(([name, values]) =>
      values
        .map(
          (value) =>
            `<label><input type="radio" name="${name}" value="${value}"
              data-rx-theme-option="${name}" aria-describedby="tip-${name}-${value}">
            <div id="tip-${name}-${value}"><p>${value}</p></div></label>`,
        )
        .join(""),
    )
    .join("");
}

/**
 * Put a panel in a page, inside the themes given from the outermost.
 *
 * @param {string[]} themes The classes of each theme element around it.
 * @param {string} around The classes of an element around the innermost.
 * @returns {HTMLElement} The panel.
 */
function render(themes, around = "") {
  let markup =
    `<div id="panel" class="reflex-ui-theme r-medium s-100">${controls()}` +
    `<button data-rx-theme-panel="toggle">T</button>` +
    `<button data-rx-theme-panel="copy">Copy Theme</button>` +
    `<input id="field"></div>`;
  for (const [index, classes] of [...themes].reverse().entries()) {
    markup = `<div class="reflex-ui-theme ${classes}" data-level="${themes.length - index}">${markup}</div>`;
    if (index === 0 && around)
      markup = `<div class="${around}">${markup}</div>`;
  }
  document.body.innerHTML = markup;
  return /** @type {HTMLElement} */ (document.getElementById("panel"));
}

/**
 * Read which value of each option the panel shows.
 *
 * @param {HTMLElement} panel The panel.
 * @returns {Record<string, string>} The value of each checked radio button.
 */
function checked(panel) {
  return Object.fromEntries(
    [...panel.querySelectorAll("input:checked")].map((input) => [
      /** @type {HTMLInputElement} */ (input).dataset.rxThemeOption,
      /** @type {HTMLInputElement} */ (input).value,
    ]),
  );
}

/**
 * Read the text of the tooltip of a value.
 *
 * @param {string} name The option.
 * @param {string} value The value.
 * @returns {string | null | undefined} Its text.
 */
function tip(name, value) {
  return document.querySelector(`#tip-${name}-${value} p`)?.textContent;
}

/**
 * Read the name of the radio button of a value.
 *
 * @param {string} name The option.
 * @param {string} value The value.
 * @returns {string | null | undefined} Its aria-label.
 */
function label(name, value) {
  return document
    .querySelector(`input[data-rx-theme-option="${name}"][value="${value}"]`)
    ?.getAttribute("aria-label");
}

/**
 * Choose a value, as a press on its radio button does.
 *
 * @param {HTMLElement} panel The panel.
 * @param {string} name The option.
 * @param {string} value The value.
 */
function choose(panel, name, value) {
  const input = /** @type {HTMLInputElement} */ (
    panel.querySelector(
      `input[data-rx-theme-option="${name}"][value="${value}"]`,
    )
  );
  input.checked = true;
  themePanelEvent({ type: "change", currentTarget: panel, target: input });
}

/**
 * Press an element of the panel.
 *
 * @param {HTMLElement} panel The panel.
 * @param {Element} target What is pressed.
 */
function press(panel, target) {
  themePanelEvent({ type: "click", currentTarget: panel, target });
}

/**
 * Type a key on the page.
 *
 * @param {string} key The key.
 * @param {KeyboardEventInit} init The modifiers.
 */
function key(key, init = {}) {
  document.dispatchEvent(new KeyboardEvent("keydown", { key, ...init }));
}

/**
 * The classes of the theme element of the app, as its plugin compiles it.
 */
const APP = "a-blue g-accent gr-slate r-medium s-100 p-t";

beforeEach(() => {
  document.documentElement.className = "light";
  document.documentElement.removeAttribute("style");
  document.body.className = "";
});

afterEach(() => {
  stop?.();
  stop = undefined;
  vi.useRealTimers();
  vi.restoreAllMocks();
  document.body.innerHTML = "";
});

test("a panel without an element or a theme around it follows nothing", () => {
  expect(themePanel(null, TABLES, "auto")).toBeUndefined();
  document.body.innerHTML = `<div id="panel" class="reflex-ui-theme">${controls()}</div>`;
  const panel = /** @type {HTMLElement} */ (document.getElementById("panel"));
  expect(themePanel(panel, TABLES, "auto")).toBeUndefined();
  // A choice on a panel that follows nothing changes nothing.
  choose(panel, "accentColor", "red");
  press(panel, panel);
});

test("the panel shows the theme of the app, its gray the automatic one", () => {
  const panel = render([APP]);
  stop = themePanel(panel, TABLES, "auto");
  expect(checked(panel)).toEqual({
    accentColor: "blue",
    grayColor: "auto",
    appearance: "light",
    radius: "medium",
    scaling: "100%",
    panelBackground: "translucent",
  });
  const auto = /** @type {HTMLElement} */ (
    panel.querySelector('input[value="auto"]')?.closest("label")
  );
  expect(auto.style.backgroundColor).toBe("var(--slate-9)");
  expect([tip("grayColor", "auto"), tip("accentColor", "gray")]).toEqual([
    "Auto (Slate)",
    "Gray",
  ]);
});

test("a gray the app names is shown by its name, and a nested theme inherits", () => {
  let panel = render([APP]);
  stop = themePanel(panel, TABLES, "slate");
  expect(checked(panel).grayColor).toBe("slate");
  stop?.();
  // A nested theme with an accent of its own keeps the gray around it, and
  // takes the rest from the app; one with nothing takes the defaults.
  panel = render([APP, "a-red g-accent"]);
  stop = themePanel(panel, TABLES, "auto");
  expect(checked(panel)).toMatchObject({
    accentColor: "red",
    grayColor: "slate",
  });
  stop?.();
  document.body.innerHTML = `<div class="reflex-ui-theme"><div id="panel">${controls()}</div></div>`;
  panel = /** @type {HTMLElement} */ (document.getElementById("panel"));
  stop = themePanel(panel, TABLES, "auto");
  expect(checked(panel)).toMatchObject({
    accentColor: "blue",
    grayColor: "auto",
  });
});

test("an accent swaps its classes, and the automatic gray follows it", () => {
  const panel = render([APP]);
  const theme = /** @type {HTMLElement} */ (panel.parentElement);
  stop = themePanel(panel, TABLES, "auto");
  choose(panel, "accentColor", "red");
  expect(theme.className).toBe(
    "reflex-ui-theme r-medium s-100 p-t a-red g-accent gr-mauve",
  );
  expect(checked(panel)).toMatchObject({
    accentColor: "red",
    grayColor: "auto",
  });
  expect(tip("grayColor", "auto")).toBe("Auto (Mauve)");
  // A gray of its own stays when the accent changes.
  choose(panel, "grayColor", "slate");
  choose(panel, "accentColor", "blue");
  expect(theme.className).toBe(
    "reflex-ui-theme r-medium s-100 p-t a-blue g-accent gr-slate",
  );
  // The automatic gray of the gray accent is gray, and every accent names a
  // gray of its own while the accent is gray, as in Radix Themes.
  choose(panel, "accentColor", "gray");
  expect([tip("accentColor", "red"), tip("accentColor", "gray")]).toEqual([
    "Red (Slate)",
    "Gray (Slate)",
  ]);
  // A swatch shows only a color: its tooltip's text names it too.
  expect([label("accentColor", "red"), label("accentColor", "gray")]).toEqual([
    "Red (Slate)",
    "Gray (Slate)",
  ]);
  choose(panel, "grayColor", "auto");
  expect(theme.className).toBe(
    "reflex-ui-theme r-medium s-100 p-t a-gray g-accent gr-gray",
  );
  expect([tip("accentColor", "red"), tip("grayColor", "auto")]).toEqual([
    "Red",
    "Auto (Gray)",
  ]);
  expect([label("accentColor", "red"), label("grayColor", "auto")]).toEqual([
    "Red",
    "Auto (Gray)",
  ]);
});

test("the radius, the scaling and the panel background swap their classes", () => {
  const panel = render([APP]);
  const theme = /** @type {HTMLElement} */ (panel.parentElement);
  stop = themePanel(panel, TABLES, "auto");
  choose(panel, "radius", "full");
  choose(panel, "scaling", "90%");
  choose(panel, "panelBackground", "solid");
  expect(theme.className).toBe(
    "reflex-ui-theme a-blue g-accent gr-slate r-full s-90 p-s",
  );
  // The classes of the panel's own theme are its own.
  expect(panel.className).toBe("reflex-ui-theme r-medium s-100");
});

test("a change that is no choice of a value is ignored", () => {
  const panel = render([APP]);
  stop = themePanel(panel, TABLES, "auto");
  const field = /** @type {HTMLInputElement} */ (
    document.getElementById("field")
  );
  themePanelEvent({ type: "change", currentTarget: panel, target: field });
  expect(checked(panel).accentColor).toBe("blue");
});

test("the appearance of a page it follows is the class of the root", () => {
  vi.useFakeTimers();
  const panel = render([APP]);
  stop = themePanel(panel, TABLES, "auto");
  choose(panel, "appearance", "dark");
  const root = document.documentElement;
  expect([root.className, root.style.colorScheme]).toEqual(["dark", "dark"]);
  // Transitions are off while it changes, and come back after.
  expect(document.head.querySelectorAll("style")).toHaveLength(1);
  vi.runAllTimers();
  expect(document.head.querySelectorAll("style")).toHaveLength(0);
  // The classes of Radix Themes' own examples, and none at all.
  root.className = "light-theme";
  choose(panel, "appearance", "light");
  expect(root.className).toBe("light-theme");
  root.className = "dark-theme dark";
  choose(panel, "appearance", "light");
  expect(root.className).toBe("light-theme light");
  root.className = "";
  choose(panel, "appearance", "dark");
  expect(root.className).toBe("dark");
});

test("the panel follows the appearance of the page as it changes", async () => {
  const panel = render([APP]);
  stop = themePanel(panel, TABLES, "auto");
  document.body.classList.add("dark-theme");
  await Promise.resolve();
  expect(checked(panel).appearance).toBe("dark");
  document.body.className = "";
  document.documentElement.className = "dark";
  await Promise.resolve();
  expect(checked(panel).appearance).toBe("dark");
});

test("a theme with an appearance of its own swaps it, and its element around", async () => {
  const panel = render([APP, "ap-dark"], "dark");
  const theme = /** @type {HTMLElement} */ (panel.parentElement);
  stop = themePanel(panel, TABLES, "auto");
  expect(checked(panel).appearance).toBe("dark");
  choose(panel, "appearance", "light");
  expect([
    theme.classList.contains("ap-light"),
    theme.classList.contains("ap-dark"),
  ]).toEqual([true, false]);
  expect(theme.parentElement?.className).toBe("light");
  expect(document.documentElement.className).toBe("light");
  // The page changing under it does not change what the theme shows.
  document.documentElement.className = "dark";
  await Promise.resolve();
  expect(checked(panel).appearance).toBe("light");
  // A nested theme shows the gray it inherits by its name.
  expect(themeCode({ ...readState(panel), ownAppearance: true })).toBe(
    'rx.ui.Theme(appearance="light", gray_color="slate")',
  );
  // An element around without the class is left alone.
  theme.parentElement?.classList.remove("light");
  choose(panel, "appearance", "dark");
  expect(theme.parentElement?.className).toBe("");
});

/**
 * Read the state of a panel back from its radio buttons.
 *
 * @param {HTMLElement} panel The panel.
 * @returns {import("$/reflex-ui/behaviors/theme-panel.js").PanelState} A state
 *   with the values it shows.
 */
function readState(panel) {
  return /** @type {any} */ ({
    theme: panel.parentElement,
    tables: TABLES,
    values: checked(panel),
    ownAppearance: false,
  });
}

test("T shows and hides the panel, and D turns its appearance over", () => {
  // UI SDK's shortcuts match the keys and call this; a key does nothing else.
  const panel = render([APP]);
  stop = themePanel(panel, TABLES, "auto");
  themePanelKey("t");
  expect(panel.hasAttribute("inert")).toBe(true);
  themePanelKey("t");
  expect(panel.hasAttribute("inert")).toBe(false);
  themePanelKey("d");
  expect([
    checked(panel).appearance,
    document.documentElement.className,
  ]).toEqual(["dark", "dark"]);
  themePanelKey("d");
  expect(document.documentElement.className).toBe("light");
  key("t");
  expect(panel.hasAttribute("inert")).toBe(false);
  // Nor once the panel is gone.
  stop?.();
  stop = undefined;
  themePanelKey("t");
  expect(panel.hasAttribute("inert")).toBe(false);
});

test("the keys wait while a list that picks an item by its first letter has the focus", () => {
  const panel = render([APP]);
  stop = themePanel(panel, TABLES, "auto");
  expect(themePanelKeysWait()).toBe(false);
  const list = document.createElement("div");
  list.setAttribute("role", "listbox");
  list.tabIndex = 0;
  document.body.append(list);
  list.focus();
  expect(themePanelKeysWait()).toBe(true);
  list.remove();
  expect(themePanelKeysWait()).toBe(false);
});

test("the key on the panel shows and hides it", () => {
  const panel = render([APP]);
  stop = themePanel(panel, TABLES, "auto");
  press(
    panel,
    /** @type {Element} */ (
      panel.querySelector("[data-rx-theme-panel=toggle]")
    ),
  );
  expect(panel.hasAttribute("inert")).toBe(true);
  // A press anywhere else does nothing.
  press(panel, /** @type {Element} */ (panel.querySelector("label")));
  expect(panel.hasAttribute("inert")).toBe(true);
});

test("the copy button copies the theme as code, and says so for two seconds", async () => {
  vi.useFakeTimers();
  const writeText = vi.fn(() => Promise.resolve());
  vi.stubGlobal("navigator", { clipboard: { writeText } });
  const panel = render([APP]);
  stop = themePanel(panel, TABLES, "auto");
  const button = /** @type {HTMLElement} */ (
    panel.querySelector("[data-rx-theme-panel=copy]")
  );
  press(panel, button);
  expect(writeText).toHaveBeenLastCalledWith("rx.ui.Theme()");
  await Promise.resolve();
  expect(button.textContent).toBe("Copied");
  vi.advanceTimersByTime(2000);
  expect(button.textContent).toBe("Copy Theme");
  // What differs from the defaults, in the order of Radix Themes; the
  // appearance of a page the theme follows is no option of the theme.
  choose(panel, "accentColor", "red");
  choose(panel, "radius", "full");
  choose(panel, "appearance", "dark");
  press(panel, button);
  expect(writeText).toHaveBeenLastCalledWith(
    'rx.ui.Theme(accent_color="red", radius="full")',
  );
  // A second press while it says so keeps the label it had.
  await Promise.resolve();
  press(panel, button);
  await Promise.resolve();
  vi.advanceTimersByTime(2000);
  expect(button.textContent).toBe("Copy Theme");
  // A page that may not write to the clipboard says nothing.
  writeText.mockImplementationOnce(() => Promise.reject(new Error("denied")));
  press(panel, button);
  await Promise.resolve();
  await Promise.resolve();
  expect(button.textContent).toBe("Copy Theme");
  vi.unstubAllGlobals();
});

test("a tooltip that is not there, or has no paragraph, is no trouble", () => {
  const panel = render([APP]);
  document.getElementById("tip-grayColor-auto")?.remove();
  const gray = /** @type {HTMLElement} */ (
    document.getElementById("tip-accentColor-gray")
  );
  gray.innerHTML = "Gray";
  stop = themePanel(panel, TABLES, "auto");
  choose(panel, "grayColor", "slate");
  choose(panel, "accentColor", "gray");
  expect(gray.textContent).toBe("Gray (Slate)");
});

test("a theme inside one with an appearance of its own shows and changes that one", async () => {
  vi.useFakeTimers();
  const panel = render([APP, "ap-dark", "a-red g-accent"]);
  const theme = /** @type {HTMLElement} */ (panel.parentElement);
  stop = themePanel(panel, TABLES, "auto");
  expect(checked(panel).appearance).toBe("dark");
  // A choice overrides the appearance on the theme the panel edits, not on
  // the page.
  choose(panel, "appearance", "light");
  expect([theme.className, document.documentElement.className]).toEqual([
    "reflex-ui-theme a-red g-accent ap-light",
    "light",
  ]);
  // The page changing under it does not change what the theme shows.
  document.documentElement.className = "dark";
  await Promise.resolve();
  expect(checked(panel).appearance).toBe("light");
});

test("two panels on a page keep their choices apart", () => {
  const markup = (/** @type {string} */ id) =>
    `<div class="reflex-ui-theme ${APP}"><div id="${id}">${controls()}</div></div>`;
  document.body.innerHTML = markup("one") + markup("two");
  const [one, two] = ["one", "two"].map(
    (id) => /** @type {HTMLElement} */ (document.getElementById(id)),
  );
  const stops = [one, two].map((panel) => themePanel(panel, TABLES, "auto"));
  choose(one, "accentColor", "red");
  expect([checked(one).accentColor, checked(two).accentColor]).toEqual([
    "red",
    "blue",
  ]);
  // Each panel's radio buttons are a group of their own.
  const names = (/** @type {HTMLElement} */ panel) =>
    new Set(
      [...panel.querySelectorAll("input[type=radio]")].map(
        (input) => /** @type {HTMLInputElement} */ (input).name,
      ),
    );
  expect([...names(one)].filter((name) => names(two).has(name))).toEqual([]);
  for (const stopPanel of stops) stopPanel?.();
});
