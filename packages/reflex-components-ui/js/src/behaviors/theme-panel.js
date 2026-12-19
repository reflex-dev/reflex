// The theme panel: radio buttons that change the theme element around the
// panel while the page runs, the key that shows and hides it, and the button
// that copies the theme as code.
//
// A theme element carries the class names of one StyleX theme for each
// option. The panel is handed those of every value of every option, and
// swaps the ones of an option on the element: nothing is rendered again, and
// every token resolves as it does for a theme compiled with that value.

/**
 * The class names of every value of every option, as the page joined them.
 *
 * @typedef {object} ThemeTables
 * @property {Record<string, string>} accentColor The classes of each accent.
 * @property {Record<string, string>} grayColor The classes of each gray.
 * @property {Record<string, string>} radius The classes of each radius.
 * @property {Record<string, string>} scaling The classes of each scaling.
 * @property {Record<string, string>} panelBackground The classes of each
 *   panel background.
 * @property {Record<string, string>} appearance The classes a theme element
 *   with an appearance of its own has for each one.
 * @property {Record<string, string>} matching The gray that matches each
 *   accent.
 * @property {Record<string, string>} defaults The value of each option that
 *   the copied code leaves out.
 */

/**
 * What a panel knows: the element it changes and the value of each option.
 *
 * @typedef {object} PanelState
 * @property {HTMLElement} theme The theme element around the panel.
 * @property {ThemeTables} tables The class names of every value.
 * @property {Record<string, string>} values The value of each option, the
 *   appearance resolved to light or dark.
 * @property {boolean} ownAppearance Whether the theme element, or a theme
 *   around it, has an appearance of its own, rather than the one of the page.
 */

// The options a radio button of the panel is for, in its
// `data-rx-theme-option`, in the order the copied code lists them.
const OPTIONS = /** @type {const} */ ([
  "appearance",
  "accentColor",
  "grayColor",
  "panelBackground",
  "radius",
  "scaling",
]);

// The name of each option in the code of an `rx.ui.Theme`.
const NAMES = /** @type {Record<string, string>} */ ({
  appearance: "appearance",
  accentColor: "accent_color",
  grayColor: "gray_color",
  panelBackground: "panel_background",
  radius: "radius",
  scaling: "scaling",
});

// What has the focus when a key picks an item by its first letter rather than
// being a command of the panel. UI SDK's shortcuts already leave the keys of a
// text field alone.
const TYPEAHEAD = `[role="combobox"], [role="listbox"], [role="menu"]`;

// The panels followed, whose keys UI SDK's shortcuts press.
/** @type {Set<HTMLElement>} */
const followed = new Set();

// How long the copy button says the theme was copied, in milliseconds.
const COPIED_FOR = 2000;

/** @type {WeakMap<HTMLElement, PanelState>} */
const states = new WeakMap();

// How many panels have been followed, which numbers their radio groups.
let panels = 0;

// The label of each copy button, while it says the theme was copied.
/** @type {WeakMap<HTMLElement, string | null>} */
const labels = new WeakMap();

/**
 * Split class names into their tokens.
 *
 * @param {string | undefined} classes The class names.
 * @returns {string[]} The tokens.
 */
function tokens(classes) {
  return classes ? classes.split(" ").filter(Boolean) : [];
}

/**
 * Find the value of an option an element carries the classes of.
 *
 * @param {Element} element The theme element.
 * @param {Record<string, string>} table The classes of each value.
 * @returns {string | undefined} The value, or undefined when the element
 *   carries none of them.
 */
function carried(element, table) {
  for (const value in table) {
    const names = tokens(table[value]);
    if (
      names.length &&
      names.every((name) => element.classList.contains(name))
    ) {
      return value;
    }
  }
  return undefined;
}

/**
 * Find the value of an option on a theme element or the ones around it.
 *
 * @param {HTMLElement} theme The theme element.
 * @param {Record<string, string>} table The classes of each value.
 * @returns {string | undefined} The value of the nearest one that sets it.
 */
