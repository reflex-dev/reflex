// What jsdom has of a popover: nothing. This gives an element the methods
// the scripts call and the pseudo-class they ask for, the beforetoggle event
// the browser sends at once, and the toggle event: sent at once, or, as a
// browser sends it, in a task of its own, one for the changes made before it
// runs.

/** @type {WeakSet<Element>} */
const open = new WeakSet();

const matches = Element.prototype.matches;

/** @type {WeakMap<Element, { oldState: string, newState: string }>} */
const pending = new WeakMap();

/**
 * Give every element the popover methods, as a browser has them.
 *
 * @param {{ deferred?: boolean }} [options] Whether the toggle event waits
 *   for a task of its own, as in a browser, rather than coming at once.
 * @returns {void}
 */
export function installPopover(options = {}) {
  const deferred = options.deferred ?? false;
  Element.prototype.matches = function (/** @type {string} */ selector) {
    return selector === ":popover-open"
      ? open.has(this)
      : matches.call(this, selector);
  };
  HTMLElement.prototype.togglePopover = function (
    /** @type {unknown} */ force,
  ) {
    const next = typeof force === "boolean" ? force : !open.has(this);
    if (next === open.has(this)) return next;
    const newState = next ? "open" : "closed";
    const before = new Event("beforetoggle");
    Object.assign(before, { newState });
    this.dispatchEvent(before);
    if (next) open.add(this);
    else open.delete(this);
    const send = (/** @type {string} */ state) => {
      const event = new Event("toggle");
      Object.assign(event, { newState: state });
      this.dispatchEvent(event);
    };
    if (!deferred) {
      send(newState);
      return next;
    }
    const queued = pending.get(this);
    if (queued) {
      queued.newState = newState;
      return next;
    }
    const change = { oldState: next ? "closed" : "open", newState };
    pending.set(this, change);
    setTimeout(() => {
      pending.delete(this);
      send(change.newState);
    });
    return next;
  };
  HTMLElement.prototype.showPopover = function () {
    this.togglePopover(true);
  };
  HTMLElement.prototype.hidePopover = function () {
    this.togglePopover(false);
  };
}
