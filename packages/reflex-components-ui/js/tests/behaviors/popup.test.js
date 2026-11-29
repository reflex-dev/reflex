// What a popup says on the element that opens it, and where it goes in a
// browser that does not place it.
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { installPopover } from "./popover.js";

/**
 * Build a button and the popup it opens.
 *
 * @param {string} [id] The id of the popup.
 * @returns {{ trigger: HTMLElement, popup: HTMLElement }} The two.
 */
function build(id = "list") {
  document.body.innerHTML = `<button popovertarget="${id}"></button><div popover id="${id}"></div>`;
  return {
    trigger: /** @type {HTMLElement} */ (document.querySelector("button")),
    popup: /** @type {HTMLElement} */ (document.querySelector("[popover]")),
  };
}

/**
 * Send a popup the toggle the browser sends.
 *
 * @template T
 * @param {(event: { currentTarget: HTMLElement, newState?: string }) => T} popupToggle The script.
 * @param {HTMLElement} popup The popup.
 * @param {string} newState What it is now, or is about to be.
 * @returns {T} What the script answers.
 */
function toggle(popupToggle, popup, newState) {
  return popupToggle({ currentTarget: popup, newState });
}

/**
 * Read what a trigger says of its popup.
 *
 * @param {HTMLElement} trigger The trigger.
 * @returns {(string | null)[]} Its `aria-expanded` and its `data-state`.
 */
function said(trigger) {
  return [
    trigger.getAttribute("aria-expanded"),
    trigger.getAttribute("data-state"),
  ];
}