function inherited(theme, table) {
  /** @type {Element | null | undefined} */
  let element = theme;
  while (element) {
    const value = carried(element, table);
    if (value !== undefined) return value;
    element = element.parentElement?.closest(".reflex-ui-theme");
  }
  return undefined;
}

/**
 * Give an element the classes of one value of an option, and none of the others.
 *
 * @param {Element} element The theme element.
 * @param {Record<string, string>} table The classes of each value.
 * @param {string} value The value.
 */
function swap(element, table, value) {
  for (const other in table) element.classList.remove(...tokens(table[other]));
  element.classList.add(...tokens(table[value]));
}

/**
 * Read the appearance of the page, as Radix Themes does.
 *
 * @returns {"light" | "dark"} Dark when the root or the body says so.
 */
function pageAppearance() {
  const dark = [document.documentElement, document.body].some(
    (element) =>
      element.classList.contains("dark") ||
      element.classList.contains("dark-theme"),
  );
  return dark ? "dark" : "light";
}

/**
 * Turn the transitions of the page off while an appearance is applied.
 *
 * @returns {() => void} What turns them on again.
 */
function stillTransitions() {
  const style = document.createElement("style");
  style.textContent =
    "*,*::before,*::after{-webkit-transition:none!important;transition:none!important}";
  document.head.appendChild(style);
  return () => {
    // The page is styled without transitions before they come back.
    getComputedStyle(document.body);
    setTimeout(() => style.remove(), 1);
  };
}

/**
 * Give the root element the class of an appearance, as Radix Themes does.
 *
 * @param {"light" | "dark"} appearance The appearance.
 */
function setPageAppearance(appearance) {
  const root = document.documentElement;
  const has = (/** @type {string} */ name) => root.classList.contains(name);
  const themed = has("light-theme") || has("dark-theme");
  const plain = has("light") || has("dark");
  if (themed) {
    root.classList.remove("light-theme", "dark-theme");
    root.classList.add(`${appearance}-theme`);
  }
  if (plain || !themed) {
    root.classList.remove("light", "dark");
    root.classList.add(appearance);
  }
  root.style.colorScheme = appearance;
}

/**
 * Capitalize a word, as the panel names a value.
 *
 * @param {string} word The word.
 * @returns {string} The word with its first letter in upper case.
 */
function upperFirst(word) {
  return word.charAt(0).toUpperCase() + word.slice(1);
}

/**
 * Name a swatch, and set the text of the tooltip that describes it.
 *
 * A swatch shows only a color: its name is its tooltip's text.
 *
 * @param {Element | null} element The radio button of the swatch.
 * @param {string} text The text.
 */
function describe(element, text) {
  if (element && element.getAttribute("aria-label") !== text)
    element.setAttribute("aria-label", text);
  const id = element?.getAttribute("aria-describedby");
  const tooltip = id ? document.getElementById(id) : null;
  const shown = tooltip?.querySelector("p") ?? tooltip;
  if (shown && shown.textContent !== text) shown.textContent = text;
}

/**
 * Show the values of a panel's state on its radio buttons and swatches.
 *
 * @param {HTMLElement} panel The panel.
 * @param {PanelState} state Its state.
 */
function show(panel, state) {
  const { values, tables } = state;
  for (const input of panel.querySelectorAll("input[type=radio]")) {
    const radio = /** @type {HTMLInputElement} */ (input);
    radio.checked = values[radio.dataset.rxThemeOption ?? ""] === radio.value;
  }
  // The automatic gray is the one that matches the accent.
  const matching = tables.matching[values.accentColor] ?? "gray";
  const auto = panel.querySelector(
    'input[data-rx-theme-option="grayColor"][value="auto"]',
  );
  const swatch = auto?.closest("label");
  if (swatch) swatch.style.backgroundColor = `var(--${matching}-9)`;
  describe(auto, `Auto (${upperFirst(matching)})`);
  // As in Radix Themes, every accent names the gray while the accent is gray.
  const gray = values.grayColor === "auto" ? matching : values.grayColor;
  const suffix =
    values.accentColor === "gray" && gray !== "gray"
      ? ` (${upperFirst(gray)})`
      : "";
  for (const accent of panel.querySelectorAll(
    'input[data-rx-theme-option="accentColor"]',
  )) {
    describe(
      accent,
      `${upperFirst(/** @type {HTMLInputElement} */ (accent).value)}${suffix}`,
    );
  }
}

