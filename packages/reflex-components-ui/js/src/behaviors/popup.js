// A popup: a native popover placed beside the element that opens it.
//
// The browser opens it from its `popovertarget`, puts it over everything
// else, closes it on Escape and on a pointer outside it, and gives the
// focus back. CSS places it against its anchor and turns it over where it
// would leave the viewport. What is left for a script is to say on the
// element that opens it that it is open, and to place it where the browser
// has no anchor positioning: that part is loaded only there.

/** Whether the browser places a popover beside its anchor by itself. */
const ANCHORED = globalThis.CSS?.supports?.("position-area: bottom") ?? false;

let ids = 0;

// Whether an Escape is being handled: the browser closes the popovers it
// dismisses in the task of the key, wherever the focus is.
let escaping = false;
globalThis.addEventListener?.(
  "keydown",
  (event) => {
    if (event.key !== "Escape" || escaping) return;
    escaping = true;
    setTimeout(() => {
      escaping = false;
    });
  },
  true,
);

/**
 * Take what closed a popup that is closing: what a script said, or Escape
 * when the popup closes in the task of the key. The key closes one popup:
 * the first that closes after it.
 *
 * @param {HTMLElement} popup The popover.
 * @returns {string | undefined} What closed it, if anything said.
 */
export function closedBy(popup) {
  const by = popup.dataset.rxClosedBy ?? (escaping ? "escape" : undefined);
  delete popup.dataset.rxClosedBy;
  escaping = false;
  return by;
}

/**
 * Find what opens a popup.
 *
 * @param {Element} popup The popover.
 * @returns {Element | null} The first element whose `popovertarget` it is,
 *   or that a script opens it from: an item of a menu that opens a
 *   sub-menu, the element a context menu is on.
 */
export function opener(popup) {
  return popup.id
    ? document.querySelector(
        `[popovertarget="${popup.id}"], [data-rx-opens="${popup.id}"]`,
      )
    : null;
}

/**
 * Give a popup and what opens it an id no other popup of the page has.
 *
 * A page renders one id for each popup written, so the popups a loop
 * renders share one: the first sync of each makes them distinct.
 *
 * @param {Element} popup The popover.
 * @param {Element | null} trigger What opens it.
 * @returns {void}
 */
export function pair(popup, trigger) {
  // An id an app gave a popup is its own to keep.
  if (
    !trigger ||
    !popup.id.startsWith("rx-") ||
    popup.hasAttribute("data-rx-popup-paired")
  )
    return;
  // What closes the popup from inside it names it too.
  const named = [
    trigger,
    ...popup.querySelectorAll(`[popovertarget="${popup.id}"]`),
  ];
  popup.id = `${popup.id || "rx-popup"}-${++ids}`;
  popup.setAttribute("data-rx-popup-paired", "");
  for (const element of named)
    element.setAttribute(
      element.hasAttribute("data-rx-opens") ? "data-rx-opens" : "popovertarget",
      popup.id,
    );
  trigger.setAttribute("aria-controls", popup.id);
}

/** What says how far a popup is from whole pixels, across and down. */
const SNAP = ["--rx-popup-snap-x", "--rx-popup-snap-y"];

/**
 * Say how far a popup is laid out from whole pixels.
 *
 * Where it is laid out is read from where it is drawn, less the transform
 * it comes in with.
 *
 * @param {HTMLElement} popup The popover.
 * @returns {number[]} What brings it to whole pixels, across and down.
 */
function off(popup) {
  const { transform, transformOrigin } = getComputedStyle(popup);
  const [a = 1, , , d = 1, e = 0, f = 0] = (
    transform.match(/-?[\d.]+(e-?\d+)?/g) ?? []
  ).map(Number);
  const [x = 0, y = 0] = transformOrigin
    .split(" ")
    .map((length) => Number.parseFloat(length) || 0);
  const box = popup.getBoundingClientRect();
  const ratio = globalThis.devicePixelRatio || 1;
  return [box.x - x * (1 - a) - e, box.y - y * (1 - d) - f].map((at) => {
    // In the units a browser lays out in: a sixty-fourth of a pixel, or
    // close to it, and what is left of one is nothing.
    const by = Math.round((Math.round(at * ratio) / ratio - at) * 64) / 64;
    return Math.abs(by) < 0.02 ? 0 : by;
  });
}

/**
 * Put an open popup on whole pixels, as Radix puts the ones it places.
 *
 * A popup that ends at the end of its anchor, or is centered on it, starts
 * on a fraction of a pixel when its width has one. Its styles move it by
 * what is written here, in its margins: it is laid out there, not drawn
 * there by a transform, which would blur it.
 *
 * @param {HTMLElement} popup The popover.
 * @returns {void}
 */
function snap(popup) {
  const { style } = popup;
  for (const name of SNAP) style.removeProperty(name);
  const wanted = off(popup);
  wanted.forEach((by, axis) => by && style.setProperty(SNAP[axis], `${by}px`));
  // A popup the browser turned over has its margins turned over with it.
  off(popup).forEach(
    (left, axis) => left && style.setProperty(SNAP[axis], `${-wanted[axis]}px`),
  );
}

