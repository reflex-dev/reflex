// A menu: the keys, the pointer and the choices of its items, its
// sub-menus, its checkbox items, and the context menu at the pointer.
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { installPopover } from "./popover.js";

/** @type {typeof import("$/reflex-ui/behaviors/menu.js")} */
let api;
/** @type {string[]} */
let seen;

const on = {
  open: (/** @type {boolean} */ open) => seen.push(`open:${open}`),
  escape: () => seen.push("escape"),
  outside: () => seen.push("outside"),
  focusOutside: () => seen.push("focus-outside"),
  interact: () => seen.push("interact"),
  closeAutoFocus: () => seen.push("close-focus"),
};

/**
 * Render a dropdown menu with a sub-menu, and a context menu.
 *
 * @returns {void}
 */
function render() {
  document.body.innerHTML = `
    <button id="trigger" popovertarget="opts">Options</button>
    <div id="opts" popover="auto" role="menu" tabindex="-1">
      <div>
        <div id="edit" role="menuitem" tabindex="-1">Edit</div>
        <div id="delete" role="menuitem" tabindex="-1" aria-disabled="true">Delete</div>
        <div id="archive" role="menuitem" tabindex="-1" data-text-value="Box">Archive</div>
        <div id="more" role="menuitem" tabindex="-1" data-rx-opens="sub">More</div>
        <div id="sub" popover="auto" role="menu" tabindex="-1">
          <div><div id="move" role="menuitem" tabindex="-1">Move</div><div id="copy" role="menuitem" tabindex="-1">Copy</div></div>
        </div>
        <div id="share" role="menuitem" tabindex="-1">Share</div>
      </div>
    </div>
    <div id="area" data-rx-opens="ctx">Area</div>
    <span id="point"></span>
    <div id="ctx" popover="auto" role="menu" tabindex="-1">
      <div><div id="check" role="menuitemcheckbox" aria-checked="false" tabindex="-1">Grid</div></div>
    </div>
    <button id="elsewhere"></button>`;
}

/**
 * Find an element of the page.
 *
 * @param {string} id Its id.
 * @returns {HTMLElement} The element.
 */
function $(id) {
  return /** @type {HTMLElement} */ (document.getElementById(id));
}

/**
 * Have the script of a menu hear its events, as React does.
 *
 * @param {string} id The id of the menu.
 * @param {typeof on | null} [handlers] What the menu does.
 * @returns {void}
 */
function listen(id, handlers = null) {
  const menu = $(id);
  for (const type of [
    "beforetoggle",
    "toggle",
    "keydown",
    "click",
    "pointermove",
    "pointerleave",
    "focusout",
  ]) {
    menu.addEventListener(type, (event) =>
      api.menuEvent(
        /** @type {any} */ ({
          type: type === "focusout" ? "blur" : type,
          target: event.target,
          currentTarget: menu,
          newState: /** @type {any} */ (event).newState,
          key: /** @type {any} */ (event).key,
          relatedTarget: /** @type {any} */ (event).relatedTarget,
          pointerType: /** @type {any} */ (event).pointerType,
          preventDefault: () => event.preventDefault(),
        }),
        handlers,
      ),
    );
  }
}

/**
 * Press a key on the element that has the focus.
 *
 * @param {string} key The key.
 * @returns {boolean} Whether the script took the key for itself.
 */
function press(key) {
  const event = new KeyboardEvent("keydown", {
    key,
    bubbles: true,
    cancelable: true,
  });
  /** @type {HTMLElement} */ (document.activeElement).dispatchEvent(event);
  return event.defaultPrevented;
}

/**
 * Move a mouse over an element.
 *
 * @param {string} id The id of the element.
 * @param {string} [type] The event.
 * @returns {void}
 */
function point(id, type = "pointermove") {
  const event = new Event(type, { bubbles: type === "pointermove" });
  Object.assign(event, { pointerType: "mouse" });
  $(id).dispatchEvent(event);
}

/**
 * Say which element has the focus.
 *
 * @returns {string} Its id.
 */
function focused() {
  return document.activeElement?.id ?? "";
}

beforeEach(async () => {
  vi.resetModules();
  vi.useFakeTimers();
  installPopover();
  api = await import("$/reflex-ui/behaviors/menu.js");
  seen = [];
  render();
  listen("opts", on);
  listen("sub");
  listen("ctx");
});

afterEach(() => {
  vi.useRealTimers();
});

test("a menu nothing opens by popovertarget is placed against the element before it", () => {
  api.menuSync($("opts"));
  api.menuSync($("sub"));
  api.menuSync($("sub"));
  api.menuSync($("ctx"));
  api.menuSync(null);
  expect([
    $("trigger").style.getPropertyValue("anchor-name"),
    $("opts").style.getPropertyValue("position-anchor"),
    $("more").style.getPropertyValue("anchor-name"),
    $("sub").style.getPropertyValue("position-anchor"),
    $("point").style.getPropertyValue("anchor-name"),
    $("ctx").style.getPropertyValue("position-anchor"),
  ]).toEqual([
    "",
    "",
    "--rx-menu-1",
    "--rx-menu-1",
    "--rx-menu-2",
    "--rx-menu-2",
  ]);
});