/**
 * Read the theme around a panel.
 *
 * @param {HTMLElement} theme The theme element.
 * @param {ThemeTables} tables The class names of every value.
 * @param {string} appGray The gray of the theme of the app, "auto" among them.
 * @returns {PanelState} What the panel shows.
 */
function read(theme, tables, appGray) {
  /** @type {Record<string, string>} */
  const values = {};
  for (const option of OPTIONS.slice(1)) {
    values[option] =
      inherited(theme, tables[option]) ?? tables.defaults[option];
  }
  // As in Radix Themes, a theme inside another one shows the gray it resolves
  // to, which it inherits. The theme of the app says whether its gray is the
  // automatic one: its element carries the gray that gray resolves to.
  const root = !theme.parentElement?.closest(".reflex-ui-theme");
  if (root && appGray === "auto") values.grayColor = "auto";
  // A theme inside one with an appearance of its own follows that one, not
  // the page, so a choice overrides it on the theme the panel edits.
  const own = inherited(theme, tables.appearance);
  values.appearance = own ?? pageAppearance();
  return { theme, tables, values, ownAppearance: own !== undefined };
}

/**
 * Apply the value of one option to the theme element of a panel.
 *
 * @param {PanelState} state The state of the panel.
 * @param {string} option The option.
 * @param {string} value Its new value.
 */
function apply(state, option, value) {
  const { theme, tables, values } = state;
  values[option] = value;
  if (option === "appearance") {
    const appearance = /** @type {"light" | "dark"} */ (value);
    const restore = stillTransitions();
    if (state.ownAppearance) {
      swap(theme, tables.appearance, appearance);
      // The element around it carries the class the components of Radix
      // Themes and Tailwind select on.
      const around = theme.parentElement;
      if (
        around?.classList.contains("light") ||
        around?.classList.contains("dark")
      ) {
        around.classList.replace(
          around.classList.contains("light") ? "light" : "dark",
          appearance,
        );
      }
    } else {
      setPageAppearance(appearance);
    }
    restore();
    return;
  }
  if (option === "accentColor" || option === "grayColor") {
    swap(theme, tables.accentColor, values.accentColor);
    const gray =
      values.grayColor === "auto"
        ? tables.matching[values.accentColor]
        : values.grayColor;
    swap(theme, tables.grayColor, gray);
    return;
  }
  swap(
    theme,
    tables[/** @type {"radius" | "scaling" | "panelBackground"} */ (option)],
    value,
  );
}

/**
 * Show or hide a panel.
 *
 * @param {HTMLElement} panel The panel: hidden while it is inert.
 */
function toggle(panel) {
  panel.toggleAttribute("inert");
}

/**
 * Write the code of the theme a panel shows.
 *
 * @param {PanelState} state The state of the panel.
 * @returns {string} The `rx.ui.Theme(...)` that gives the same theme.
 */
export function themeCode(state) {
  const { values, tables } = state;
  const options = OPTIONS.filter(
    (option) =>
      values[option] !== tables.defaults[option] &&
      // An appearance the page follows is no option of the theme.
      (option !== "appearance" || state.ownAppearance),
  ).map((option) => `${NAMES[option]}="${values[option]}"`);
  return `rx.ui.Theme(${options.join(", ")})`;
}

/**
 * Copy the theme of a panel as code, and say so on the button for a while.
 *
 * @param {PanelState} state The state of the panel.
 * @param {HTMLElement} button The copy button.
 */
