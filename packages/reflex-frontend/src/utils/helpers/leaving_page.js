/**
 * Hold the connection of a page that a navigation may be leaving.
 *
 * The page runs until the next one commits, and a reconnect meanwhile hydrates
 * the route being left and runs its on_load handlers again, which can redirect
 * and so replace the navigation. No browser event tells the page that a
 * navigation kept it (a download, a 204), and input does not show it either: a
 * user also clicks and types while a slow navigation loads. So the hold ends
 * when the page is shown again, when the user's own input adds a backend event
 * from another control than the one that navigated, or after HOLD_MS.
 *
 * `socket.leavingPage` is the hold. `reconnect()` starts nothing while it is set.
 */

const HOLD_MS = 10000;

// What using a control fires, unlike the events that follow the pointer, the
// focus or the scroll position around.
const INPUT_EVENTS = new Set([
  "auxclick",
  "change",
  "click",
  "contextmenu",
  "dblclick",
  "drop",
  "input",
  "keydown",
  "keyup",
  "mousedown",
  "mouseup",
  "paste",
  "pointerdown",
  "pointerup",
  "submit",
  "touchend",
  "touchstart",
]);

const CONTROLS =
  'a, button, input, label, select, summary, textarea, [role="button"], ' +
  '[role="checkbox"], [role="link"], [role^="menuitem"], [role="option"], ' +
  '[role="radio"], [role="switch"], [role="tab"]';

// Elements that navigate by themselves. Any other control needs an event.
const NAVIGATES = "a[href], form[action]";

// The element the user last used and its ancestors at that time, since a
// handler can replace the element.
/** @type {EventTarget[]} */
let lastUsed = [];
// The same for the user's last input that added an event. The user can use the
// page again before a redirect of that event arrives.
/** @type {EventTarget[]} */
let lastActed = [];

const recordUse = (event) => {
  // The _download event clicks a link that the user did not.
  if (event.isTrusted) lastUsed = event.composedPath();
};

/**
 * Keep track of the control the user last used.
 * @returns A function that stops it.
 */
export const watchInput = () => {
  const types = ["pointerdown", "keydown", "click"];
  for (const type of types) window.addEventListener(type, recordUse, true);
  return () => {
    lastUsed = lastActed = [];
    for (const type of types) window.removeEventListener(type, recordUse, true);
  };
};

/**
 * End the hold of a page, if there is one, without connecting it.
 * @param socket The socket of the page.
 */
export const endHold = (socket) => {
  socket.leavingPage?.abort();
  socket.leavingPage = null;
};

/**
 * Hold a page as a navigation starts. Another one starts the hold again.
 * @param socket The socket of the page.
 * @param eventsWait Returns whether queued events need a connection.
 * @param connecting Whether the page was connecting, so that it connects at
 * the end of the hold without an event as well.
 * @param byEvent Whether an event is known to have redirected, so that a link
 * or a form the user used since did not navigate.
 */
export const startHold = (
  socket,
  eventsWait,
  connecting = false,
  byEvent = false,
) => {
  const byItself =
    !byEvent &&
    lastUsed.some(
      (target) => target instanceof Element && target.matches(NAVIGATES),
    );
  const hold = Object.assign(new AbortController(), {
    navigatedBy: byItself || lastActed.length === 0 ? lastUsed : lastActed,
    since: performance.now(),
    connect: connecting || Boolean(socket.leavingPage?.connect),
  });
  endHold(socket);
  socket.leavingPage = hold;
  // The prompt a beforeunload listener can ask for stops the page's timers
  // until it is answered, and then runs those that are due. The hold is timed
  // from a task of its own, which runs after the answer.
  let timer = setTimeout(() => {
    timer = setTimeout(() => {
      endHold(socket);
      if (hold.connect || eventsWait()) void socket.reconnect?.();
    }, HOLD_MS);
  });
  hold.signal.addEventListener("abort", () => clearTimeout(timer));
};

/**
 * Take note of an event added to a page, which ends its hold if the user's own
 * input since then added it from another control than the one that navigated.
 * @param socket The socket of the page, if it has one.
 * @param args The arguments of the trigger that added the event.
 * @param toBackend Whether the backend handles the event.
 */
export const eventAdded = (socket, args, toBackend) => {
  const hold = socket?.leavingPage;
  // A debounced event is only queued later, maybe after the hold.
  if (hold) hold.connect = true;
  // The React event also names the input after a debounce, when window.event
  // is gone. Triggers that pass a value only have window.event.
  const trigger = Array.isArray(args) && args.find((arg) => arg?.nativeEvent);
  const input = trigger ? trigger.nativeEvent : globalThis.event;
  if (!input?.isTrusted || !input.target || !INPUT_EVENTS.has(input.type)) {
    return;
  }
  // The element with the handler, so that any part of it is the same control.
  const control =
    (trigger && trigger.currentTarget) ||
    input.target.closest?.(CONTROLS) ||
    input.target;
  lastActed = lastUsed.includes(control) ? lastUsed : [control];
  if (
    hold &&
    toBackend &&
    input.timeStamp >= hold.since &&
    !hold.navigatedBy.includes(control)
  ) {
    endHold(socket);
  }
};
