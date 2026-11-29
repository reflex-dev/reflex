// A menu: a native popover of items beside the button that opens it, at
// the pointer for a context menu, or beside an item for a sub-menu.
//
// The browser opens the menu of a dropdown from its trigger, puts it over
// everything else, and closes it on Escape and on a press outside, the
// topmost menu first. What is left for a script: the keys that move through
// the items, typing to find one, choosing one, the sub-menus, the checkbox
// items, and the context menu, which opens where the pointer is. Without
// this a dropdown menu opens and closes, and its items do nothing.

import { find, forget, move, typing } from "./keys.js";
import {
  closedBy,
  opener,
  popupPlace,
  popupSync,
  popupToggle,
} from "./popup.js";

const MENU = "[role=menu]";
const ITEM = "[role^=menuitem]";
const ENABLED = `${ITEM}:not([aria-disabled="true"])`;

/** How long the pointer rests on an item before its sub-menu opens, in ms. */
const SUB_DELAY = 100;

let anchors = 0;
let opening = 0;

/**
 * Find the menu an element is in.
 *
 * @param {Element} element The element.
 * @returns {HTMLElement | null} The innermost menu around it, itself included.
 */
function menuOf(element) {
  return element.closest(MENU);
}

/**
 * Find the items of a menu that can be reached, not those of its sub-menus.
 *
 * @param {Element} menu The menu.
 * @returns {HTMLElement[]} The items that are not disabled, in order.
 */
function itemsOf(menu) {
  return /** @type {HTMLElement[]} */ ([
    ...menu.querySelectorAll(ENABLED),
  ]).filter((item) => menuOf(item) === menu);
}

/**
 * Find the sub-menu an item opens.
 *
 * @param {Element} item The item.
 * @returns {HTMLElement | null} The sub-menu, or null for another item.
 */
function subOf(item) {
  const id = item.getAttribute("data-rx-opens");
  return id ? document.getElementById(id) : null;
}

/**
 * Find the outermost menu around one: the one a choice closes.
 *
 * @param {HTMLElement} menu The menu.
 * @returns {HTMLElement} The menu that holds it, or itself.
 */
function rootOf(menu) {
  const outer = menu.parentElement && menuOf(menu.parentElement);
  return outer ? rootOf(outer) : menu;
}

/**
 * Find the sub-menus open inside a menu.
 *
 * @param {Element} menu The menu.
 * @returns {HTMLElement[]} Each open sub-menu, outermost first.
 */
function openSubs(menu) {
  return /** @type {HTMLElement[]} */ ([...menu.querySelectorAll(MENU)]).filter(
    (sub) => sub.matches(":popover-open"),
  );
}

/**
 * Close a menu, and say why to what follows its toggle.
 *
 * @param {HTMLElement} menu The menu.
 * @param {string} why What closed it.
 * @returns {void}
 */
function close(menu, why) {
  if (!menu.matches(":popover-open")) return;
  menu.dataset.rxClosedBy = why;
  menu.hidePopover();
}

/**
 * Close the sub-menus a menu has open, but the one of an item.
 *
 * @param {HTMLElement} menu The menu.
 * @param {Element | null} [kept] The item whose sub-menu stays open.
 * @returns {void}
 */
function closeSubs(menu, kept) {
  clearTimeout(opening);
  for (const item of itemsOf(menu)) {
    const sub = item !== kept && subOf(item);
    if (sub) close(sub, "pointer");
  }
}

/**
 * Open the sub-menu of an item.
 *
 * @param {Element} item The item.
 * @param {boolean} keyboard Whether a key opens it, which moves the focus
 *   to its first item.
 * @returns {void}
 */
function openSub(item, keyboard) {
  clearTimeout(opening);
  const sub = subOf(item);
  if (!sub) return;
  if (sub.matches(":popover-open")) {
    if (keyboard) itemsOf(sub)[0]?.focus();
    return;
  }
  if (keyboard) sub.dataset.rxKeyboard = "true";
  sub.showPopover();
}

/**
 * Keep a menu as its state says: the `ref` of the popover, called again
 * whenever the page renders.
 *
 * A menu that nothing opens with `popovertarget`, a sub-menu or a context
 * menu, is placed against the element rendered right before it: the item
 * that opens it, or the point a context menu opens at.
 *
 * @param {HTMLElement | null} menu The popover.
 * @param {boolean | null} [open] Whether a menu bound to state is open.
 * @returns {void}
 */