function copy(state, button) {
  navigator.clipboard.writeText(themeCode(state)).then(
    () => {
      if (!labels.has(button)) labels.set(button, button.textContent);
      button.textContent = "Copied";
      setTimeout(() => {
        if (!labels.has(button)) return;
        button.textContent = labels.get(button) ?? "";
        labels.delete(button);
      }, COPIED_FOR);
    },
    // A page that may not write to the clipboard says nothing.
    () => {},
  );
}

/**
 * Follow the theme around a panel: the `ref` of the panel.
 *
 * Reads the theme element the panel changes and shows its values, then hears
 * `T`, which shows and hides the panel, and `D`, which turns its appearance
 * over, wherever the focus is but in something that takes text.
 *
 * @param {HTMLElement | null} panel The panel, or null when it leaves.
 * @param {ThemeTables} tables The class names of every value of every option.
 * @param {string} appGray The gray of the theme of the app, "auto" among them.
 * @returns {(() => void) | undefined} What stops following it.
 */
export function themePanel(panel, tables, appGray) {
  if (!panel) return undefined;
  const theme = /** @type {HTMLElement | null} */ (
    panel.parentElement?.closest(".reflex-ui-theme")
  );
  if (!theme) return undefined;
  // The server names every panel's radio buttons after their option, so two
  // panels on a page would share their groups: each gets groups of its own.
  panels += 1;
  for (const input of panel.querySelectorAll("input[type=radio]")) {
    const radio = /** @type {HTMLInputElement} */ (input);
    radio.name = `rx-theme-panel-${panels}-${radio.dataset.rxThemeOption}`;
  }
  const state = read(theme, tables, appGray);
  states.set(panel, state);
  show(panel, state);
  followed.add(panel);
  // The appearance of the page changes under a panel that follows it.
  const observer = new MutationObserver(() => {
    if (state.ownAppearance) return;
    state.values.appearance = pageAppearance();
    show(panel, state);
  });
  for (const element of [document.documentElement, document.body]) {
    observer.observe(element, { attributes: true, attributeFilter: ["class"] });
  }
  return () => {
    followed.delete(panel);
    observer.disconnect();
    states.delete(panel);
  };
}

/**
 * Handle a choice on a panel: its `onChange` and `onClick`.
 *
 * A radio button applies its value; the key on the panel shows and hides
 * it, and the copy button copies the theme.
 *
 * @param {{ type: string, currentTarget: EventTarget | null, target: EventTarget | null }} event
 *   The event, from anywhere in the panel.
 */
export function themePanelEvent(event) {
  const panel = /** @type {HTMLElement} */ (event.currentTarget);
  const state = states.get(panel);
  const target = /** @type {HTMLElement} */ (event.target);
  if (event.type === "change") {
    const input = /** @type {HTMLInputElement} */ (target);
    if (!state || input.type !== "radio") return;
    apply(state, input.dataset.rxThemeOption ?? "", input.value);
    show(panel, state);
    return;
  }
  const command = target.closest("[data-rx-theme-panel]");
  const action = command?.getAttribute("data-rx-theme-panel");
  if (action === "toggle") toggle(panel);
  if (action === "copy" && state)
    copy(state, /** @type {HTMLElement} */ (command));
}

/**
 * Press a key of the panels: T shows and hides them, D turns their
 * appearance over.
 *
 * UI SDK's shortcuts call this: they match the key without modifiers, in
 * either case, leave it to a text field and pause it under a modal.
 *
 * @param {string} key The key, `t` or `d`.
 */
export function themePanelKey(key) {
  for (const panel of followed) {
    const state = states.get(panel);
    if (key === "t") toggle(panel);
    if (key === "d" && state) {
      apply(
        state,
        "appearance",
        state.values.appearance === "light" ? "dark" : "light",
      );
      show(panel, state);
    }
  }
}

/**
 * Whether the keys of the panels wait, while the focus is in a list that
 * picks an item by its first letter.
 *
 * @returns {boolean} Whether they wait.
 */
export function themePanelKeysWait() {
  return document.activeElement?.closest(TYPEAHEAD) != null;
}
