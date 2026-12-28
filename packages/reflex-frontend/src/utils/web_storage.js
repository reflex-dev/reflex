/**
 * The page's localStorage and sessionStorage, or in-memory stand-ins when the
 * browser denies them. Shared by utils/runtime.js and utils/transport.js.
 */

// What the page keeps instead of each web storage the browser denies it, by
// name. It lasts as long as the page, so values that would persist act like state.
export const memoryStores = {};

/**
 * Create an in-memory stand-in for a web storage.
 * @returns {Pick<Storage, "getItem" | "setItem" | "removeItem" | "clear">}
 */
const memoryStorage = () => {
  const items = new Map();
  return {
    getItem: (key) => items.get(key) ?? null,
    setItem: (key, value) => void items.set(key, String(value)),
    removeItem: (key) => void items.delete(key),
    clear: () => items.clear(),
  };
};

/**
 * The page's web storage of the given name, or an in-memory stand-in when the browser denies it.
 *
 * Reading `localStorage` or `sessionStorage` throws a SecurityError when the
 * browser blocks site storage: in a cross-site iframe while third-party
 * cookies are blocked, or when site data is blocked. The page then runs
 * without persistence instead of failing.
 * @param {"localStorage" | "sessionStorage"} name The storage to use.
 * @returns {Pick<Storage, "getItem" | "setItem" | "removeItem" | "clear">}
 */
const webStorage = (name) => {
  try {
    return window[name];
  } catch {
    memoryStores[name] ??= memoryStorage();
    return memoryStores[name];
  }
};
export const localStore = () => webStorage("localStorage");
export const sessionStore = () => webStorage("sessionStorage");