export function menuSync(menu, open) {
  if (!menu) return;
  const anchor = menu.previousElementSibling;
  if (
    anchor instanceof HTMLElement &&
    !anchor.hasAttribute("popovertarget") &&
    !menu.style.getPropertyValue("position-anchor")
  ) {
    const name = `--rx-menu-${++anchors}`;
    anchor.style.setProperty("anchor-name", name);
    menu.style.setProperty("position-anchor", name);
  }
  popupSync(menu, open);
}

/**
 * Follow the keys on what opens a dropdown menu: its `onKeyDown`.
 *
 * Enter, Space and the down arrow open the menu with the focus on its
 * first item; the down arrow does what a press does.
 *
 * @param {{ type: string, key?: string, currentTarget: Element, preventDefault: () => void }} event
 *   The key going down.
 * @returns {void}
 */
export function menuTrigger(event) {
  const trigger = event.currentTarget;
  const menu = document.getElementById(
    trigger.getAttribute("popovertarget") ?? "",
  );
  if (!menu) return;
  const { key } = event;
  if (key !== "Enter" && key !== " " && key !== "ArrowDown") {
    delete menu.dataset.rxKeyboard;
    return;
  }
  menu.dataset.rxKeyboard = "true";
  if (key === "ArrowDown") {
    event.preventDefault();
    if (!menu.matches(":popover-open"))
      /** @type {HTMLElement} */ (trigger).click();
  }
}

/**
 * Open a context menu where it is asked for: the `onContextMenu` of the
 * element it is on.
 *
 * It opens at the pointer, or for the context-menu key and Shift+F10 where
 * the browser says, with the focus on its first item.
 *
 * @param {{ currentTarget: Element, clientX: number, clientY: number, button: number, preventDefault: () => void }} event
 *   The context menu asked for.
 * @returns {void}
 */
export function menuContext(event) {
  const area = event.currentTarget;
  const menu = document.getElementById(
    area.getAttribute("data-rx-opens") ?? "",
  );
  const point = menu?.previousElementSibling;
  if (
    !menu ||
    !(point instanceof HTMLElement) ||
    area.hasAttribute("data-disabled")
  )
    return;
  event.preventDefault();
  point.style.left = `${event.clientX}px`;
  point.style.top = `${event.clientY}px`;
  close(menu, "state");
  if (event.button !== 2) menu.dataset.rxKeyboard = "true";
  menu.showPopover();
}

/**
 * Check or uncheck a checkbox item: its `onClick`.
 *
 * @param {{ currentTarget: Element }} event The press.
 * @param {((checked: boolean) => void) | null} [change] What the item does
 *   when it changes.
 * @param {boolean} [bound] Whether the item shows the state it is bound to
 *   rather than its own.
 * @returns {void}
 */
export function menuCheck(event, change, bound) {
  const item = event.currentTarget;
  if (item.getAttribute("aria-disabled") === "true") return;
  const checked = item.getAttribute("aria-checked") !== "true";
  if (!bound) {
    item.setAttribute("aria-checked", String(checked));
    item.setAttribute("data-state", checked ? "checked" : "unchecked");
  }
  change?.(checked);
}

/**
 * Follow what happens in a menu: the `onBeforeToggle`, `onToggle`,
 * `onKeyDown`, `onClick`, `onPointerMove`, `onPointerLeave` and `onBlur` of
 * its popover.
 *
 * The arrow keys, Home and End move through the items, a letter goes to
 * one, Enter and Space choose, and Tab stays. A choice closes every menu
 * and gives the focus back to the trigger. The right arrow and the pointer
 * open a sub-menu, and the left arrow closes it. The menu says when it
 * opens and closes, and what closed it.
 *
 * @param {{ type: string, target: EventTarget | null, currentTarget: HTMLElement, newState?: string, key?: string, relatedTarget?: EventTarget | null, pointerType?: string, altKey?: boolean, ctrlKey?: boolean, metaKey?: boolean, preventDefault: () => void }} event
 *   What happened.
 * @param {{ open?: (open: boolean) => void, closeAutoFocus?: () => void, escape?: () => void, outside?: () => void, focusOutside?: () => void, interact?: () => void } | null} [on]
 *   What the menu does when it opens, closes or is dismissed.
 * @returns {void}
 */