/**
 * Follow a popup that is about to open or close: its `onBeforeToggle`.
 *
 * What opens it says so in `aria-expanded` and `data-state`, for styles and
 * for assistive technology, at once: the browser sends the `toggle` that
 * follows in a task of its own, one for every change made before it runs,
 * so a popup opened and closed in between is never said to be open by it.
 *
 * @param {{ currentTarget: HTMLElement, newState?: string }} event The toggle to come.
 * @returns {boolean} Whether the popup is opening.
 */
export function popupToggle(event) {
  const popup = event.currentTarget;
  const open = event.newState === "open";
  const trigger = opener(popup);
  if (trigger) {
    trigger.setAttribute("aria-expanded", String(open));
    trigger.setAttribute("data-state", open ? "open" : "closed");
  }
  return open;
}

/**
 * Place a popup that is shown, or no longer, where the browser has no anchor
 * positioning: once it is laid out, on its `onToggle`.
 *
 * @param {HTMLElement} popup The popover.
 * @returns {void}
 */
export function popupPlace(popup) {
  const trigger = opener(popup);
  if (!ANCHORED && trigger) {
    import("./popup-position.js").then(({ place }) =>
      place(popup, trigger, popup.matches(":popover-open")),
    );
  }
}

/**
 * Keep a popup as its state says: the `ref` of the popover, called again
 * whenever the page renders.
 *
 * @param {HTMLElement | null} popup The popover.
 * @param {boolean | null} [open] Whether a popup bound to state is open.
 * @returns {void}
 */
export function popupSync(popup, open) {
  if (!popup) return;
  pair(popup, opener(popup));
  // The browser opens a popup from its trigger before the page is hydrated.
  if (popup.matches(":popover-open"))
    popupToggle({ currentTarget: popup, newState: "open" });
  const starts = popup.dataset.defaultOpen === "true";
  delete popup.dataset.defaultOpen;
  const wanted = open ?? (starts || null);
  if (wanted !== null && wanted !== popup.matches(":popover-open")) {
    popup.dataset.rxClosedBy = "state";
    popup.togglePopover(wanted);
  }
}

/**
 * Follow a popup that holds controls of its own, as a popover does: its
 * `onBeforeToggle`, `onToggle`, `onKeyDown`, `onClick` and `onBlur`.
 *
 * The popup takes the focus when it opens, and closes when the focus
 * leaves it for anything but what opens it, as in Radix. It says when it
 * opens and closes, and what closed it: Escape, the focus, or a pointer
 * outside it.
 *
 * @param {{ type: string, target: EventTarget | null, currentTarget: HTMLElement, newState?: string, key?: string, relatedTarget?: EventTarget | null }} event
 *   The toggle to come or done, the key going down, the press or the focus
 *   leaving.
 * @param {{ open?: (open: boolean) => void, openAutoFocus?: () => void, closeAutoFocus?: () => void, escape?: () => void, outside?: () => void, focusOutside?: () => void, interact?: () => void } | null} [on]
 *   What the popup does when it opens, closes or is dismissed.
 * @returns {void}
 */
export function popupEvent(event, on) {
  const popup = event.currentTarget;
  const { type, target } = event;
  const data = popup.dataset;
  if (type === "keydown") {
    if (event.key === "Escape") data.rxClosedBy = "escape";
  } else if (type === "click") {
    if (
      target instanceof Element &&
      target.closest("[popovertargetaction=hide]")
    )
      data.rxClosedBy = "close";
  } else if (type === "blur") {
    const to = event.relatedTarget;
    // A press outside the popup is the browser's to close it by.
    if (
      to instanceof Element &&
      !popup.contains(to) &&
      to !== opener(popup) &&
      !to.matches(":active")
    ) {
      data.rxClosedBy = "focus";
      popup.hidePopover();
    }
  } else if (target === popup && type === "toggle") {
    popupPlace(popup);
    if (popup.matches(":popover-open")) {
      popup.focus();
      on?.openAutoFocus?.();
    }
  } else if (target === popup) {
    const open = popupToggle(event);
    const by = open ? popup.dataset.rxClosedBy : closedBy(popup);
    delete data.rxClosedBy;
    if (open) {
      if (by !== "state") on?.open?.(open);
      return;
    }
    if (by === "escape") on?.escape?.();
    if (by === "focus") on?.focusOutside?.();
    if (!by) on?.outside?.();
    if (!by || by === "focus") on?.interact?.();
    if (by !== "state") on?.open?.(open);
    on?.closeAutoFocus?.();
  }
}

/**
 * Put a popup that is about to open on whole pixels before it is first
 * drawn: the `onBeforeToggle` of the popover.
 *
 * The browser keeps the fraction of a pixel a popover is first drawn at, in
 * the edges of its letters, so moving it once it has been seen is too late:
 * it is moved in the frame that shows it.
 *
 * @param {{ currentTarget: HTMLElement, newState?: string }} event The toggle to come.
 * @returns {void}
 */
export function popupBeforeToggle(event) {
  const popup = event.currentTarget;
  if (ANCHORED && event.newState === "open") {
    requestAnimationFrame(() => snap(popup));
  }
}