test("a press opens the menu on itself, and the keys of the trigger on its first item", () => {
  $("opts").showPopover();
  expect([focused(), $("trigger").getAttribute("aria-expanded")]).toEqual([
    "opts",
    "true",
  ]);
  $("opts").hidePopover();
  for (const key of ["Enter", " "]) {
    api.menuTrigger(
      /** @type {any} */ ({
        key,
        currentTarget: $("trigger"),
        preventDefault() {},
      }),
    );
    $("opts").showPopover();
    expect(focused()).toBe("edit");
    $("opts").hidePopover();
  }
  const click = vi.spyOn($("trigger"), "click");
  let prevented = false;
  api.menuTrigger(
    /** @type {any} */ ({
      key: "ArrowDown",
      currentTarget: $("trigger"),
      preventDefault: () => (prevented = true),
    }),
  );
  expect([click.mock.calls.length, prevented]).toEqual([1, true]);
  // A key that opens nothing forgets the one before.
  api.menuTrigger(
    /** @type {any} */ ({
      key: "Tab",
      currentTarget: $("trigger"),
      preventDefault() {},
    }),
  );
  $("opts").showPopover();
  expect(focused()).toBe("opts");
  api.menuTrigger(
    /** @type {any} */ ({
      key: "Enter",
      currentTarget: $("elsewhere"),
      preventDefault() {},
    }),
  );
});

test("the arrows, Home, End and typing move through the items past a disabled one, and Tab stays", () => {
  $("opts").showPopover();
  $("edit").focus();
  const moves = [
    ["ArrowDown", "archive"],
    ["ArrowDown", "more"],
    ["ArrowDown", "share"],
    ["ArrowDown", "share"],
    ["ArrowUp", "more"],
    ["Home", "edit"],
    ["ArrowUp", "edit"],
    ["End", "share"],
    ["m", "more"],
    ["b", "archive"],
  ];
  for (const [key, item] of moves) {
    // What was typed is forgotten after a second.
    vi.advanceTimersByTime(1000);
    expect(press(key)).toBe(true);
    expect(focused()).toBe(item);
  }
  expect(press("Tab")).toBe(true);
  expect(press("Shift")).toBe(false);
  $("opts").dataset.loop = "true";
  $("share").focus();
  press("ArrowDown");
  expect(focused()).toBe("edit");
});

test("a choice closes every menu, gives the focus back, and says so", () => {
  $("opts").showPopover();
  $("edit").focus();
  const chosen = vi.fn();
  $("edit").addEventListener("click", chosen);
  press("Enter");
  expect([
    chosen.mock.calls.length,
    $("opts").matches(":popover-open"),
    focused(),
  ]).toEqual([1, false, "trigger"]);
  expect(seen).toEqual(["open:true", "open:false", "close-focus"]);
  // A press on a disabled item, or beside the items, chooses nothing.
  $("opts").showPopover();
  $("delete").click();
  $("opts").click();
  expect($("opts").matches(":popover-open")).toBe(true);
});

test("Escape, the focus leaving and a press outside close the menu and say why", () => {
  $("opts").showPopover();
  $("edit").focus();
  press("Escape");
  $("opts").hidePopover();
  expect(focused()).toBe("trigger");
  $("opts").showPopover();
  $("edit").focus();
  $("elsewhere").focus();
  $("opts").showPopover();
  $("opts").hidePopover();
  expect(seen).toEqual([
    "open:true",
    "escape",
    "open:false",
    "close-focus",
    "open:true",
    "focus-outside",
    "interact",
    "open:false",
    "close-focus",
    "open:true",
    "outside",
    "interact",
    "open:false",
    "close-focus",
  ]);
});

test("the right arrow and Enter open a sub-menu on its first item, and the left arrow closes it", () => {
  $("opts").showPopover();
  $("more").focus();
  press("ArrowRight");
  expect([
    $("sub").matches(":popover-open"),
    focused(),
    $("more").getAttribute("aria-expanded"),
  ]).toEqual([true, "move", "true"]);
  press("ArrowDown");
  expect(focused()).toBe("copy");
  press("ArrowLeft");
  expect([$("sub").matches(":popover-open"), focused()]).toEqual([
    false,
    "more",
  ]);
  press("Enter");
  expect(focused()).toBe("move");
  // Escape is for the topmost menu.
  press("Escape");
  expect([$("sub").dataset.rxClosedBy, $("opts").dataset.rxClosedBy]).toEqual([
    "escape",
    undefined,
  ]);
  $("sub").hidePopover();
  expect(focused()).toBe("more");
  press("ArrowLeft");
  expect($("opts").matches(":popover-open")).toBe(true);
  // A key on an item with an open sub-menu goes to it.
  $("sub").showPopover();
  press(" ");
  expect(focused()).toBe("move");
  // A choice in a sub-menu closes both.
  press("Enter");
  expect([
    $("sub").matches(":popover-open"),
    $("opts").matches(":popover-open"),
    focused(),
  ]).toEqual([false, false, "trigger"]);
});