export function menuEvent(event, on) {
  const menu = event.currentTarget;
  const { type } = event;
  const target = event.target instanceof Element ? event.target : null;
  const data = menu.dataset;
  if (type === "toggle") {
    // The menu takes the focus once it is shown.
    if (target !== menu) return;
    const keyboard = data.rxKeyboard;
    delete data.rxKeyboard;
    popupPlace(menu);
    if (!menu.matches(":popover-open")) return;
    if (keyboard) (itemsOf(menu)[0] ?? menu).focus();
    else if (rootOf(menu) === menu) menu.focus();
    return;
  }
  if (type === "beforetoggle") {
    if (target !== menu) return;
    const open = popupToggle(event);
    const by = open ? data.rxClosedBy : closedBy(menu);
    delete data.rxClosedBy;
    forget();
    if (open) {
      if (by !== "state") on?.open?.(true);
      return;
    }
    if (by === "escape" || by === "choice" || by === "left")
      /** @type {HTMLElement | null} */ (opener(menu))?.focus();
    if (by === "escape") on?.escape?.();
    if (by === "focus") on?.focusOutside?.();
    if (!by) on?.outside?.();
    if (!by || by === "focus") on?.interact?.();
    if (by !== "state") on?.open?.(false);
    on?.closeAutoFocus?.();
    return;
  }
  if (!target || menuOf(target) !== menu) return;
  const items = itemsOf(menu);
  const item = /** @type {HTMLElement | null} */ (target.closest(ENABLED));
  if (type === "blur") {
    const to = event.relatedTarget;
    // A press outside the menu is the browser's to close it by.
    if (
      to instanceof Element &&
      !menu.contains(to) &&
      to !== opener(menu) &&
      !to.matches(":active")
    )
      close(menu, "focus");
  } else if (type === "click") {
    if (!item) return;
    if (subOf(item)) return openSub(item, false);
    const root = rootOf(menu);
    for (const sub of openSubs(root)) sub.dataset.rxClosedBy = "state";
    close(root, "choice");
  } else if (type === "pointermove") {
    if (event.pointerType !== "mouse") return;
    if (!item) {
      if (!openSubs(menu).length) menu.focus({ preventScroll: true });
      return;
    }
    if (item !== document.activeElement) item.focus({ preventScroll: true });
    closeSubs(menu, item);
    if (subOf(item) && !subOf(item)?.matches(":popover-open"))
      opening = Number(setTimeout(() => openSub(item, false), SUB_DELAY));
  } else if (type === "pointerleave") {
    clearTimeout(opening);
    const at = /** @type {Element} */ (document.activeElement);
    if (items.includes(/** @type {HTMLElement} */ (at)) && !subOf(at))
      menu.focus({ preventScroll: true });
  } else if (type === "keydown") {
    const { key = "" } = event;
    if (key === "Escape") {
      // The browser closes the topmost menu: a sub-menu the pointer opened.
      (openSubs(menu).pop() ?? menu).dataset.rxClosedBy = "escape";
      return;
    }
    const at = items.indexOf(
      /** @type {HTMLElement} */ (document.activeElement),
    );
    const focused = items[at];
    const letter =
      key.length === 1 && !event.altKey && !event.ctrlKey && !event.metaKey;
    if (key === "Tab") {
      event.preventDefault();
      return;
    }
    if (focused && (key === "Enter" || (key === " " && !typing()))) {
      event.preventDefault();
      if (subOf(focused)) openSub(focused, true);
      else focused.click();
      return;
    }
    if (key === "ArrowRight" && focused && subOf(focused)) {
      event.preventDefault();
      openSub(focused, true);
      return;
    }
    if (key === "ArrowLeft" && rootOf(menu) !== menu) {
      event.preventDefault();
      close(menu, "left");
      return;
    }
    let next = move(items, key, at, menu.dataset.loop === "true");
    if (next === null) {
      if (!letter) return;
      next = find(
        items,
        key,
        focused ?? null,
        (one) => one.getAttribute("data-text-value") ?? one.textContent ?? "",
      );
    }
    event.preventDefault();
    if (next) {
      closeSubs(menu, next);
      next.focus();
    }
  }
}
