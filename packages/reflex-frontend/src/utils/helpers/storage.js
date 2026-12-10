// The page's web storage, or an in-memory stand-in when the browser denies it.
// utils/state.js and utils/socket.js both use it, and state.js must not import
// socket.js, so the stand-ins live here, shared by both.
//
// Reading `localStorage` or `sessionStorage` throws a SecurityError when the
// browser blocks site storage: in a cross-site iframe while third-party cookies
// are blocked, or when site data is blocked. The page then runs without
// persistence instead of failing.

// What the page keeps instead of each web storage the browser denies it, by
// name. It lasts as long as the page, so values that would persist act like state.
const memoryStores = {};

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

/**
 * The page's localStorage, or its in-memory stand-in.
 * @returns {Pick<Storage, "getItem" | "setItem" | "removeItem" | "clear">}
 */
export const localStore = () => webStorage("localStorage");

/**
 * The page's sessionStorage, or its in-memory stand-in.
 * @returns {Pick<Storage, "getItem" | "setItem" | "removeItem" | "clear">}
 */
export const sessionStore = () => webStorage("sessionStorage");

/**
 * Tell whether the browser denies the page sessionStorage, so nothing in it outlives a reload.
 * @returns {boolean}
 */
export const sessionStorageDenied = () =>
  sessionStore() === memoryStores.sessionStorage;
