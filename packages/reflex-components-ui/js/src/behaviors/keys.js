// What a list of options and a menu share: the keys that move through
// their items, and typing to find one.

/** What was typed to find an item, and when it is forgotten. */
let typed = "";
let forgetting = 0;

/**
 * Say whether a search is being typed, during which Space is a letter.
 *
 * @returns {boolean} Whether something was typed less than a second ago.
 */
export function typing() {
  return typed !== "";
}

/** Forget what was typed: a list that opens or closes starts afresh. */
export function forget() {
  typed = "";
}

/**
 * Find the item that what was typed leads to.
 *
 * Typing one letter again goes through the items that start with it.
 *
 * @param {HTMLElement[]} items The items that can be reached.
 * @param {string} key The letter typed.
 * @param {Element | null} from The item to start after.
 * @param {(item: Element) => string} textOf The text an item is found by.
 * @returns {HTMLElement | undefined} The item found.
 */
export function find(items, key, from, textOf) {
  clearTimeout(forgetting);
  typed += key.toLowerCase();
  forgetting = Number(setTimeout(forget, 1000));
  const repeated = [...typed].every((letter) => letter === typed[0]);
  const search = repeated ? typed[0] : typed;
  const starts = (/** @type {Element} */ item) =>
    textOf(item).trim().toLowerCase().startsWith(search);
  if (!repeated && from && starts(from))
    return /** @type {HTMLElement} */ (from);
  const start = items.indexOf(/** @type {HTMLElement} */ (from));
  return [...items.slice(start + 1), ...items.slice(0, start + 1)].find(starts);
}

/**
 * Find the item an arrow key, Home or End goes to.
 *
 * @param {HTMLElement[]} items The items that can be reached.
 * @param {string} key The key.
 * @param {number} at The place of the item that has the focus, or -1.
 * @param {boolean} [loop] Whether the arrows go round from one end to the other.
 * @returns {HTMLElement | undefined | null} The item, or null for a key
 *   that moves nowhere.
 */
export function move(items, key, at, loop = false) {
  const last = items.length - 1;
  if (key === "Home") return items[0];
  if (key === "End") return items[last];
  if (key === "ArrowDown") return items[at < last ? at + 1 : loop ? 0 : last];
  if (key === "ArrowUp")
    return items[at > 0 ? at - 1 : loop || at < 0 ? last : 0];
  return null;
}