test("the pointer highlights an item and opens a sub-menu after a rest, and leaves it for another item", () => {
  $("opts").showPopover();
  point("edit");
  expect(focused()).toBe("edit");
  point("more");
  vi.advanceTimersByTime(99);
  expect($("sub").matches(":popover-open")).toBe(false);
  vi.advanceTimersByTime(1);
  expect([$("sub").matches(":popover-open"), focused()]).toEqual([
    true,
    "more",
  ]);
  point("move");
  expect(focused()).toBe("move");
  point("sub", "pointerleave");
  expect(focused()).toBe("sub");
  // Beside the items, with a sub-menu open, the highlight stays.
  point("opts");
  expect(focused()).toBe("sub");
  point("share");
  expect([$("sub").matches(":popover-open"), focused()]).toEqual([
    false,
    "share",
  ]);
  point("opts");
  expect(focused()).toBe("opts");
  point("share");
  point("opts", "pointerleave");
  expect(focused()).toBe("opts");
  // A press on an item that opens a sub-menu opens it, a finger moves nothing.
  $("more").click();
  expect($("sub").matches(":popover-open")).toBe(true);
  $("opts").dispatchEvent(new Event("pointermove", { bubbles: true }));
});

test("a checkbox item checks itself, or says so to the state it is bound to", () => {
  const changes = /** @type {boolean[]} */ ([]);
  const event = /** @type {any} */ ({ currentTarget: $("check") });
  api.menuCheck(event, (checked) => changes.push(checked));
  expect([
    $("check").getAttribute("aria-checked"),
    $("check").dataset.state,
  ]).toEqual(["true", "checked"]);
  api.menuCheck(event, (checked) => changes.push(checked), true);
  expect($("check").getAttribute("aria-checked")).toBe("true");
  api.menuCheck(event);
  $("check").setAttribute("aria-disabled", "true");
  api.menuCheck(event, (checked) => changes.push(checked));
  expect([changes, $("check").getAttribute("aria-checked")]).toEqual([
    [true, false],
    "false",
  ]);
});

test("a context menu opens at the pointer, or on its first item from the keyboard", () => {
  api.menuSync($("ctx"));
  const ask = (
    /** @type {number} */ button,
    /** @type {string} */ id = "area",
  ) => {
    let prevented = false;
    api.menuContext(
      /** @type {any} */ ({
        currentTarget: $(id),
        clientX: 30,
        clientY: 40,
        button,
        preventDefault: () => (prevented = true),
      }),
    );
    return prevented;
  };
  expect(ask(2)).toBe(true);
  expect([$("point").style.left, $("point").style.top, focused()]).toEqual([
    "30px",
    "40px",
    "ctx",
  ]);
  expect($("ctx").matches(":popover-open")).toBe(true);
  ask(0);
  expect([$("ctx").matches(":popover-open"), focused()]).toEqual([
    true,
    "check",
  ]);
  $("area").setAttribute("data-disabled", "");
  $("ctx").hidePopover();
  expect(ask(2)).toBe(false);
  expect(ask(2, "elsewhere")).toBe(false);
  expect($("ctx").matches(":popover-open")).toBe(false);
});

test("a menu says it opened, and its trigger says so at once, though the browser sends its toggle later or never", () => {
  installPopover({ deferred: true });
  api.menuSync($("opts"));
  $("opts").showPopover();
  expect([
    $("trigger").getAttribute("aria-expanded"),
    $("trigger").dataset.state,
    seen,
  ]).toEqual(["true", "open", ["open:true"]]);
  // Closed by a press outside before the toggle of the opening was sent:
  // the browser sends one toggle, which says closed.
  $("opts").hidePopover();
  expect([$("trigger").getAttribute("aria-expanded"), seen]).toEqual([
    "false",
    ["open:true", "outside", "interact", "open:false", "close-focus"],
  ]);
  vi.runAllTimers();
  expect(seen).toEqual([
    "open:true",
    "outside",
    "interact",
    "open:false",
    "close-focus",
  ]);
  // Opened by the keyboard, the menu takes the focus once it is shown.
  $("opts").dataset.rxKeyboard = "true";
  $("opts").showPopover();
  expect(focused()).toBe("");
  vi.runAllTimers();
  expect(focused()).toBe("edit");
});

test("a menu the browser opened before the page was hydrated says so on its trigger", () => {
  $("opts").showPopover();
  $("trigger").setAttribute("aria-expanded", "false");
  $("trigger").dataset.state = "closed";
  api.menuSync($("opts"));
  expect([
    $("trigger").getAttribute("aria-expanded"),
    $("trigger").dataset.state,
  ]).toEqual(["true", "open"]);
});