beforeEach(() => {
  vi.resetModules();
  // The frame a popup is first drawn in comes at once.
  vi.stubGlobal("requestAnimationFrame", (/** @type {() => void} */ frame) =>
    frame(),
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
});

test("the trigger says whether its popup is open, and the browser places it", async () => {
  vi.stubGlobal("CSS", {
    supports: (/** @type {string} */ rule) => rule === "position-area: bottom",
  });
  const { popupToggle } = await import("$/reflex-ui/behaviors/popup.js");
  const { trigger, popup } = build();

  expect(toggle(popupToggle, popup, "open")).toBe(true);
  expect(said(trigger)).toEqual(["true", "open"]);
  expect(toggle(popupToggle, popup, "closed")).toBe(false);
  expect(said(trigger)).toEqual(["false", "closed"]);
  await new Promise((resolve) => setTimeout(resolve, 0));
  expect(popup.getAttribute("style")).toBe(null);
});

/**
 * Lay a popup out as a browser does: where it is told, moved by what its
 * script found it off whole pixels.
 *
 * @param {HTMLElement} popup The popover.
 * @param {{ x: number, y: number }} laid Where it is laid out, unmoved.
 * @param {{ drawn?: { x: number, y: number }, turned?: boolean }} [how]
 *   How far its transform draws it from there, and whether the browser
 *   turned it over, its margins with it.
 * @returns {void}
 */
function layOut(popup, laid, { drawn = { x: 0, y: 0 }, turned = false } = {}) {
  const moved = (/** @type {string} */ axis) =>
    (Number.parseFloat(
      popup.style.getPropertyValue(`--rx-popup-snap-${axis}`),
    ) || 0) * (turned ? -1 : 1);
  popup.getBoundingClientRect = () =>
    /** @type {DOMRect} */ ({
      x: laid.x + moved("x") + drawn.x,
      y: laid.y + moved("y") + drawn.y,
    });
}

test("a popup that opens is laid out on whole pixels before it is drawn", async () => {
  vi.stubGlobal("CSS", { supports: () => true });
  const { popupBeforeToggle } = await import("$/reflex-ui/behaviors/popup.js");
  const { popup } = build();

  layOut(popup, { x: 34.640625, y: 52 });
  toggle(popupBeforeToggle, popup, "open");
  expect(popup.getAttribute("style")).toBe("--rx-popup-snap-x: 0.359375px;");

  // What it was moved by before is forgotten when it opens again.
  layOut(popup, { x: 60.3125, y: 51.75 });
  toggle(popupBeforeToggle, popup, "open");
  expect(popup.getAttribute("style")).toBe(
    "--rx-popup-snap-x: -0.3125px; --rx-popup-snap-y: 0.25px;",
  );

  // A popup on whole pixels is left where it is, and one that closes too.
  layOut(popup, { x: 40, y: 50 });
  toggle(popupBeforeToggle, popup, "open");
  expect(popup.getAttribute("style")).toBe("");
  layOut(popup, { x: 40.5, y: 50 });
  toggle(popupBeforeToggle, popup, "closed");
  expect(popup.getAttribute("style")).toBe("");
});

test("a popup is laid out on whole pixels whatever it comes in with", async () => {
  vi.stubGlobal("CSS", { supports: () => true });
  const { popupBeforeToggle } = await import("$/reflex-ui/behaviors/popup.js");
  const { popup } = build();
  // Halfway in: half its size about a point inside it, and four pixels up.
  popup.style.transform = "matrix(0.5, 0, 0, 0.5, 0, -4)";
  popup.style.transformOrigin = "10px 20px";
  layOut(popup, { x: 35.25, y: 44.5 }, { drawn: { x: 5, y: 6 } });

  toggle(popupBeforeToggle, popup, "open");
  expect([
    popup.style.getPropertyValue("--rx-popup-snap-x"),
    popup.style.getPropertyValue("--rx-popup-snap-y"),
  ]).toEqual(["-0.25px", "0.5px"]);
});

test("a popup the browser turned over is moved the other way", async () => {
  vi.stubGlobal("CSS", { supports: () => true });
  const { popupBeforeToggle } = await import("$/reflex-ui/behaviors/popup.js");
  const { popup } = build();
  layOut(popup, { x: 34.640625, y: 52.25 }, { turned: true });

  toggle(popupBeforeToggle, popup, "open");
  expect(popup.getAttribute("style")).toBe(
    "--rx-popup-snap-x: -0.359375px; --rx-popup-snap-y: 0.25px;",
  );
});

test("a screen with more pixels has the popup on its pixels", async () => {
  vi.stubGlobal("CSS", { supports: () => true });
  vi.stubGlobal("devicePixelRatio", 2);
  const { popupBeforeToggle } = await import("$/reflex-ui/behaviors/popup.js");
  const { popup } = build();
  layOut(popup, { x: 10.3, y: 20.5 });

  toggle(popupBeforeToggle, popup, "open");
  expect(popup.getAttribute("style")).toBe("--rx-popup-snap-x: 0.203125px;");
});

test("a browser that does not place popups moves none before it is drawn", async () => {
  const { popupBeforeToggle } = await import("$/reflex-ui/behaviors/popup.js");
  const { popup } = build();
  layOut(popup, { x: 34.640625, y: 52 });

  toggle(popupBeforeToggle, popup, "open");
  expect(popup.getAttribute("style")).toBe(null);
});

test("a popup nothing opens is followed without a trigger", async () => {
  const { popupToggle, opener } = await import(
    "$/reflex-ui/behaviors/popup.js"
  );
  document.body.innerHTML = `<div popover id="alone"></div><div popover></div>`;
  const [alone, unnamed] = /** @type {HTMLElement[]} */ ([
    ...document.querySelectorAll("[popover]"),
  ]);

  expect(opener(alone)).toBe(null);
  expect(opener(unnamed)).toBe(null);
  expect(toggle(popupToggle, alone, "open")).toBe(true);
});

test("the popups a loop renders with one id are told apart", async () => {
  const { opener, pair } = await import("$/reflex-ui/behaviors/popup.js");
  document.body.innerHTML = [1, 2]
    .map(
      () =>
        `<span><button popovertarget="rx-list"></button><div popover id="rx-list"><button popovertarget="rx-list" popovertargetaction="hide"></button></div></span>`,
    )
    .join("");
  const spans = [...document.querySelectorAll("span")];
  for (const span of spans) {
    pair(
      /** @type {Element} */ (span.querySelector("[popover]")),
      span.querySelector("button"),
    );
  }
  // A second sync of the first changes nothing.
  pair(
    /** @type {Element} */ (spans[0].querySelector("[popover]")),
    spans[0].querySelector("button"),
  );
  pair(/** @type {Element} */ (spans[1].querySelector("[popover]")), null);

  expect(
    spans.map((span) => [
      span.querySelector("[popover]")?.id,
      span.querySelector("button")?.getAttribute("popovertarget"),
      span.querySelector("button")?.getAttribute("aria-controls"),
    ]),
  ).toEqual([
    ["rx-list-1", "rx-list-1", "rx-list-1"],
    ["rx-list-2", "rx-list-2", "rx-list-2"],
  ]);
  expect(
    opener(/** @type {Element} */ (spans[1].querySelector("[popover]"))),
  ).toBe(spans[1].querySelector("button"));
});

test("a browser without anchor positioning has the popup placed by a script", async () => {
  installPopover();
  const { popupPlace } = await import("$/reflex-ui/behaviors/popup.js");
  const { trigger, popup } = build();
  vi.stubGlobal("innerWidth", 800);
  vi.stubGlobal("innerHeight", 600);
  trigger.getBoundingClientRect = () =>
    /** @type {DOMRect} */ ({ left: 40, top: 100, bottom: 132, width: 120 });
  Object.defineProperty(popup, "offsetHeight", { value: 200 });
  Object.defineProperty(popup, "offsetWidth", { value: 160 });
  popup.style.marginTop = "4px";

  popup.showPopover();
  popupPlace(popup);
  await vi.waitFor(() => expect(popup.style.top).toBe("132px"));
  expect(popup.getAttribute("style")).toBe(
    "margin-top: 4px; position: fixed; inset: auto; min-width: 120px; max-height: 454px; left: 40px; top: 132px;",
  );
});

/**
 * Build a popover with a control and a button that closes it, after the
 * button that opens it.
 *
 * @param {string} [attributes] The attributes of the popover.
 * @returns {Promise<{ api: typeof import("$/reflex-ui/behaviors/popup.js"), trigger: HTMLElement, popup: HTMLElement, seen: string[], on: Record<string, (open?: boolean) => void> }>}
 *   The script, the two elements, and handlers that keep what they are
 *   called with.
 */
async function popover(attributes = "") {
  installPopover();
  const api = await import("$/reflex-ui/behaviors/popup.js");
  document.body.innerHTML = `
    <button id="open" popovertarget="rx-panel"></button>
    <div popover id="rx-panel" tabindex="-1" ${attributes}>
      <input id="field" />
      <button id="close" popovertarget="rx-panel" popovertargetaction="hide"><span id="close-text">Close</span></button>
    </div>
    <button id="beside"></button>`;
  const popup = /** @type {HTMLElement} */ (
    document.querySelector("[popover]")
  );
  /** @type {string[]} */
  const seen = [];
  const on = Object.fromEntries(
    [
      "open",
      "openAutoFocus",
      "closeAutoFocus",
      "escape",
      "outside",
      "focusOutside",
      "interact",
    ].map((name) => [
      name,
      (/** @type {boolean | undefined} */ open) =>
        seen.push(open === undefined ? name : `${name}:${open}`),
    ]),
  );
  for (const type of ["beforetoggle", "toggle"])
    popup.addEventListener(type, (event) =>
      api.popupEvent(
        /** @type {{ type: string, target: EventTarget | null, currentTarget: HTMLElement }} */ (
          /** @type {unknown} */ (event)
        ),
        on,
      ),
    );
  return {
    api,
    trigger: /** @type {HTMLElement} */ (document.getElementById("open")),
    popup,
    seen,
    on,
  };
}

/**
 * Send a popover something that happens inside it.
 *
 * @param {typeof import("$/reflex-ui/behaviors/popup.js")} api The script.
 * @param {HTMLElement} popup The popover.
 * @param {string} type The type of the event.
 * @param {{ target?: string, key?: string, to?: string }} [details] The id
 *   of the element it happens on, the key, and where the focus goes.
 * @returns {void}
 */
function inside(api, popup, type, { target, key, to } = {}) {
  api.popupEvent({
    type,
    target: target ? document.getElementById(target) : popup,
    currentTarget: popup,
    key,
    relatedTarget: to ? document.getElementById(to) : null,
  });
}

test("a popover takes the focus when it opens, and says what closed it", async () => {
  const { api, popup, trigger, seen } = await popover();
  api.popupSync(popup);
  api.popupSync(null);
  expect([popup.id, trigger.getAttribute("popovertarget")]).toEqual([
    "rx-panel-1",
    "rx-panel-1",
  ]);
  expect(document.getElementById("close")?.getAttribute("popovertarget")).toBe(
    "rx-panel-1",
  );

  popup.showPopover();
  expect(document.activeElement).toBe(popup);
  expect(said(trigger)).toEqual(["true", "open"]);
  inside(api, popup, "keydown", { target: "field", key: "a" });
  inside(api, popup, "keydown", { target: "field", key: "Escape" });
  popup.hidePopover();

  popup.showPopover();
  inside(api, popup, "click", { target: "field" });
  inside(api, popup, "click", { target: "close-text" });
  popup.hidePopover();

  popup.showPopover();
  popup.hidePopover();

  expect(seen).toEqual([
    "open:true",
    "openAutoFocus",
    "escape",
    "open:false",
    "closeAutoFocus",
    "open:true",
    "openAutoFocus",
    "open:false",
    "closeAutoFocus",
    "open:true",
    "openAutoFocus",
    "outside",
    "interact",
    "open:false",
    "closeAutoFocus",
  ]);
});

test("Escape closes a popover as Escape wherever the focus is", async () => {
  const { api, popup, seen } = await popover();
  api.popupSync(popup);
  popup.showPopover();
  // The focus is not in the popover yet: the browser closes it on the
  // Escape all the same, in the task of the key.
  document.body.dispatchEvent(
    new KeyboardEvent("keydown", { key: "Escape", bubbles: true }),
  );
  popup.hidePopover();
  // What closes it in a later task is not the key.
  popup.showPopover();
  await new Promise((resolve) => setTimeout(resolve));
  popup.hidePopover();
  expect(seen).toEqual([
    "open:true",
    "openAutoFocus",
    "escape",
    "open:false",
    "closeAutoFocus",
    "open:true",
    "openAutoFocus",
    "outside",
    "interact",
    "open:false",
    "closeAutoFocus",
  ]);
});

test("a popover closes when the focus leaves it for the page", async () => {
  const { api, popup, seen } = await popover();
  popup.showPopover();
  inside(api, popup, "blur", { target: "field", to: "close" });
  inside(api, popup, "blur", { target: "field", to: "open" });
  inside(api, popup, "blur", { target: "field" });
  expect(popup.matches(":popover-open")).toBe(true);
  // A press outside is left to the browser.
  const beside = /** @type {HTMLElement} */ (document.getElementById("beside"));
  const matches = beside.matches.bind(beside);
  beside.matches = (selector) => selector === ":active" || matches(selector);
  inside(api, popup, "blur", { target: "field", to: "beside" });
  expect(popup.matches(":popover-open")).toBe(true);
  beside.matches = matches;
  inside(api, popup, "blur", { target: "field", to: "beside" });
  expect(popup.matches(":popover-open")).toBe(false);
  expect(seen).toEqual([
    "open:true",
    "openAutoFocus",
    "focusOutside",
    "interact",
    "open:false",
    "closeAutoFocus",
  ]);
});

test("a popover bound to state shows its state, and one that starts open opens once", async () => {
  const { api, popup, seen } = await popover('data-default-open="true"');
  api.popupSync(popup);
  expect(popup.matches(":popover-open")).toBe(true);
  expect(popup.hasAttribute("data-default-open")).toBe(false);
  api.popupSync(popup, false);
  api.popupSync(popup, false);
  expect(popup.matches(":popover-open")).toBe(false);
  api.popupSync(popup);
  expect(popup.matches(":popover-open")).toBe(false);
  api.popupSync(popup, true);
  expect(popup.matches(":popover-open")).toBe(true);
  expect(seen).toEqual(["openAutoFocus", "closeAutoFocus", "openAutoFocus"]);
});

test("a popover without handlers, and the toggle of a popup inside it, change nothing", async () => {
  installPopover();
  const api = await import("$/reflex-ui/behaviors/popup.js");
  document.body.innerHTML = `<button id="open" popovertarget="mine"></button><div popover id="mine" tabindex="-1"><div popover id="inner"></div></div>`;
  const popup = /** @type {HTMLElement} */ (document.getElementById("mine"));
  api.popupSync(popup);
  expect(popup.id).toBe("mine");
  api.popupEvent({
    type: "beforetoggle",
    target: popup,
    currentTarget: popup,
    newState: "open",
  });
  popup.showPopover();
  api.popupEvent({
    type: "toggle",
    target: popup,
    currentTarget: popup,
    newState: "open",
  });
  expect(document.activeElement).toBe(popup);
  api.popupEvent({
    type: "toggle",
    target: document.getElementById("inner"),
    currentTarget: popup,
    newState: "closed",
  });
  expect(
    said(/** @type {HTMLElement} */ (document.getElementById("open"))),
  ).toEqual(["true", "open"]);
  api.popupEvent({
    type: "beforetoggle",
    target: popup,
    currentTarget: popup,
    newState: "closed",
  });
  api.popupEvent({ type: "click", target: null, currentTarget: popup });
});
