// State management for Reflex web apps.
import io from "socket.io-client";
import { mergician } from "mergician";
import env from "$/env.json";
import Cookies from "universal-cookie";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  useLocation,
  useNavigate,
  useSearchParams,
  useParams,
} from "react-router";
import { app, eventLoop } from "$/utils/context-registry";
// This module's own exports, passed to server-provided scripts by runScript.
import * as stateExports from "$/utils/state";
import {
  CLIENT_STATE_REF,
  getClientState,
  getClientStore,
  setClientState,
} from "$/utils/client_state";
import {
  ResultStream,
  applyResults,
  debouncedResult,
  failPendingRequests,
  newRequestId,
  recordThrottled,
  registerRequest,
  throttledResult,
} from "$/utils/event_results";
import debounce from "$/utils/helpers/debounce";
import { parseJson } from "$/utils/helpers/json";
import {
  EVENT_TOO_LARGE,
  frameSize,
  limitEventSize,
  messageSize,
} from "$/utils/helpers/message_size";
import showError from "$/utils/helpers/show_error";
import throttle from "$/utils/helpers/throttle";
import { uploadFiles } from "$/utils/helpers/upload";

// What `ClientStateVar.global_value` and `global_set` compile to, exported so
// the server-provided scripts runScript evaluates can call them too.
export { getClientState, setClientState };

// Endpoint URLs.
const EVENTURL = env.EVENT;

// Socket event names (must match reflex_base/constants/event.py SocketEvent)
const CLIENT_ERROR_EVENT = "client_error";
const STATE_MISMATCH_EVENT = "state_mismatch";
const RESULT_EVENT = "result";
const SESSION_REFRESH_EVENT = "session_refresh";

// The error kind of a script result JSON cannot carry (must match
// SERIALIZATION_ERROR_KIND in reflex_base/event/processor/browser_calls.py).
const SERIALIZATION_ERROR_KIND = "serialization";

// What the backend is told when even reading what a script threw throws.
const UNDESCRIBABLE_ERROR =
  "The script threw a value whose name, message or stack cannot be read.";

// sessionStorage key with the time of the last automatic reload (must match
// LAST_RELOADED_KEY in reflex/state.py: the reload on a frontend error and the
// reload on a state mismatch share one cooldown, so neither can loop).
const LAST_RELOADED_KEY = "reflex_last_reloaded_on_error";

// The id of the banner offering a reload when one already happened recently.
const NEW_VERSION_BANNER_ID = "reflex-new-version-banner";

// The cancelable window event dispatched before a prod page acts on a state
// mismatch; a listener calling preventDefault() handles the mismatch instead.
const STATE_MISMATCH_WINDOW_EVENT = "reflex:state-mismatch";

// Client error types (must match reflex_base/constants/event.py ClientErrorType)
const ERROR_TYPE_DISPATCH_MISSING = "dispatch_function_missing";
const ERROR_TYPE_STATE_UPDATE = "state_update_processing_error";
const ERROR_TYPE_HYDRATION_PAYLOAD_TOO_LARGE = "hydration_payload_too_large";

// These hostnames indicate that the backend and frontend are reachable via the same domain.
// They are compared with URL.hostname, which gives an IPv6 address in brackets
// and in its shortest form: "[::]" is every spelling of the IPv6 wildcard.
const SAME_DOMAIN_HOSTNAMES = ["localhost", "0.0.0.0", "[::]"];

// The ResultStream an event dispatched through addEvents reports to, until
// the event is sent (then the request id routes results to it instead).
const RESULT_STREAM = Symbol("reflex.result_stream");

// Global variable to hold the token.
let token;

// Share cookie exchange and refresh requests in this tab.
let initialSessionExchange;

// create cookie instance
const cookies = new Cookies();

// Dictionary holding component references. Internal: not covered by any
// compatibility guarantee. Framework vars reach it through `Var._as_ref()`,
// whose var data imports `refs`. It is also published as a global, only so
// code written against 0.10 that reads `refs[...]` without the import keeps
// working; a module that binds its own `refs` shadows the global.
export const refs = {};
globalThis.refs = refs;

const registeredRefHandles = Object.create(null);

/**
 * Read a registered ref even if its component mounts later.
 * @param name The registry key, e.g. "ref_my_id".
 * @returns The ref object.
 */
export const getRegisteredRef = (name) => {
  return (registeredRefHandles[name] ??= {
    get current() {
      return refs[name]?.current ?? null;
    },
  });
};

/**
 * Create a ref and register it in `refs` under the given name.
 * @param name The registry key, e.g. "ref_my_id".
 * @returns The ref object.
 */
export const useRegisteredRef = (name) => {
  const ref = useRef(null);
  refs[name] = ref;
  return ref;
};

/**
 * Find the ref an event names. A component with a literal id registers its ref
 * in `refs`, and the event carries the name it is registered under as `ref`.
 * An id built from state or a loop variable is only known when the event runs,
 * so the event carries it as `id` and the element is looked up by it: such an
 * id never names a registered ref, even one spelled the same.
 * @param {{ref?: any, id?: string | null}} payload The payload of the event.
 * @returns The registered ref, a ref to the element with that id, or `ref`
 *     itself when no ref is registered under it.
 */
const resolveRef = ({ ref, id }) => {
  if (id != null) {
    return { current: document.getElementById(id) };
  }
  return ref in refs ? refs[ref] : ref;
};

// The client state store, for code evaluated outside this module's scope: a
// `run_script` body pushing a value, or the devtools console. Client only, so
// a server render never shares a store between requests.
if (typeof document !== "undefined") {
  refs[CLIENT_STATE_REF] = getClientStore();
}

// Array holding pending events to be processed.
const event_queue = [];

// The event that sends browser storage values to the backend.
const UPDATE_VARS_INTERNAL =
  "reflex___state____update_vars_internal_state.update_vars_internal";
// A frontend event naming one synced localStorage var, turned into an
// UPDATE_VARS_INTERNAL event when it is sent: see syncLocalStorageEvent.
const SYNC_LOCAL_STORAGE = "_sync_local_storage";

// Synced localStorage values sent to the backend and not yet echoed back, by
// state key, oldest first, with this tab's localStorage write count at the send.
const sentStorageValues = {};
// Bounds a key whose echoes a get_delta override changes, so they never match.
const MAX_SENT_STORAGE_VALUES = 256;
// This tab's localStorage write count, and its last write by storage name
// (vars of different state keys may share one).
let localStorageWrites = 0;
const lastLocalStorageWrites = {};

// Mirrors the data router's location so applyEvent can populate router_data
// with the in-widget URL. In embed mode the host page's window.location is
// unrelated to the Reflex route, so the backend's on_load and dynamic-route
// matching rely on this ref instead. Updated by useEventLoop once mounted;
// pre-seeded in embed mode with the memory router's initial path (see
// initialEntries in entry.client.embed.js) so events dispatched before the
// first effect commit don't briefly fall back to the host page's URL.
const locationRef = {
  current: env.MOUNT_TARGET ? { pathname: "/", search: "", hash: "" } : null,
};

/**
 * Generate a UUID for component identifiers.
 * Taken from: https://stackoverflow.com/questions/105034/how-do-i-create-a-guid-uuid
 * @returns A UUID.
 */
export const generateUUID = () => {
  let d = Date.now(),
    d2 = performance?.now?.() * 1000 || 0;
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
    let r = Math.random() * 16;
    if (d > 0) {
      r = ((d + r) % 16) | 0;
      d = Math.floor(d / 16);
    } else {
      r = ((d2 + r) % 16) | 0;
      d2 = Math.floor(d2 / 16);
    }
    return (c === "x" ? r : (r & 0x3) | 0x8).toString(16);
  });
};

/**
 * Get the token for the current session.
 * @returns The token.
 */
export const getToken = () => {
  if (token) {
    return token;
  }
  if (typeof window !== "undefined") {
    token =
      sessionStore().getItem(clientTokenStorageKey()) ||
      sessionStore().getItem(LEGACY_TOKEN_STORAGE_KEY) ||
      "";
  }
  return token || "";
};

// Sent on every connect, so the backend tells a reconnect of this page from a
// reload: the scripts it awaits stop with the page that runs them.
const PAGE_ID = generateUUID();

/**
 * Get the URL for the backend server
 * @param url_str The URL string to parse.
 * @returns The given URL modified to point to the actual backend server.
 */
export const getBackendURL = (url_str) => {
  if ((url_str ?? undefined) === undefined) {
    url_str = env.PING;
  }
  // Get backend URL object from the endpoint.
  const endpoint = new URL(url_str);
  if (
    typeof window !== "undefined" &&
    SAME_DOMAIN_HOSTNAMES.includes(endpoint.hostname)
  ) {
    // Use the frontend domain to access the backend
    const frontend_hostname = window.location.hostname;
    endpoint.hostname = frontend_hostname;
    if (window.location.protocol === "https:") {
      if (endpoint.protocol === "ws:") {
        endpoint.protocol = "wss:";
      } else if (endpoint.protocol === "http:") {
        endpoint.protocol = "https:";
      }
      endpoint.port = ""; // Assume websocket is on https port via load balancer.
    }
  }
  return endpoint;
};

/** Namespace browser state by the backend URL, including its port and path. */
const sessionStorageKey = () => `reflex:${getBackendURL(EVENTURL).href}`;
const LEGACY_TOKEN_STORAGE_KEY = "token";
const clientTokenStorageKey = () => `${sessionStorageKey()}:token`;
const sessionRefreshStorageKey = () => `${sessionStorageKey()}:expires_at`;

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
const localStore = () => webStorage("localStorage");
const sessionStore = () => webStorage("sessionStorage");

/** Store only the non-secret tab routing token in JavaScript-accessible storage. */
const setToken = (value) => {
  token = value;
  sessionStore().setItem(clientTokenStorageKey(), value);
};

/** Wait until credentialed HTTP calls can use the initial session cookie. */
export const waitForSession = async () => {
  await initialSessionExchange;
};

let warnedAboutCrossSiteSession = false;

/**
 * Warn when a dev session exchange succeeds but its cookies will be dropped.
 * @param {URL} endpoint The resolved session exchange URL.
 */
const warnAboutCrossSiteSession = (endpoint) => {
  if (!app.isDevMode || warnedAboutCrossSiteSession) return;

  const page = window.location;
  if (
    page.protocol !== "http:" ||
    endpoint.protocol !== "http:" ||
    page.hostname === endpoint.hostname
  ) {
    return;
  }

  // Loopback backends can set Secure cookies. Distinct DNS names can still
  // share a site, so warn only when an IP address or loopback proves otherwise.
  const loopback = /^(?:(?:.+\.)?localhost\.?|127\.\d+\.\d+\.\d+|\[::1\])$/;
  const ipAddress = /^(?:\d+\.\d+\.\d+\.\d+|\[.+\])$/;
  if (
    loopback.test(endpoint.hostname) ||
    !(
      loopback.test(page.hostname) ||
      ipAddress.test(page.hostname) ||
      ipAddress.test(endpoint.hostname)
    )
  ) {
    return;
  }

  warnedAboutCrossSiteSession = true;
  const suggestedPage = new URL(page.href);
  suggestedPage.hostname = endpoint.hostname;
  console.warn(
    `The browser will not keep the session cookie because this page (${page.hostname}) ` +
      `and the backend (${endpoint.hostname}) are different sites over plain HTTP. ` +
      `Open the app at ${suggestedPage.href}.`,
  );
};

/** Exchange an in-band credential or refresh the HTTP-only session cookie. */
const ensureSession = async (sessionCredential, controller) => {
  const endpoint = getBackendURL(EVENTURL);
  endpoint.protocol = endpoint.protocol === "wss:" ? "https:" : "http:";
  endpoint.pathname = endpoint.pathname.replace(
    /\/_event\/?$/,
    "/_reflex/session",
  );
  endpoint.search = "";
  const headers = { "Content-Type": "application/json" };
  const previousToken = getToken();
  if (previousToken) headers["Reflex-Client-Token"] = previousToken;
  // Abort a stalled cookie exchange after ten seconds.
  const timeout = window.setTimeout(() => controller.abort(), 10000);
  try {
    const response = await window.fetch(endpoint.href, {
      method: "POST",
      credentials: "include",
      headers,
      body: JSON.stringify(
        sessionCredential ? { session_token: sessionCredential } : {},
      ),
      signal: controller.signal,
    });
    if (!response.ok) {
      /** @type {Error & { status?: number }} */
      const error = new Error(`Session request failed: ${response.status}`);
      error.status = response.status;
      throw error;
    }
    const session = await response.json();
    if (
      typeof session.client_token !== "string" ||
      !session.client_token ||
      !Number.isFinite(session.expires_in) ||
      session.expires_in <= 0
    ) {
      throw new Error("Invalid session response");
    }
    warnAboutCrossSiteSession(endpoint);
    return session;
  } finally {
    window.clearTimeout(timeout);
  }
};

/** The hint for a session credential that a backend did not accept. */
const SESSION_NOT_ACCEPTED_HINT =
  "Backends may be using different REFLEX_SECRET_KEY values or clocks about " +
  "a minute or more apart; see the backend log.";

/**
 * Log a session problem. The hint names backend settings that only the app's
 * developer can change, so only a development page shows it; a production
 * page logs the failure alone, and the backend log names the cause.
 * @param {string} failure What failed, or an empty string when nothing did.
 * @param {string} hint What the developer should check.
 */
const logSessionProblem = (failure, hint) => {
  if (app.isDevMode) {
    console.error(failure ? `${failure}. ${hint}` : hint);
  } else if (failure) {
    console.error(`${failure}.`);
  }
};

/**
 * Check if the backend is disabled.
 *
 * @returns True if the backend is disabled, false otherwise.
 */
export const isBackendDisabled = () => {
  const cookie = document.cookie
    .split("; ")
    .find((row) => row.startsWith("backend-enabled="));
  return cookie !== undefined && cookie.split("=")[1] === "false";
};

/**
 * Create a socket without starting its namespace or hydration events.
 *
 * The URL carries no token: the token rides in the CONNECT packet's auth
 * payload, so proxies and access logs never record it.
 * @param endpoint The backend URL.
 * @param transports The configured transports.
 * @returns The disconnected socket.
 */
const createSocket = (endpoint, transports) => {
  const socket = io(endpoint.href, {
    path: endpoint.pathname,
    transports,
    protocols: [env.REFLEX_VERSION],
    autoUnref: false,
    autoConnect: false,
    withCredentials: true,
    reconnection: false,
  });
  limitEventSize(socket);
  return socket;
};

let warmSocket = null;
let cancelWarmup = () => {};
let socketStarted = false;

/** Close an unclaimed transport and remove its cleanup handlers. */
const discardWarmSocket = () => {
  const socket = warmSocket;
  warmSocket = null;
  cancelWarmup();
  socket?.disconnect();
};

// Start only the transport while React is still preparing to mount. The
// namespace stays disconnected until connect() installs all its handlers.
// Defer past module evaluation because context.js imports this module too.
if (typeof window !== "undefined") {
  queueMicrotask(() => {
    if (
      socketStarted ||
      Object.keys(app.initialState ?? {}).length <= 1 ||
      isBackendDisabled() ||
      document.visibilityState === "hidden"
    ) {
      return;
    }
    try {
      // A cold transport would capture cookies before the shared session lock.
      if (
        !(Number(localStore().getItem(sessionRefreshStorageKey())) > Date.now())
      ) {
        return;
      }
      warmSocket = createSocket(getBackendURL(EVENTURL), [env.TRANSPORT]);
    } catch {
      // Speculative setup may fail (for example, blocked session storage).
      // The normal connection path will report failures when the app mounts.
      return;
    }
    const timeout = setTimeout(discardWarmSocket, 10000);
    window.addEventListener("pagehide", discardWarmSocket);
    cancelWarmup = () => {
      clearTimeout(timeout);
      window.removeEventListener("pagehide", discardWarmSocket);
    };
    warmSocket.io.open((error) => {
      if (error) discardWarmSocket();
    });
  });
}

if (import.meta.hot) {
  import.meta.hot.dispose(() => {
    socketStarted = true;
    discardWarmSocket();
  });
}

/**
 * Determine if any event in the event queue is stateful.
 *
 * @returns True if there's any event that requires state and False if none of them do.
 */
export const isStateful = () => {
  if (event_queue.length === 0) {
    return false;
  }
  return event_queue.some(isStatefulEvent);
};

/** Append nested events to an output array in depth-first order. */
const appendEvents = (events, normalized) => {
  for (const event of events) {
    if (Array.isArray(event)) {
      appendEvents(event, normalized);
    } else if (event !== undefined && event !== null) {
      normalized.push(event);
    }
  }
};

/**
 * Flatten event lists and discard empty event values.
 * @param events Events or nested event lists.
 * @returns A flat array of events in depth-first order.
 */
const normalizeEvents = (events) => {
  const normalized = [];
  appendEvents(events, normalized);
  return normalized;
};

/**
 * Whether an event is handled by the backend.
 * @param event The event.
 * @returns True if the event is for a backend event handler.
 */
const isStatefulEvent = (event) =>
  typeof event?.name === "string" &&
  (event.name.startsWith("reflex___state") ||
    event.name === SYNC_LOCAL_STORAGE);

/**
 * Whether a value is a plain object (not an array, Date or class instance).
 * @param value The value to check.
 * @returns True if the value is a plain object.
 */
const isPlainObject = (value) => {
  if (typeof value !== "object" || value === null) {
    return false;
  }
  const proto = Object.getPrototypeOf(value);
  return proto === Object.prototype || proto === null;
};

/**
 * Structurally share the parts of next that deep-equal prev.
 *
 * Plain objects and arrays whose contents are unchanged keep the identity of
 * the previous value, so memoized components and caches keyed on identity
 * still hit. Any other value is taken from next as is.
 * @param prev The previous value.
 * @param next The new value.
 * @returns prev if deep-equal to next, otherwise next with unchanged parts shared from prev.
 */
const replaceEqualDeep = (prev, next) => {
  // Object.is, unlike ===, tells -0 from 0 and treats NaN as equal to itself.
  if (Object.is(prev, next)) {
    return prev;
  }
  if (Array.isArray(prev) && Array.isArray(next)) {
    // Allocate only once an element differs; until then prev is the result.
    let out;
    for (let i = 0; i < next.length; i++) {
      const value = replaceEqualDeep(prev[i], next[i]);
      if (out === undefined && !Object.is(value, prev[i])) {
        out = prev.slice(0, i);
      }
      out?.push(value);
    }
    if (out !== undefined) {
      return out;
    }
    return prev.length === next.length ? prev : prev.slice(0, next.length);
  }
  if (isPlainObject(prev) && isPlainObject(next)) {
    const keys = Object.keys(next);
    /** @type {Record<string, any>} */
    let out;
    // Spreading next keeps a JSON "__proto__" key an own data property, so the
    // assignments below never hit the prototype setter.
    const copyPrefix = (end) => {
      out = { ...next };
      for (let j = 0; j < end; j++) {
        out[keys[j]] = prev[keys[j]];
      }
    };
    for (let i = 0; i < keys.length; i++) {
      const key = keys[i];
      if (!Object.hasOwn(prev, key)) {
        if (out === undefined) {
          copyPrefix(i);
        }
        continue;
      }
      const value = replaceEqualDeep(prev[key], next[key]);
      if (out === undefined && !Object.is(value, prev[key])) {
        copyPrefix(i);
      }
      if (out !== undefined) {
        out[key] = value;
      }
    }
    if (out !== undefined) {
      return out;
    }
    // Mappings render in key order, so prev is only reused with the same keys
    // in the same order.
    const prevKeys = Object.keys(prev);
    if (
      prevKeys.length === keys.length &&
      prevKeys.every((key, i) => key === keys[i])
    ) {
      return prev;
    }
    // Keys were removed or reordered; every remaining value is unchanged.
    copyPrefix(keys.length);
    return out;
  }
  return next;
};

/**
 * Pair the plain objects and arrays a decoded value reaches with the previous
 * values they are first reached at.
 *
 * A pair is marked equal when its keys, in order, and its other values match
 * the previous value's, and each object it holds was paired with the previous
 * value's object under the same key, or already results in it; settleDecoded
 * then clears the mark of every pair that holds an unequal one.
 * @param prev The previous value.
 * @param next The decoded value.
 * @param pairs The pairs of the update so far, keyed by the decoded objects.
 * @param fresh The pairs this substate's delta adds, which it settles.
 * @returns The pair of next, or undefined if next is no plain object or array.
 */
const pairDecoded = (prev, next, pairs, fresh) => {
  const isArray = Array.isArray(next);
  if (!isArray && !isPlainObject(next)) {
    return undefined;
  }
  let pair = pairs.get(next);
  if (pair !== undefined) {
    return pair;
  }
  const keys = isArray ? undefined : Object.keys(next);
  const sameKind = isArray ? Array.isArray(prev) : isPlainObject(prev);
  let equal = sameKind;
  if (equal && isArray) {
    equal = prev.length === next.length;
  } else if (equal) {
    const prevKeys = Object.keys(prev);
    equal =
      prevKeys.length === keys.length &&
      prevKeys.every((key, i) => key === keys[i]);
  }
  pair = {
    prev,
    next,
    equal,
    // Whether an unequal pair results in next itself, see settleDecoded.
    ownResult: true,
    result: undefined,
    // The pairs of the objects next holds, under childKeys, and of those
    // holding next.
    children: [],
    childKeys: [],
    parents: [],
  };
  // Registered before its contents, so a cycle leads back to this pair.
  pairs.set(next, pair);
  fresh.push(pair);
  const length = isArray ? next.length : keys.length;
  for (let i = 0; i < length; i++) {
    const key = isArray ? i : keys[i];
    const prevValue =
      sameKind && Object.hasOwn(prev, key) ? prev[key] : undefined;
    const child = pairDecoded(prevValue, next[key], pairs, fresh);
    if (child === undefined) {
      pair.equal &&= Object.is(prevValue, next[key]);
      continue;
    }
    pair.children.push(child);
    pair.childKeys.push(key);
    if (child.result === undefined) {
      pair.equal &&= child.prev === prevValue;
      child.parents.push(pair);
    } else {
      // Settled by an earlier substate of the update.
      pair.equal &&= child.result === prevValue;
    }
  }
  return pair;
};

/**
 * Settle the result of every pair a substate's decoded delta added.
 *
 * An equal pair results in its previous value. Any other pair results in its
 * decoded object itself while every object it holds does as well, or else in
 * a copy holding their results, so every place that holds one decoded object,
 * on a cycle too, holds its one result.
 * @param fresh The pairs to settle, holding only pairs settled or among them.
 */
const settleDecoded = (fresh) => {
  // A pair holding an unequal pair is unequal itself.
  const unequal = [];
  for (const pair of fresh) {
    if (!pair.equal) {
      unequal.push(pair);
    }
  }
  for (let i = 0; i < unequal.length; i++) {
    for (const parent of unequal[i].parents) {
      if (parent.equal) {
        parent.equal = false;
        unequal.push(parent);
      }
    }
  }
  // A pair holding an object whose result is another object is copied, and so
  // is every unequal pair holding a copied one. Of the pairs settled here, only
  // the equal ones have a result yet.
  const copied = [];
  for (const pair of unequal) {
    if (
      pair.children.some((child) =>
        child.result === undefined
          ? child.equal && child.prev !== child.next
          : child.result !== child.next,
      )
    ) {
      pair.ownResult = false;
      copied.push(pair);
    }
  }
  for (let i = 0; i < copied.length; i++) {
    for (const parent of copied[i].parents) {
      if (!parent.equal && parent.ownResult) {
        parent.ownResult = false;
        copied.push(parent);
      }
    }
  }
  for (const pair of fresh) {
    if (pair.equal) {
      pair.result = pair.prev;
    } else if (pair.ownResult) {
      pair.result = pair.next;
    } else {
      // Spreading next keeps a JSON "__proto__" key an own data property, so
      // the assignments below never hit the prototype setter.
      pair.result = Array.isArray(pair.next)
        ? pair.next.slice()
        : { ...pair.next };
    }
  }
  for (const { result, children, childKeys } of copied) {
    for (let i = 0; i < children.length; i++) {
      result[childKeys[i]] = children[i].result;
    }
  }
};

/**
 * Structurally share the values of a substate's decoded delta with its state.
 *
 * A decoded update may hold one object in several places, in one substate or
 * several, or contain cycles. Each of its objects gets one result, which every
 * place holding it holds: the previous value it is first reached at if it,
 * with everything it reaches, deep-equals that value, else the object itself
 * or a copy that shares what is unchanged. An object an earlier substate of
 * the update reached keeps the result it got there.
 * @param state The substate's state.
 * @param delta The substate's decoded delta.
 * @param pairs The pairs of the update so far, which gain the delta's objects.
 */
const shareDecoded = (state, delta, pairs) => {
  const fresh = [];
  for (const key in delta) {
    const prev = Object.hasOwn(state, key) ? state[key] : undefined;
    pairDecoded(prev, delta[key], pairs, fresh);
  }
  settleDecoded(fresh);
};

// The pairs of each decoded update, keyed by its substate deltas, which share
// them; see dispatchDelta.
const decodedDeltas = new WeakMap();

/**
 * Apply a delta to the state.
 *
 * Unchanged values keep their previous identity, and a delta that changes
 * nothing returns the same state object so useReducer skips the render.
 * @param state The state to apply the delta to.
 * @param delta The delta to apply.
 * @returns The new state, or state itself if nothing changed.
 */
export const applyDelta = (state, delta) => {
  const pairs = decodedDeltas.get(delta);
  if (pairs !== undefined) {
    shareDecoded(state, delta, pairs);
  }
  let out;
  for (const key in delta) {
    const own = Object.hasOwn(state, key);
    const next = delta[key];
    const value =
      pairs !== undefined
        ? (pairs.get(next)?.result ?? next)
        : own
          ? replaceEqualDeep(state[key], next)
          : next;
    if (!own || !Object.is(value, state[key])) {
      out ??= { ...state };
      out[key] = value;
    }
  }
  return out ?? state;
};

/**
 * Dispatch each substate's delta of a received update.
 *
 * The substates a decoder lists as sharing objects share one set of pairs, so
 * an object several of them hold gets one result in all of them. Every other
 * substate is compared structurally.
 * @param dispatch The dispatch functions, keyed by substate.
 * @param delta The update's delta, keyed by substate.
 * @param shared The decoded update's `shared_substates`, if any.
 */
const dispatchDelta = (dispatch, delta, shared) => {
  const pairs = shared?.length ? new Map() : undefined;
  for (const substate in delta) {
    if (pairs !== undefined && shared.includes(substate)) {
      decodedDeltas.set(delta[substate], pairs);
    } else {
      // A delta a decoder hands out again keeps no pairs of an earlier update.
      decodedDeltas.delete(delta[substate]);
    }
    dispatch[substate](delta[substate]);
  }
};

/**
 * Evaluate a dynamic component.
 * @param component The component to evaluate.
 * @returns The evaluated component.
 */
export const evalReactComponent = async (component) => {
  if (!window.React && window.__reflex) {
    window.React = window.__reflex.react;
  }
  // The library list is always on the first line of the generated module.
  const marker = "//__reflex_evaluate:";
  if (component.startsWith(marker)) {
    const libraries = component.slice(marker.length, component.indexOf("\n"));
    await window.__reflex_load?.(JSON.parse(libraries));
  }
  const encodedJs = encodeURIComponent(component);
  const dataUri = "data:text/javascript;charset=utf-8," + encodedJs;
  const module = await import(/* @vite-ignore */ dataUri);
  return module.default;
};

/**
 * Only Queue and process events when websocket connection exists.
 * @param event The event to queue.
 * @param socket The socket object to send the event on.
 * @param navigate The navigate function from React Router
 * @param params The params object from React Router
 *
 * @returns Adds event to queue and processes it if websocket exits, does nothing otherwise.
 */
export const queueEventIfSocketExists = async (
  events,
  socket,
  navigate,
  params,
) => {
  if (!socket) {
    return;
  }
  await queueEvents(events, socket, false, navigate, params);
};

/**
 * Check if a string is a valid HTTP URL.
 * @param string The string to check.
 *
 * @returns The URL object if valid, undefined otherwise.
 * */
function urlFrom(string) {
  try {
    return new URL(string);
  } catch {
    return undefined;
  }
}

// Schemes that run code in the page when navigated to.
const SCRIPT_SCHEMES = ["javascript:", "vbscript:"];
// A redirect also refuses data: urls, which render attacker content; a
// download needs them for inline data.
const BLOCKED_SCHEMES = {
  _redirect: new Set([...SCRIPT_SCHEMES, "data:"]),
  _download: new Set(SCRIPT_SCHEMES),
};

// A relative url takes the scheme of the http(s) page it resolves against,
// which no event refuses, and http and https bases parse a url alike, so this
// base gives the verdict the page's own would without reading the document.
const RELATIVE_URL_BASE = "http://relative.invalid/";

/**
 * Check whether an event may navigate to a url, logging when it may not.
 *
 * Resolves the url as the browser will, so a relative path keeps the page's
 * scheme and a url that still fails to parse is refused: the browser cannot
 * navigate to it either, and its scheme cannot be read.
 * @param {string} eventName The event navigating, a key of BLOCKED_SCHEMES.
 * @param {string} string The url the event navigates to.
 *
 * @returns {boolean} True when the url is invalid or has a scheme the event refuses.
 */
function isBlockedUrl(eventName, string) {
  let protocol;
  try {
    ({ protocol } = new URL(string, RELATIVE_URL_BASE));
  } catch {
    console.error(`Blocked ${eventName} with an invalid url.`);
    return true;
  }
  if (BLOCKED_SCHEMES[eventName].has(protocol)) {
    console.error(`Blocked ${eventName} with a ${protocol} url.`);
    return true;
  }
  return false;
}

/**
 * Run server-provided JavaScript with this module's exports in scope.
 *
 * Callback strings and `rx.call_script` code reference helpers compiled
 * pages import from here (`ReflexEvent`, `pyMod`, `isTrue`, ...), and apps
 * written against the former direct eval also use `socket`, `navigate`,
 * `params` and `token`. A direct eval would see them, but it also stops the
 * minifier from mangling every name in the chunk that holds it, so the code
 * is compiled with the Function constructor and those names are passed in as
 * parameters. The eval inside the body still runs the code as a strict
 * script, so statements keep their completion value.
 *
 * Compiled on first use: a Content Security Policy without `unsafe-eval`
 * rejects the Function constructor, and apps that never send scripts must
 * still load.
 *
 * @param code The JavaScript source to run.
 * @param addEvents The late-bound event dispatcher for this call.
 * @param socket The socket object to send events on.
 * @param navigate The navigate function from useNavigate.
 * @param params The params object from useParams.
 * @returns The completion value of the script.
 */
let evalInScope;
const runScript = (code, addEvents, socket, navigate, params) => {
  evalInScope ??= new Function(
    ...Object.keys(stateExports),
    "addEvents",
    "socket",
    "navigate",
    "params",
    "token",
    "code",
    '"use strict"; return eval(code);',
  );
  return evalInScope(
    ...Object.values(stateExports),
    addEvents,
    socket,
    navigate,
    params,
    token,
    code,
  );
};

/**
 * Invoke an event's result callback, if it declared one.
 *
 * The callback arrives as a string built by ``format_queue_events``, which
 * references ``addEvents`` and ``ReflexEvent``; ``runScript`` provides them.
 * @param event The event whose callback to run.
 * @param eval_result The value to pass to the callback, awaited if thenable.
 * @param socket The socket object to send events on.
 * @param navigate The navigate function from useNavigate.
 * @param params The params object from useParams.
 */
const applyResultCallback = async (
  event,
  eval_result,
  socket,
  navigate,
  params,
) => {
  if (!event.payload.callback) {
    return;
  }
  // User code dispatches through addEvents like compiled event triggers do;
  // late-bound so a remounted EventLoopProvider is picked up.
  const addEvents = (...args) => eventLoop.addEvents(...args);
  const final_result =
    !!eval_result && typeof eval_result.then === "function"
      ? await eval_result
      : eval_result;
  const callback =
    typeof event.payload.callback === "string"
      ? runScript(event.payload.callback, addEvents, socket, navigate, params)
      : event.payload.callback;
  callback(final_result);
};

/**
 * Run the script of a _call_script or _call_function event.
 * @param event The event whose script to run.
 * @param socket The socket object to send events on.
 * @param navigate The navigate function from useNavigate.
 * @param params The params object from useParams.
 * @returns The script's completion value, or the function's return value.
 */
const runEventScript = (event, socket, navigate, params) => {
  // User code dispatches through addEvents like compiled event triggers do;
  // late-bound so a remounted EventLoopProvider is picked up.
  const addEvents = (...args) => eventLoop.addEvents(...args);
  if (event.name === "_call_script") {
    return runScript(
      event.payload.javascript_code,
      addEvents,
      socket,
      navigate,
      params,
    );
  }
  const fn =
    typeof event.payload.function === "string"
      ? runScript(event.payload.function, addEvents, socket, navigate, params)
      : event.payload.function;
  return fn();
};

// The most characters of an error's name, message or stack sent to the
// backend: a longer error would not fit in one message, and the server would
// drop the connection instead of raising it.
const MAX_ERROR_TEXT = 4000;

/**
 * Cut a text about an error a script threw to at most MAX_ERROR_TEXT characters.
 * @param {string} text The text.
 * @returns {string} The text, cut and ended with an ellipsis when too long.
 */
const clipErrorText = (text) =>
  text.length > MAX_ERROR_TEXT ? `${text.slice(0, MAX_ERROR_TEXT - 1)}…` : text;

/**
 * Describe an error a script threw, for the backend that awaits its result.
 *
 * Reading the thrown value can throw as well (a getter that throws, a revoked
 * Proxy, an object without a prototype that String() rejects). The backend
 * still gets an error then, or it would wait for its timeout.
 * @param error The thrown value, which need not be an Error.
 * @returns The error's name, message and stack, each cut to MAX_ERROR_TEXT
 *   characters.
 */
const describeScriptError = (error) => {
  try {
    return {
      name: clipErrorText(String(error?.name ?? "Error")),
      message: clipErrorText(
        String(error instanceof Error ? error.message : error),
      ),
      stack: clipErrorText(String(error?.stack ?? "")),
    };
  } catch {
    return { name: "Error", message: UNDESCRIBABLE_ERROR, stack: "" };
  }
};

/**
 * Whether a value is a DOM node or a window, of this page or of an iframe.
 *
 * An iframe's nodes are instances of the iframe's own Node, not this page's,
 * so ``instanceof`` misses them. The nodeType getter of Node accepts a node of
 * any frame and throws for anything else, so data that merely has a nodeType
 * field is not taken for a node. A window is this page's or one of its
 * frames', compared by identity; any other refers to itself, so serializing
 * it fails anyway. None of this runs the value's own code (getters, a
 * ``Symbol.toStringTag``): that belongs to the script and runs once, when the
 * result is serialized.
 * @param item A value inside the script's result.
 * @returns True for a DOM node or a window.
 */
const isNodeOrWindow = (item) => {
  if (typeof item !== "object" || item === null) return false;
  if (item === globalThis || Array.prototype.includes.call(frames, item)) {
    return true;
  }
  if (!("nodeType" in item)) return false;
  const { get } = /** @type {{ get: () => number }} */ (
    Object.getOwnPropertyDescriptor(Node.prototype, "nodeType")
  );
  try {
    get.call(item);
    return true;
  } catch {
    return false;
  }
};

/**
 * Serialize a script's result as UTF-8 JSON for the backend that awaits it.
 *
 * ``undefined`` is sent as ``null``. A DOM node or a window would arrive as
 * an empty object, so it is rejected instead, like a value JSON cannot carry.
 * The bytes travel as a binary attachment of the message, so the JSON is not
 * escaped again inside it.
 * @param value The script's result.
 * @returns The result as UTF-8 JSON.
 */
const serializeScriptResult = (value) => {
  const json = JSON.stringify(value ?? null, (_key, item) => {
    if (isNodeOrWindow(item)) {
      throw new TypeError(
        "The script returned a DOM node or window, which JSON cannot carry; return the data you need from it instead.",
      );
    }
    return item;
  });
  if (json === undefined) {
    throw new TypeError(
      `The script returned a ${typeof value}, which JSON cannot carry; return plain data (objects, arrays, strings, numbers, booleans or null) instead.`,
    );
  }
  return new TextEncoder().encode(json);
};

/**
 * Check that a result's JSON fits in one message to the backend.
 *
 * The server drops a transport whose frame exceeds the limit its handshake
 * announced, and the result would be lost. A websocket carries the bytes in
 * one binary frame. Polling carries them base64-encoded behind a
 * one-character marker, in a request body that also holds the message
 * referring to them when the two are queued together.
 * @param outcome The request id and the result as UTF-8 JSON.
 * @param socket The connected socket that sends it.
 */
const checkResultSize = (outcome, socket) => {
  // Reads socket.io-client internals: engine._maxPayload, the packet encoder
  // and engine.transport.name. A wrong budget drops the connection and the
  // backend raises TimeoutError; the real-socket cases in run_script.test.js
  // fail when a socket.io-client upgrade moves them.
  const { encoder, engine } = socket.io;
  let maxBytes = engine._maxPayload;
  if (engine.transport.name !== "websocket") {
    // The message as socket.emit encodes it: an EVENT packet (type 2) with a
    // placeholder for the bytes.
    const [message] = encoder.encode({
      type: 2,
      nsp: socket.nsp,
      data: [RESULT_EVENT, outcome],
    });
    // Its Engine.IO message type, the separator and the marker take 3 bytes.
    maxBytes =
      3 * Math.floor((maxBytes - 3 - frameSize(message, "polling")) / 4);
  }
  const { json } = outcome;
  if (json.byteLength > maxBytes) {
    throw new RangeError(
      `The script returned ${json.byteLength} bytes of JSON, more than the ${maxBytes} a message to the backend can carry; return less data, or raise REFLEX_SOCKET_MAX_HTTP_BUFFER_SIZE on the backend.`,
    );
  }
};

/**
 * Report an event the socket did not send because it is too large.
 *
 * The server would drop the transport without a word to either side, and the
 * event would be lost. It is logged, shown to the user and, unless it is such
 * a report itself, reported to the backend instead.
 * @param event The event as it was sent.
 * @param size The size of its message, as messageSize measures it.
 * @param unit The unit messageSize measured it in.
 * @param max The limit the server announced.
 * @returns The error to fail the send with.
 */
const reportEventTooLarge = (event, { size, unit, max }) => {
  const error = new RangeError(
    `The event ${event.name} is too large to send (${size} of the ${max} ${unit} the backend accepts in one message). Send less data, upload files with rx.upload, or raise REFLEX_SOCKET_MAX_HTTP_BUFFER_SIZE on the backend.`,
  );
  console.error(error.message);
  showError(
    refs.__toast,
    "The data is too large to send.",
    app.isDevMode
      ? error.message
      : "Send less data at once, or contact the website administrator.",
    "event_too_large",
  );
  // A report of this error that is itself too large would report itself
  // again, forever.
  if (event.name !== `${app.exception_state_name}.handle_frontend_exception`) {
    window.onerror?.(error.message, null, null, null, error);
  }
  return error;
};

/**
 * Run a script the backend awaits and send its result, or its error, back.
 *
 * The script runs before this returns; its result is awaited and sent after,
 * so a script waiting on the user does not hold up the event queue.
 * @param socket The socket object to send the result on.
 * @param rid The request id the backend awaits the result under.
 * @param run Runs the script and returns its result.
 */
const sendScriptResult = async (socket, rid, run) => {
  let outcome;
  try {
    const value = await run();
    try {
      const json = serializeScriptResult(value);
      if (!socket.connected) {
        // The limit is the next connection's, known once it connects.
        await new Promise((resolve) => socket.once("connect", resolve));
      }
      outcome = { rid, json };
      checkResultSize(outcome, socket);
    } catch (e) {
      outcome = {
        rid,
        error: { ...describeScriptError(e), kind: SERIALIZATION_ERROR_KIND },
      };
    }
  } catch (e) {
    outcome = { rid, error: describeScriptError(e) };
  }
  // Buffered by socket.io while disconnected, and sent once it reconnects.
  socket?.emit(RESULT_EVENT, outcome);
};

/**
 * Build the update_vars_internal event for a synced localStorage var.
 *
 * The value is read when the event is sent, so it and the write count recorded
 * with it come from the same moment.
 * @param payload The storage name and the state keys of the vars that use it.
 * @returns The update_vars_internal event.
 */
const syncLocalStorageEvent = ({ key, state_keys }) => {
  const value = localStore().getItem(key);
  return ReflexEvent(`${app.state_name}.${UPDATE_VARS_INTERNAL}`, {
    vars: Object.fromEntries(
      state_keys.map((state_key) => [
        state_key,
        value ?? storageDefault(state_key),
      ]),
    ),
  });
};

/**
 * Get the compiled default of a browser storage var.
 *
 * A removed storage key resets its vars to their defaults, as a page load does.
 * @param state_key The state key of the browser storage var.
 * @returns The default value.
 */
const storageDefault = (state_key) => {
  const dot = state_key.lastIndexOf(".");
  return app.initialState[state_key.slice(0, dot)][state_key.slice(dot + 1)];
};

/**
 * Decode a data: url into a Blob, as fetch does.
 *
 * The data is decoded here because a connect-src policy can block fetching a
 * data: url.
 * @param href The serialized data: url, which contains a comma.
 * @returns The decoded Blob.
 */
const dataUrlToBlob = (href) => {
  const [url] = href.split("#", 1);
  const comma = url.indexOf(",");
  const meta = url.slice(5, comma);
  let type = meta.replace(/;\s*base64\s*$/i, "");
  const base64 = type !== meta;
  // A data: url without a media type is text/plain, as fetch decodes it.
  if (!type) type = "text/plain;charset=US-ASCII";
  else if (type.startsWith(";")) type = "text/plain" + type;
  // href is serialized ascii, so each percent-decoded char is one byte. "%u"
  // stays literal, so unescape decodes only %XX escapes.
  let raw = unescape(url.slice(comma + 1).replace(/%u/g, "%25u"));
  if (base64) raw = atob(raw);
  const bytes = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
  return new Blob([bytes], { type });
};

/**
 * Handle frontend event or send the event to the backend via Websocket.
 * @param event The event to send.
 * @param socket The socket object to send the event on.
 * @param navigate The navigate function from useNavigate
 * @param params The params object from useParams
 */
export const applyEvent = async (event, socket, navigate, params) => {
  // User code dispatches through addEvents like compiled event triggers do;
  // late-bound so a remounted EventLoopProvider is picked up.
  const addEvents = (...args) => eventLoop.addEvents(...args);
  // Handle special events
  if (event.name === "_redirect") {
    if ((event.payload.path ?? undefined) === undefined) {
      return;
    }
    if (isBlockedUrl(event.name, event.payload.path)) {
      return;
    }
    if (event.payload.external) {
      window.open(
        event.payload.path,
        "_blank",
        "noopener" + (event.payload.popup ? ",popup" : ""),
      );
      return;
    }
    const url = urlFrom(event.payload.path);
    let pathname = event.payload.path;
    if (url) {
      if (url.host !== window.location.host) {
        // External URL
        window.location.assign(event.payload.path);
        return;
      } else {
        pathname = url.pathname + url.search + url.hash;
      }
    }
    if (event.payload.replace) {
      navigate(pathname, { replace: true });
    } else {
      navigate(pathname);
    }
    return;
  }

  if (event.name === "_remove_cookie") {
    cookies.remove(event.payload.key, { ...event.payload.options });
    void queueEventIfSocketExists(
      app.initialEvents(),
      socket,
      navigate,
      params,
    );
    return;
  }

  if (event.name === "_clear_local_storage") {
    localStore().clear();
    void queueEventIfSocketExists(
      app.initialEvents(),
      socket,
      navigate,
      params,
    );
    return;
  }

  if (event.name === "_remove_local_storage") {
    localStore().removeItem(event.payload.key);
    void queueEventIfSocketExists(
      app.initialEvents(),
      socket,
      navigate,
      params,
    );
    return;
  }

  if (event.name === "_clear_session_storage") {
    sessionStore().clear();
    void queueEventIfSocketExists(
      app.initialEvents(),
      socket,
      navigate,
      params,
    );
    return;
  }

  if (event.name === "_remove_session_storage") {
    sessionStore().removeItem(event.payload.key);
    void queueEventIfSocketExists(
      app.initialEvents(),
      socket,
      navigate,
      params,
    );
    return;
  }

  if (event.name === "_download") {
    const url = event.payload.url;
    // The backend resolves the upload urls it can; one it sends as source
    // text depends on a frontend value, and that text is no url to click.
    if (typeof url === "string" && url.includes("getBackendURL(env.")) {
      console.error(
        "Blocked _download of an upload url the backend could not resolve.",
      );
      return;
    }
    const a = document.createElement("a");
    a.hidden = true;
    a.href = url;
    if (isBlockedUrl(event.name, a.href)) {
      return;
    }
    a.download = event.payload.filename;
    // iOS WebKit ignores the download attribute of data: urls and only shows
    // the file, so save inline data through a blob: url instead. A data: url
    // without a comma before its fragment is invalid and stays as it is.
    if (/^data:[^,#]*,/.test(a.href)) {
      a.href = URL.createObjectURL(dataUrlToBlob(a.href));
      // A blob: url names the file after its uuid, so use the name that
      // Chromium gives a data: url.
      a.download ||= "download";
      // Release the blob url after one minute.
      setTimeout(() => URL.revokeObjectURL(a.href), 60000);
    }
    document.body.appendChild(a);
    a.click();
    a.remove();
    return;
  }

  if (event.name === "_set_focus") {
    const ref = resolveRef(event.payload);
    const current = ref?.current;
    if (current === undefined || current?.focus === undefined) {
      console.error(
        `No element found for ${event.payload.id ?? event.payload.ref} in _set_focus`,
      );
    } else {
      current.focus();
    }
    return;
  }

  if (event.name === "_blur_focus") {
    const ref = resolveRef(event.payload);
    const current = ref?.current;
    if (current === undefined || current?.blur === undefined) {
      console.error(
        `No element found for ${event.payload.id ?? event.payload.ref} in _blur_focus`,
      );
    } else {
      current.blur();
    }
    return;
  }

  if (event.name === "_dispatch_value") {
    // A speculative update, shown until the backend sends the var.
    const dispatchSubstate = eventLoop.dispatch[event.payload.state];
    if (dispatchSubstate === undefined) {
      console.warn(
        `No state ${event.payload.state} is mounted to dispatch a value to.`,
      );
    } else {
      dispatchSubstate(event.payload.delta);
    }
    return;
  }

  if (event.name === "_set_value") {
    const current = resolveRef(event.payload)?.current;
    if (current) {
      current.value = event.payload.value;
    }
    return;
  }

  // Backend reads and writes go to the shared store directly, so a var that no
  // component renders is still reachable.
  if (event.name === "_client_state_set") {
    setClientState(event.payload.var_name, event.payload.value);
    return;
  }

  if (event.name === "_client_state_get") {
    try {
      await applyResultCallback(
        event,
        getClientState(event.payload.var_name),
        socket,
        navigate,
        params,
      );
    } catch (e) {
      console.log("_client_state_get", e);
      if (window?.onerror) {
        window.onerror(e.message, null, null, null, e);
      }
    }
    return;
  }

  if (event.name === "_call_script" || event.name === "_call_function") {
    if (event.payload.rid) {
      // The backend awaits the result: an error is its to handle.
      void sendScriptResult(socket, event.payload.rid, () =>
        runEventScript(event, socket, navigate, params),
      );
      return;
    }
    try {
      await applyResultCallback(
        event,
        runEventScript(event, socket, navigate, params),
        socket,
        navigate,
        params,
      );
    } catch (e) {
      console.log(event.name, e);
      if (window?.onerror) {
        window.onerror(e.message, null, null, null, e);
      }
    }
    return;
  }

  // Send the event to the server.
  if (socket) {
    const routed_event = withRouterData(
      event.name === SYNC_LOCAL_STORAGE
        ? syncLocalStorageEvent(event.payload)
        : event,
      params,
    );
    const stream = event[RESULT_STREAM];
    if (stream !== undefined) {
      routed_event.id = newRequestId();
    }
    // Instrumentation hook (installed by reflex-otel): may add a traceparent.
    window.__reflex_otel?.onEventSend?.(routed_event);
    const sent_event = encodeFormDataArgs(routed_event);
    socket.emit("event", sent_event);
    const tooLarge = sent_event[EVENT_TOO_LARGE];
    if (tooLarge !== undefined) {
      delete sent_event[EVENT_TOO_LARGE];
      const error = reportEventTooLarge(sent_event, tooLarge);
      window.__reflex_otel?.onEventRejected?.(routed_event, error);
      stream?.fail(error);
      return;
    }
    // Only values that left are echoed back.
    recordSentStorageValues(routed_event);
    if (stream !== undefined) {
      // Sent: from here the backend's result records reach the stream by its
      // id. Registered only now (no record can arrive before), so a send that
      // throws leaves the stream on the event for processEvent to fail.
      delete event[RESULT_STREAM];
      registerRequest(routed_event.id, stream);
    }
  }
};

/**
 * Fill in the event's router data from the current location, if missing.
 * @param event The event to send.
 * @param params The params object from useParams
 * @returns The same event, with router_data populated.
 */
const withRouterData = (event, params) => {
  if (
    event.router_data === undefined ||
    Object.keys(event.router_data).length === 0
  ) {
    const loc = locationRef.current ?? window.location;
    // React Router's location (mirrored in locationRef) does not observe direct
    // window.history.pushState/replaceState calls (e.g. via rx.call_script), so
    // read the live query string and hash to keep router_data in sync. The
    // pathname stays basename-relative (from React Router) so the backend's
    // frontend_path prefix is not applied twice. In embed mode the host page's
    // window.location is unrelated to the in-widget memory router, so use the
    // mirrored location there.
    const liveLoc = env.MOUNT_TARGET ? loc : window.location;
    const search = liveLoc.search ?? "";
    const hash = liveLoc.hash ?? "";
    event.router_data = {
      pathname: loc.pathname,
      asPath: loc.pathname + search + hash,
    };
    const query = {
      ...Object.fromEntries(new URLSearchParams(search)),
      ...params.current,
    };
    if (query && Object.keys(query).length > 0) {
      event.router_data.query = query;
    }
  }
  return event;
};

const currentRouteKey = () => {
  const loc = locationRef.current ?? window.location;
  const liveLoc = env.MOUNT_TARGET ? loc : window.location;
  return loc.pathname + (liveLoc.search ?? "");
};

/**
 * Send an event to the server via REST.
 * @param event The current event.
 * @param socket The socket object to send the response event(s) on.
 * @param navigate The navigate function from React Router
 * @param params The params object from React Router
 */
export const applyRestEvent = async (event, socket, navigate, params) => {
  if (event.handler === "uploadFiles") {
    // The compiled event names its extra bound handler args; collect just those
    // so they reach the backend handler (no need to know the reserved keys).
    const extra_args = {};
    for (const name of event.payload.__reflex_event_arg_names ?? []) {
      extra_args[name] = event.payload[name];
    }
    // The helper reserves its cancellation controller before waiting for cookies.
    // Do not await it here: ordinary WebSocket events must keep draining.
    void uploadFiles(
      event.name,
      event.payload.files,
      event.payload.upload_id,
      event.payload.on_upload_progress,
      event.payload.extra_headers,
      extra_args,
      socket,
      refs,
      getBackendURL,
      getToken,
      waitForSession,
      app.isDevMode,
    );
  }
};

/**
 * Resolve a socket reference to the actual socket object.
 * Handles both ref objects ({ current: Socket }) and raw sockets.
 * @param socket Either a ref object or raw socket.
 * @returns The actual socket object.
 */
const resolveSocket = (socket) => {
  return socket?.current ?? socket;
};

/**
 * Apply an event, then settle the result stream it still carries.
 *
 * An event handled without reaching the backend (frontend-only events,
 * uploads) has no results to wait for, so its stream completes once applied,
 * or fails if applying it throws. A sent event no longer carries its stream.
 * @param event The event being applied.
 * @param apply Applies the event.
 */
const applySettlingStream = async (event, apply) => {
  try {
    await apply();
  } catch (error) {
    event[RESULT_STREAM]?.fail(error);
    throw error;
  } finally {
    event[RESULT_STREAM]?.close();
  }
};

/**
 * Queue events to be processed and trigger processing of queue.
 * @param events Array of events to queue.
 * @param socket The socket object to send the event on.
 * @param prepend Whether to place the events at the beginning of the queue.
 * @param navigate The navigate function from React Router
 * @param params The params object from React Router
 */
export const queueEvents = async (
  events,
  socket,
  prepend,
  navigate,
  params,
) => {
  const normalized = normalizeEvents(events);
  if (prepend) {
    event_queue.unshift(...normalized);
  } else {
    for (const event of normalized) {
      if (
        event.name === "_dispatch_value" &&
        event_queue.every(isStatefulEvent)
      ) {
        // A speculative update is shown right away, even before the socket
        // connects, unless frontend events queued before it must run first.
        await applySettlingStream(event, () =>
          applyEvent(event, socket, navigate, params),
        );
      } else {
        event_queue.push(event);
      }
    }
  }
  await processEvent(resolveSocket(socket), navigate, params);
};

/**
 * Process an event off the event queue.
 * @param socket The socket object to send the event on.
 * @param navigate The navigate function from React Router
 * @param params The params object from React Router
 */
export const processEvent = async (socket, navigate, params) => {
  // A connected socket can dispatch without inspecting the queued event types.
  if (
    socket?.waitingForInitialSession ||
    (!socket?.connected && isStateful())
  ) {
    return;
  }

  // Only proceed if we're not already processing an event.
  if (event_queue.length === 0) {
    return;
  }

  // Apply the next event in the queue.
  const event = event_queue.shift();

  try {
    // Process events with handlers via REST and all others via websockets.
    await applySettlingStream(event, () =>
      event.handler
        ? applyRestEvent(event, socket, navigate, params)
        : applyEvent(event, socket, navigate, params),
    );
  } finally {
    // Continue draining queued events even if this dispatch fails.
    if (event_queue.length > 0) {
      await processEvent(socket, navigate, params);
    }
  }
};

/**
 * Reload the page for a new version of the app, restarting the reload cooldown.
 */
const reloadForNewVersion = () => {
  sessionStore().setItem(LAST_RELOADED_KEY, Date.now().toString());
  window.location.reload();
};

/**
 * Show a banner saying a new version is available, with a reload button.
 *
 * Plain DOM rather than a React component: it must show whatever the app
 * renders, and stay up while the page keeps working as well as it can.
 */
const showNewVersionBanner = () => {
  if (document.getElementById(NEW_VERSION_BANNER_ID)) {
    return;
  }
  const banner = document.createElement("div");
  banner.id = NEW_VERSION_BANNER_ID;
  banner.setAttribute("role", "alert");
  banner.style.cssText =
    "position:fixed;top:0;left:0;right:0;z-index:2147483647;display:flex;" +
    "justify-content:center;align-items:center;gap:1rem;padding:0.5rem 1rem;" +
    "background:#1c2024;color:#fff;font:1rem system-ui,sans-serif;";
  banner.append("A new version of this app is available.");
  const button = document.createElement("button");
  button.textContent = "Reload";
  button.style.cssText =
    "padding:0.25rem 0.75rem;border:1px solid #fff;border-radius:4px;" +
    "background:transparent;color:inherit;font:inherit;cursor:pointer;";
  button.onclick = reloadForNewVersion;
  banner.append(button);
  document.body.append(banner);
};

/**
 * Handle the backend reporting that this bundle was compiled for another
 * state tree than the one it runs (sent on connect, see EventNamespace.on_connect).
 *
 * In prod the page reloads once per cooldown window. A mismatch inside the
 * window means the reload landed on the same skew (a cached bundle, or several
 * backend versions behind one load balancer), so a banner with a reload button
 * shows instead and the page never loops. A page the browser denies
 * sessionStorage cannot remember a reload, so it always shows the banner. The app can take over first: a
 * listener on the window's STATE_MISMATCH_WINDOW_EVENT that calls
 * preventDefault() skips both. In dev a backend hot reload can reconnect
 * before Vite serves the rebuilt bundle, so it only warns.
 * @param info The backend's state schema hash and the reload cooldown in ms.
 */
const handleStateMismatch = (info) => {
  const message =
    "This page was built for another version of the app than the backend it " +
    `connected to (state schema ${app.stateSchema}, backend ${info.backend}).`;
  if (app.isDevMode) {
    console.warn(
      message +
        " Reload the page if it stays out of date once the frontend rebuilds.",
    );
    return;
  }
  console.warn(message);
  const event = new CustomEvent(STATE_MISMATCH_WINDOW_EVENT, {
    cancelable: true,
    detail: { frontend: app.stateSchema, backend: info.backend },
  });
  if (!window.dispatchEvent(event)) {
    return;
  }
  const store = sessionStore();
  const last_reload = parseInt(store.getItem(LAST_RELOADED_KEY), 10) || 0;
  // A page without sessionStorage forgets the reload, so it would loop.
  if (
    store !== memoryStores.sessionStorage &&
    Date.now() - last_reload > info.reload_cooldown_ms
  ) {
    reloadForNewVersion();
    return;
  }
  showNewVersionBanner();
};

/**
 * Connect to a websocket and set the handlers.
 * @param socket The socket object to connect.
 * @param dispatch The function to queue state update
 * @param transports The transports to use.
 * @param setConnectErrors The function to update connection error value.
 * @param client_storage The client storage object from context.js
 * @param navigate The navigate function from React Router
 * @param params The params object from React Router
 */
export const connect = async (
  socket,
  dispatch,
  transports,
  setConnectErrors,
  client_storage = {},
  navigate,
  params,
) => {
  // Socket already allocated, just reconnect it if needed.
  if (socket.current) {
    if (!socket.current.connected) {
      await socket.current.reconnect();
    }
    return;
  }

  // Get backend URL object from the endpoint.
  const endpoint = getBackendURL(EVENTURL);
  // The root of the backend the socket reaches, as an http(s) url.
  const backendRoot = new URL(".", endpoint);
  backendRoot.protocol = backendRoot.protocol.replace("ws", "http");
  let bootRoute;

  // The hydrate event rides in the socket.io CONNECT packet, so the backend
  // starts loading state as soon as the namespace connects instead of after
  // an extra round trip for the connect acknowledgement. The keys are read by
  // the backend as CompileVars.CONNECT_AUTH_EVENT, CONNECT_AUTH_STATE_SCHEMA,
  // CONNECT_AUTH_TOKEN, CONNECT_AUTH_PAGE and CONNECT_AUTH_BACKEND_URL; all go
  // along on every (re)connect, since a reconnect can land on another backend
  // version or follow a token change. The token rides here rather than in the
  // URL to stay out of request logs. The backend url is the root of the socket
  // endpoint, which only the browser knows once getBackendURL has swapped in
  // the page's host.
  const bootAuth = (first) => (callback) => {
    const boot_event = withRouterData(app.initialEvents(first)[0], params);
    bootRoute = currentRouteKey();
    recordSentStorageValues(boot_event);
    // Instrumentation hook (installed by reflex-otel): may add a traceparent.
    window.__reflex_otel?.onEventSend?.(boot_event);
    callback({
      event: boot_event,
      state_schema: app.stateSchema,
      token: getToken(),
      page: PAGE_ID,
      backend_url: backendRoot.href,
    });
  };

  // Create the socket, claiming the warmed transport when it uses the same
  // transports. The transport carries no token, so a token change keeps it.
  socketStarted = true;
  // Load the tab's token now: blocked storage then rejects this call instead
  // of throwing from Socket.IO's auth callback when the transport opens.
  getToken();
  if (
    warmSocket &&
    (warmSocket.io.opts.transports.length !== transports.length ||
      transports.some(
        (transport, i) => transport !== warmSocket.io.opts.transports[i],
      ))
  ) {
    discardWarmSocket();
  }
  socket.current = warmSocket ?? createSocket(endpoint, transports);
  warmSocket = null;
  cancelWarmup();
  socket.current.wait_connect = false;
  let firstConnect = true;
  let hasConnected = false;
  let finishBootstrap;
  let reconnectingSession = false;
  let sessionTimer;
  // The abort controller of the exchange in progress, if any.
  let sessionController;
  let resolveSession;
  let rejectSession;
  let sessionFailures = 0;
  // Whether the backend denied the exchange for this page's origin.
  let sessionRejected = false;
  // Whether the backend of this connection did not accept the session cookie,
  // so a reconnect to adopt the cookie's session would reach it again.
  let cookieNotAccepted = false;
  const currentSocket = socket.current;
  const requestSessionRefresh = () => {
    window.clearTimeout(sessionTimer);
    // A denied exchange gets the same answer until the backend reconnects.
    if (sessionRejected) return;
    if (socket.current === currentSocket && currentSocket.connected) {
      currentSocket.emit(SESSION_REFRESH_EVENT);
    }
  };
  // Ask for a new credential once the wait has passed. A browser runs a timer
  // over 2**31 - 1 ms with no delay, so the wait is capped.
  const scheduleSessionRefresh = (
    wait = Number(localStore().getItem(sessionRefreshStorageKey())) -
      Date.now(),
  ) => {
    window.clearTimeout(sessionTimer);
    if (wait > 0) {
      sessionTimer = window.setTimeout(
        requestSessionRefresh,
        Math.min(wait, 2 ** 31 - 1),
      );
    } else {
      requestSessionRefresh();
    }
  };
  const finishSessionExchange = () => {
    resolveSession?.();
    resolveSession = rejectSession = undefined;
    initialSessionExchange = undefined;
  };
  const stopSessionExchange = (preserveReadiness = false) => {
    window.clearTimeout(sessionTimer);
    sessionController?.abort();
    sessionController = undefined;
    if (!preserveReadiness) {
      reconnectingSession = false;
      rejectSession?.(new Error("Session connection closed"));
      resolveSession = rejectSession = undefined;
      initialSessionExchange = undefined;
    }
  };
  const releaseBootstrap = () => {
    finishBootstrap?.();
    finishBootstrap = null;
  };
  socket.current.releaseSessionBootstrap = () => {
    stopSessionExchange();
    releaseBootstrap();
  };
  // Ensure undefined fields in events are sent as null instead of removed
  socket.current.io.encoder.replacer = (k, v) => (v === undefined ? null : v);
  // The server drops a transport whose frame exceeds the limit its handshake
  // announced, so a CONNECT packet (type 0) that carries an oversized hydrate
  // is reported instead of sent. The page stays offline until browser storage
  // shrinks and it reloads: wait_connect stays set, so reconnect() does not
  // rebuild the hydrate.
  const { encoder } = socket.current.io;
  const encode = encoder.encode.bind(encoder);
  encoder.encode = (packet) => {
    const encoded = encode(packet);
    if (packet.type !== 0) {
      return encoded;
    }
    // socket.io-client is pinned; test_hydration_storage.py covers these internals.
    const { engine } = socket.current.io;
    const transport = engine.transport.name;
    const { size, unit } = messageSize(encoded, transport);
    if (size > engine._maxPayload) {
      /** @type {Error & { code?: string }} */
      const error = new Error(
        `Hydration payload (${size} ${unit}) exceeds the server limit (${engine._maxPayload} ${unit}). Reduce browser storage data and reload.`,
      );
      error.code = ERROR_TYPE_HYDRATION_PAYLOAD_TOO_LARGE;
      console.error(error.message);
      setConnectErrors((errors) => [...errors.slice(-9), error]);
      // No connect or disconnect event follows, so free the cold-tab lock here.
      releaseBootstrap();
      socket.current.disconnect();
      return [];
    }
    return encoded;
  };
  socket.current.io.decoder.tryParse = (str) => {
    try {
      return parseJson(str);
    } catch {
      return false;
    }
  };
  // Set up a reconnect helper function
  socket.current.reconnect = async () => {
    if (
      socket.current &&
      !socket.current.connected &&
      !socket.current.wait_connect
    ) {
      socket.current.wait_connect = true;
      const current = socket.current;
      const start = () => {
        if (socket.current !== current) {
          releaseBootstrap();
          return;
        }
        current.auth = bootAuth(firstConnect);
        current.connect();
      };
      const key = sessionStorageKey();
      if (
        window.navigator?.locks &&
        !(Number(localStore().getItem(sessionRefreshStorageKey())) > Date.now())
      ) {
        // Only cold tabs wait. The first socket hydrates while its in-band
        // credential becomes a cookie; the next tab then shares that cookie.
        let granted = false;
        window.navigator.locks
          .request(
            `${key}:session`,
            () =>
              new Promise((resolve) => {
                granted = true;
                finishBootstrap = resolve;
                start();
              }),
          )
          .catch((error) => {
            if (socket.current !== current) return;
            // A browser that denies the page storage denies it the lock too,
            // before the callback runs: connect without waiting for other tabs.
            if (granted) retryConnect(error);
            else start();
          });
      } else {
        start();
      }
    }
  };

  function checkVisibility() {
    if (!socket.current) {
      // The socket was released without stopWatchingVisibility being called.
      // Connecting here would open a socket nothing listens to any more.
      document.removeEventListener("visibilitychange", checkVisibility);
      return;
    }
    if (document.visibilityState === "visible") {
      if (!socket.current.connected) {
        console.log("Socket is disconnected, attempting to reconnect ");
        socket.current.reconnect();
      } else if (!sessionController) {
        // A timer that the browser suspended can be past its refresh time.
        scheduleSessionRefresh();
      }
    }
  }

  const disconnectTrigger = (event) => {
    if (socket.current?.connected) {
      console.log("Disconnect websocket on page navigation");
      socket.current.disconnect();
    }
  };

  const pagehideHandler = (event) => {
    if (!socket.current?.connected) {
      return;
    }
    if (event.persisted) {
      console.log("Disconnect backend before bfcache on navigation");
    } else {
      console.log("Disconnect websocket on pagehide");
    }
    socket.current.disconnect();
  };

  // Unknown substates already reported on this connection.
  const reported_missing_substates = new Set();
  // Failed connection attempts since the last connect, for the retry backoff.
  let failed_attempts = 0;
  // The scheduled retry of the last failed attempt.
  let retry_timer;

  // Once the socket is open, hydrate the page.
  socket.current.on("connect", async () => {
    hasConnected = true;
    if (reconnectingSession) {
      reconnectingSession = false;
      if (!sessionController) finishSessionExchange();
    }
    if (!sessionController) {
      currentSocket.waitingForInitialSession = false;
      releaseBootstrap();
      // The backend can trust this origin after a restart with new settings.
      sessionRejected = false;
      scheduleSessionRefresh();
    }
    firstConnect = false;
    socket.current.wait_connect = false;
    reported_missing_substates.clear();
    failed_attempts = 0;
    window.clearTimeout(retry_timer);
    retry_timer = undefined;
    setConnectErrors([]);
    window.__reflex_otel?.onSocketConnect?.();
    window.addEventListener("pagehide", pagehideHandler);
    window.addEventListener("beforeunload", disconnectTrigger);
    // The connection auth event already loads its route, and every queued
    // on_load loads the route current when it is sent. Keep the last queued
    // on_load, after every navigation's storage update, only if the route
    // changed after the auth event was built.
    let keepOnLoad = bootRoute !== currentRouteKey();
    for (let i = event_queue.length - 1; i >= 0; i--) {
      if (event_queue[i].name !== app.on_load_internal_event) continue;
      if (keepOnLoad) {
        keepOnLoad = false;
      } else {
        event_queue.splice(i, 1)[0][RESULT_STREAM]?.close();
      }
    }
    // Drain any initial events from the queue. One call is the whole drain:
    // processEvent goes on until the queue is empty, or until the socket has
    // dropped again with a stateful event waiting. Looping on the queue length
    // would spin in that second case, since nothing can shrink the queue then.
    await processEvent(socket.current, navigate, params);
  });

  // Record a failed connection attempt and retry it with incremental backoff.
  const retryConnect = (error) => {
    releaseBootstrap();
    socket.current.wait_connect = false;
    failed_attempts = Math.min(failed_attempts + 1, 10);
    setConnectErrors((connectErrors) => [...connectErrors.slice(-9), error]);
    window.clearTimeout(retry_timer);
    retry_timer = window.setTimeout(() => {
      retry_timer = undefined;
      if (socket.current && !socket.current.connected) {
        return socket.current.reconnect();
      }
    }, 200 * failed_attempts); // Incremental backoff
  };

  socket.current.on("connect_error", retryConnect);

  socket.current.on("disconnect", (reason, details) => {
    // Results emitted while disconnected are never delivered.
    failPendingRequests(
      new Error(
        `Disconnected from the backend (${reason}) before the event finished.`,
      ),
    );
    stopSessionExchange(
      reconnectingSession && reason === "io client disconnect",
    );
    // The next connection may reach a backend that accepts the cookie.
    cookieNotAccepted = false;
    releaseBootstrap();
    firstConnect = false;
    // A transport closed before the namespace connected is a failed attempt,
    // e.g. a CONNECT packet over the server or a proxy message size limit.
    if (socket.current.wait_connect) {
      retryConnect(
        new Error(`connection closed before connecting (${reason})`),
      );
      return;
    }
    // A transport error reports connect_error first, which scheduled the retry.
    if (retry_timer !== undefined) {
      return;
    }
    window.__reflex_otel?.onSocketDisconnect?.(reason);
    const try_reconnect =
      reason !== "io server disconnect" && reason !== "io client disconnect";
    window.removeEventListener("beforeunload", disconnectTrigger);
    window.removeEventListener("pagehide", pagehideHandler);
    if (try_reconnect) {
      // Attempt to reconnect transient non-intentional disconnects.
      socket.current.reconnect();
    }
  });

  // Report a failure to process a state update to the backend, so it surfaces
  // in the terminal logs instead of only in the browser console.
  const reportStateUpdateError = (error) => {
    console.error("Error processing state update:", error);
    socket.current?.emit(CLIENT_ERROR_EVENT, {
      message: error?.message || String(error),
      error_type: ERROR_TYPE_STATE_UPDATE,
    });
  };

  // Warn about unknown substates and surface them in the backend terminal
  // logs, once per substate per connection.
  const reportUnknownSubstates = (substates) => {
    const unreported = substates.filter(
      (substate) => !reported_missing_substates.has(substate),
    );
    if (unreported.length === 0) {
      return;
    }
    for (const substate of unreported) {
      reported_missing_substates.add(substate);
    }
    const errorMsg = `Skipping state update for unknown substate(s): no dispatch function for "${unreported.join(
      '", "',
    )}". Try refreshing the page or clearing your browser cache. This usually indicates a mismatch between frontend and backend state definitions. If you are the developer of this app, rebuild the frontend and check that api_url is correct.`;
    console.warn(errorMsg);
    socket.current.emit(CLIENT_ERROR_EVENT, {
      message: errorMsg,
      substate: unreported.join(", "),
      error_type: ERROR_TYPE_DISPATCH_MISSING,
    });
  };

  // Drop and report substates without a dispatch function. Only a mismatched
  // delta is copied; the received update is not mutated.
  const withoutUnknownSubstates = (delta) => {
    let unknown;
    for (const substate in delta) {
      if (typeof dispatch[substate] !== "function") {
        unknown ??= [];
        unknown.push(substate);
      }
    }
    if (unknown === undefined) {
      return delta;
    }
    reportUnknownSubstates(unknown);
    const known = { ...delta };
    for (const substate of unknown) {
      delete known[substate];
    }
    return known;
  };

  // On each received message, queue the updates and events.
  socket.current.on("event", (received) => {
    try {
      // Undo the encoding of the plugins that registered a decoder.
      const update = app.stateUpdateDecoders.reduce(
        (decoded, decode) => decode(decoded),
        received,
      );
      // Skip unknown substates in both reducer and client-storage updates.
      const delta = withoutUnknownSubstates(update.delta);
      if (delta) {
        dispatchDelta(dispatch, delta, update.shared_substates);
        applyClientStorageDelta(client_storage, delta);
      }
      if (update.results) {
        applyResults(update.results);
      }
      if (update.events && update.events.length > 0) {
        queueEvents(update.events, socket, false, navigate, params).catch(
          reportStateUpdateError,
        );
      }
    } catch (error) {
      reportStateUpdateError(error);
    }
  });
  socket.current.on("new_token", async (new_token) => {
    setToken(new_token);
  });
  socket.current.on(SESSION_REFRESH_EVENT, requestSessionRefresh);
  socket.current.on("session_token", async (sessionCredential) => {
    if (sessionController) return;
    // Socket.IO delivers the buffered credential before "connect". Without
    // the cold-start lock, another tab may set the cookie before our exchange.
    // Hold queued events until we know which socket will keep their state.
    if (!hasConnected && !finishBootstrap && sessionCredential) {
      currentSocket.waitingForInitialSession = true;
    }
    // The connection opened to adopt the cookie's session got a credential
    // for a new session, so its backend did not accept the cookie, for
    // example a replica with another key or a clock about a minute or more
    // behind. Reconnecting again would loop.
    if (reconnectingSession && sessionCredential) {
      cookieNotAccepted = true;
      logSessionProblem(
        "",
        "The backend of this connection did not accept the session cookie, " +
          "so this page keeps the session of its connection. " +
          SESSION_NOT_ACCEPTED_HINT,
      );
    }
    const controller = new AbortController();
    sessionController = controller;
    window.clearTimeout(sessionTimer);
    // HTTP calls wait while a credential from the socket is exchanged for
    // the cookie. After a lasting failure the retries go on, but they hold
    // nothing.
    if (!resolveSession && sessionCredential && sessionFailures < 3) {
      initialSessionExchange = new Promise((resolve, reject) => {
        resolveSession = resolve;
        rejectSession = reject;
      });
      // Readiness may have no HTTP consumer when the connection closes.
      initialSessionExchange.catch(() => {});
    }
    try {
      const previousToken = getToken();
      const session = await ensureSession(sessionCredential, controller);
      if (sessionController !== controller) return;
      // Whether the cookie holds another session than this connection's.
      const moved = session.client_token !== previousToken;
      // Without a reconnect, the tab keeps the token its connection uses.
      if (!cookieNotAccepted) setToken(session.client_token);
      const refreshDelay =
        (session.refresh_in ?? session.expires_in / 2) * 1000;
      sessionRejected = false;
      try {
        localStore().setItem(
          sessionRefreshStorageKey(),
          String(Date.now() + refreshDelay),
        );
      } catch {
        // The cookie is set; the refresh time is only a hint for later loads.
      }
      sessionFailures = 0;
      scheduleSessionRefresh(refreshDelay);
      if (currentSocket.connected && moved && !cookieNotAccepted) {
        // Keep waiting HTTP calls queued until this cookie's socket is accepted.
        reconnectingSession = true;
        currentSocket.disconnect();
        await currentSocket.reconnect();
      } else {
        finishSessionExchange();
      }
    } catch (error) {
      if (sessionController !== controller) return;
      localStore().removeItem(sessionRefreshStorageKey());
      if (error.status === 403) {
        // The backend does not trust this page's origin, so a retry gets the
        // same answer. The socket works without the cookie: release HTTP calls.
        logSessionProblem(
          error.message,
          `The backend does not trust the origin ${window.location.origin}; ` +
            "add it to deploy_url or cors_allowed_origins to persist the browser session.",
        );
        sessionRejected = true;
        finishSessionExchange();
        return;
      }
      // The socket works, so this is not a connection error. Log the first
      // failure of a streak only.
      if (sessionFailures === 0) {
        logSessionProblem(
          error.message,
          "The browser has no session cookie until the exchange succeeds; " +
            "it is retried in the background. " +
            // A backend that cannot verify the credential answers 401.
            (error.status === 401
              ? SESSION_NOT_ACCEPTED_HINT
              : "Check that requests to /_reflex/session reach the backend, " +
                "for example through your reverse proxy."),
        );
      }
      // Retry on the live socket after one second, backing off to thirty seconds.
      // Each attempt requests a fresh credential, including after cookie expiry.
      const delay = Math.min(30000, 1000 * 2 ** Math.min(sessionFailures++, 5));
      sessionTimer = window.setTimeout(requestSessionRefresh, delay);
      // A failure that lasts is not transient, for example a proxy that does
      // not forward this route. Stop holding HTTP calls; the retry goes on.
      if (sessionFailures >= 3) finishSessionExchange();
    } finally {
      if (sessionController === controller) {
        sessionController = undefined;
        releaseBootstrap();
        // A retry after a timeout can still move the session. Drain on the
        // accepted socket, or when the exchange gives up holding uploads.
        if (currentSocket.waitingForInitialSession && !resolveSession) {
          currentSocket.waitingForInitialSession = false;
          await processEvent(currentSocket, navigate, params).catch((error) =>
            console.error("Error dispatching events:", error),
          );
        }
      }
    }
  });

  socket.current.on(STATE_MISMATCH_EVENT, handleStateMismatch);

  document.addEventListener("visibilitychange", checkVisibility);
  // Called by whoever releases the socket: the listener lives on the document,
  // so it would otherwise outlive the socket and everything it closes over.
  socket.current.stopWatchingVisibility = () =>
    document.removeEventListener("visibilitychange", checkVisibility);
  await socket.current.reconnect();
};

/**
 * Create an event object.
 * @param {string} name The name of the event.
 * @param {Object.<string, any>} payload The payload of the event.
 * @param {Object.<string, (number|boolean)>} event_actions The actions to take on the event.
 * @param {string} handler The client handler to process event.
 * @returns The event object.
 */
export const ReflexEvent = (
  name,
  payload = {},
  event_actions = {},
  handler = null,
) => {
  const e = { name };
  if (payload && Object.keys(payload).length > 0) {
    e.payload = payload;
  }
  if (event_actions && Object.keys(event_actions).length > 0) {
    e.event_actions = event_actions;
  }
  if (handler !== null) {
    e.handler = handler;
  }
  return e;
};

/**
 * Apply event actions before invoking a target function.
 * @param {Function} target The function to invoke after applying event actions.
 * @param {{preventDefault?: boolean, stopPropagation?: boolean, temporal?: boolean, throttle?: number, debounce?: number}} event_actions The actions to apply.
 * @param {Array<any>|any} args The event args.
 * @param {string|null} action_key A stable key for debounce/throttle tracking.
 * @param {Function|null} temporal_handler Returns whether temporal actions may run.
 * @returns The target result. A debounced call gets the stream of the dispatch
 *   its window ends with, a throttled-out one the stream of the last dispatch
 *   while it is open, and a skipped one a stream already completed.
 */
export const applyEventActions = (
  target,
  event_actions = {},
  args = [],
  action_key = null,
  temporal_handler = null,
) => {
  if (!Array.isArray(args)) {
    args = [args];
  }

  const _e = args.find((o) => o?.preventDefault !== undefined);

  if (event_actions?.preventDefault && _e?.preventDefault) {
    _e.preventDefault();
  }
  if (event_actions?.stopPropagation && _e?.stopPropagation) {
    _e.stopPropagation();
  }
  if (event_actions?.temporal && temporal_handler && !temporal_handler()) {
    return ResultStream.completed();
  }

  const invokeTarget = () => target(...args);
  const resolved_action_key = action_key ?? target.toString();

  let throttle_key;
  if (event_actions?.throttle) {
    throttle_key = `${resolved_action_key}__${event_actions.throttle}`;
    if (!throttle(resolved_action_key, event_actions.throttle)) {
      return throttledResult(throttle_key);
    }
  }
  const result = event_actions?.debounce
    ? debouncedResult(
        `${resolved_action_key}__${event_actions.debounce}`,
        (run) => debounce(resolved_action_key, run, event_actions.debounce),
        invokeTarget,
      )
    : invokeTarget();
  return throttle_key === undefined
    ? result
    : recordThrottled(throttle_key, result);
};

/**
 * Package client-side storage values as payload to send to the
 * backend with the hydrate event
 * @param client_storage The client storage object from context.js
 * @returns payload dict of client storage values
 */
export const hydrateClientStorage = (client_storage) => {
  const client_storage_values = {};
  if (client_storage.cookies) {
    for (const state_key in client_storage.cookies) {
      const cookie_options = client_storage.cookies[state_key];
      const cookie_name = cookie_options.name || state_key;
      const cookie_value = cookies.get(cookie_name, { doNotParse: true });
      if (cookie_value !== undefined) {
        client_storage_values[state_key] = cookie_value;
      }
    }
  }
  if (client_storage.local_storage && typeof window !== "undefined") {
    for (const state_key in client_storage.local_storage) {
      const options = client_storage.local_storage[state_key];
      const local_storage_value = localStore().getItem(
        options.name || state_key,
      );
      if (local_storage_value !== null) {
        client_storage_values[state_key] = local_storage_value;
      }
    }
  }
  if (client_storage.session_storage && typeof window !== "undefined") {
    for (const state_key in client_storage.session_storage) {
      const session_options = client_storage.session_storage[state_key];
      const session_storage_value = sessionStore().getItem(
        session_options.name || state_key,
      );
      if (session_storage_value != null) {
        client_storage_values[state_key] = session_storage_value;
      }
    }
  }
  if (
    client_storage.cookies ||
    client_storage.local_storage ||
    client_storage.session_storage
  ) {
    return client_storage_values;
  }
  return {};
};

/**
 * Remember the synced localStorage values an event sends, to recognise their echoes.
 *
 * Only synced vars: the tab sends another tab's newer value only for those.
 * @param event The event about to be sent.
 */
const recordSentStorageValues = (event) => {
  // ReflexEvent leaves out an empty payload.
  const vars = event.payload?.vars;
  if (
    vars === undefined ||
    (event.name !== `${app.state_name}.hydrate_and_load` &&
      event.name !== `${app.state_name}.${UPDATE_VARS_INTERNAL}`)
  ) {
    return;
  }
  const local_storage = app.clientStorage.local_storage;
  for (const [state_key, value] of Object.entries(vars)) {
    if (!local_storage?.[state_key]?.sync) {
      continue;
    }
    const sent = (sentStorageValues[state_key] ??= []);
    sent.push({ value, writes: localStorageWrites });
    if (sent.length > MAX_SENT_STORAGE_VALUES) {
      sent.shift();
    }
  }
};

/**
 * Take the sent value that a backend value echoes, and the older ones with it.
 * @param state_key The state key of the browser storage var.
 * @param value The value the backend sent for it.
 * @returns The sent value's entry, or undefined if the value is no echo.
 */
const takeEcho = (state_key, value) => {
  const sent = sentStorageValues[state_key];
  const index = sent?.findIndex((entry) => entry.value === value) ?? -1;
  // Older values were echoed already, or changed by an override on the way.
  return index === -1 ? undefined : sent.splice(0, index + 1)[index];
};

/**
 * Update client storage values based on backend state delta.
 * @param client_storage The client storage object from context.js
 * @param delta The state update from the backend
 */
const applyClientStorageDelta = (client_storage, delta) => {
  // find the main state and check for is_hydrated
  const unqualified_states = Object.keys(delta).filter(
    (key) => key.split(".").length === 1,
  );
  if (unqualified_states.length === 1) {
    const main_state = delta[unqualified_states[0]];
    if (
      main_state.is_hydrated_rx_state_ !== undefined &&
      !main_state.is_hydrated_rx_state_
    ) {
      // skip if the state is not hydrated yet, since all client storage
      // values are sent in the hydrate event
      return;
    }
  }
  // Save known client storage values to cookies and localStorage.
  for (const substate in delta) {
    for (const key in delta[substate]) {
      const state_key = `${substate}.${key}`;
      const value = delta[substate][key];
      if (client_storage.cookies && state_key in client_storage.cookies) {
        const cookie_options = { ...client_storage.cookies[state_key] };
        const cookie_name = cookie_options.name || state_key;
        delete cookie_options.name; // name is not a valid cookie option
        cookies.set(cookie_name, value, cookie_options);
      } else if (
        client_storage.local_storage &&
        state_key in client_storage.local_storage &&
        typeof window !== "undefined"
      ) {
        const name = client_storage.local_storage[state_key].name || state_key;
        const echo = takeEcho(state_key, value);
        const last = lastLocalStorageWrites[name];
        // Write an echo only over this tab's own later write, which the backend
        // applied before the echoed event. Otherwise storage holds the sent
        // value or another tab's newer one.
        if (
          !echo ||
          (last?.writes > echo.writes &&
            localStore().getItem(name) === last.value)
        ) {
          localStore().setItem(name, value);
          lastLocalStorageWrites[name] = {
            value,
            writes: ++localStorageWrites,
          };
        }
      } else if (
        client_storage.session_storage &&
        state_key in client_storage.session_storage &&
        typeof window !== "undefined"
      ) {
        const session_options = client_storage.session_storage[state_key];
        sessionStore().setItem(session_options.name || state_key, value);
      }
    }
  }
};

/**
 * Establish websocket event loop for a React Router page.
 * @param dispatch The reducer dispatch function to update state.
 * @param initial_events The initial app events.
 * @param client_storage The client storage object from context.js
 *
 * @returns [addEvents, connectErrors] -
 *   addEvents is used to queue an event, and
 *   connectErrors is an array of reactive js error from the websocket connection (or null if connected).
 */
export const useEventLoop = (
  dispatch,
  initial_events = () => [],
  client_storage = {},
) => {
  const socket = useRef(null);
  const location = useLocation();
  const navigate = useNavigate();
  const paramsR = useParams();
  const prevLocationRef = useRef(location);
  const [searchParams] = useSearchParams();
  const [connectErrors, setConnectErrors] = useState([]);
  // A splat route's segments are kept as a list, so the values are not all strings.
  const params = useRef(
    /** @type {Record<string, string | string[] | undefined>} */ (paramsR),
  );
  const mounted = useRef(false);

  useEffect(() => {
    const { "*": splat, ...remainingParams } = paramsR;
    if (splat) {
      params.current = { ...remainingParams, splat: splat.split("/") };
    } else {
      params.current = remainingParams;
    }
  }, [paramsR]);

  useEffect(() => {
    locationRef.current = location;
  }, [location]);

  const ensureSocketConnected = useCallback(async () => {
    if (!mounted.current) {
      // During hot reload, some components may still have a reference to
      // addEvents, so avoid reconnecting the socket of an unmounted event loop.
      return;
    }
    try {
      // only use websockets if state is present and backend is not disabled (reflex cloud).
      if (
        Object.keys(app.initialState).length > 1 &&
        !isBackendDisabled() &&
        !socket.current?.connected
      ) {
        // Initialize the websocket connection.
        await connect(
          socket,
          dispatch,
          [env.TRANSPORT],
          setConnectErrors,
          client_storage,
          navigate,
          params,
        );
      }
    } catch (error) {
      // A connection that cannot even be attempted (the browser blocks the
      // storage that holds the token, say) is a connection error like any
      // other. It must not reject: callers do not await this, and the handler
      // for unhandled rejections reports through addEvents, which calls back
      // into here and would fail the same way, forever.
      setConnectErrors((errors) => [...errors.slice(-9), error]);
    }
  }, [
    socket,
    dispatch,
    setConnectErrors,
    client_storage,
    navigate,
    params,
    mounted,
  ]);

  // Function to add new events to the event queue.
  const addEvents = useCallback((events, args, event_actions) => {
    const _events = normalizeEvents(events);

    event_actions = Object.assign(
      {},
      event_actions,
      ..._events.map((e) => e.event_actions),
    );

    if (!event_actions?.temporal) {
      // Reconnect socket if needed for non-temporal events.
      void ensureSocketConnected();
    }

    return applyEventActions(
      () => {
        // Each dispatch sends its own copies, so an event object passed twice,
        // or again before it was sent, gets a stream (and request id) of its own.
        const streams = [];
        const sent = _events.map((event) => {
          const stream = new ResultStream();
          streams.push(stream);
          return { ...event, [RESULT_STREAM]: stream };
        });
        // A failed dispatch fails the event's stream; log it too, so it
        // stays visible when nobody awaits the stream.
        queueEvents(sent, socket, false, navigate, params).catch((error) =>
          console.error("Error dispatching events:", error),
        );
        return ResultStream.merge(streams);
      },
      event_actions,
      args,
      _events.map((e) => e.name).join("+++"),
      () => !!socket.current?.connected,
    );
  }, []);

  // Handle frontend errors and send them to the backend via websocket.
  useEffect(() => {
    if (typeof window === "undefined") {
      return;
    }

    window.onerror = function (msg, url, lineNo, columnNo, error) {
      addEvents([
        ReflexEvent(`${app.exception_state_name}.handle_frontend_exception`, {
          // Some error events (e.g. a ResizeObserver loop) have no Error object.
          info: error
            ? error.name + ": " + error.message + "\n" + error.stack
            : msg + "\n    at " + url + ":" + lineNo + ":" + columnNo,
          component_stack: "",
        }),
      ]);
      return false;
    };

    //NOTE: Only works in Chrome v49+
    //https://github.com/mknichel/javascript-errors?tab=readme-ov-file#promise-rejection-events
    window.onunhandledrejection = function (event) {
      addEvents([
        ReflexEvent(`${app.exception_state_name}.handle_frontend_exception`, {
          info:
            event.reason?.name +
            ": " +
            event.reason?.message +
            "\n" +
            event.reason?.stack,
          component_stack: "",
        }),
      ]);
      return false;
    };
  }, []);

  // Handle socket connect/disconnect.
  useEffect(() => {
    // Initialize the websocket connection.
    mounted.current = true;
    void ensureSocketConnected();

    // Cleanup function.
    return () => {
      mounted.current = false;
      if (socket.current) {
        socket.current.releaseSessionBootstrap?.();
        socket.current.disconnect();
        socket.current.off();
        socket.current.stopWatchingVisibility();
        socket.current = null;
      }
    };
  }, []);

  // Main event loop.
  useEffect(() => {
    // Skip if the backend is disabled
    if (isBackendDisabled() || !socket.current || !socket.current.connected) {
      return;
    }
    void (async () => {
      // Process all outstanding events. processEvent drains the queue itself,
      // and stops at a stateful event when the socket has dropped; the connect
      // handler sends what is left once it is back.
      if (event_queue.length > 0) {
        await ensureSocketConnected();
        await processEvent(socket.current, navigate, params);
      }
    })();
  });

  // localStorage event handling
  useEffect(() => {
    // A Map, so a storage name like "constructor" is not an inherited property.
    const storage_to_state_map = new Map();

    if (client_storage.local_storage && typeof window !== "undefined") {
      for (const state_key in client_storage.local_storage) {
        const options = client_storage.local_storage[state_key];
        if (options.sync) {
          const local_storage_value_key = options.name || state_key;
          // Several vars can share one storage name; sync all of them.
          const state_keys = storage_to_state_map.get(local_storage_value_key);
          if (state_keys) {
            state_keys.push(state_key);
          } else {
            storage_to_state_map.set(local_storage_value_key, [state_key]);
          }
        }
      }
    }

    // e is StorageEvent
    const handleStorage = (e) => {
      // Session storage changes in same-origin frames raise storage events too.
      if (e.storageArea !== localStore()) {
        return;
      }
      // A clear() event has no key and affects every synced storage name.
      const entries =
        e.key === null
          ? storage_to_state_map.entries()
          : [[e.key, storage_to_state_map.get(e.key)]];
      const events = [];
      for (const [key, state_keys] of entries) {
        if (state_keys) {
          // Read the value when sent, just like individual-key updates.
          events.push(ReflexEvent(SYNC_LOCAL_STORAGE, { key, state_keys }));
        }
      }
      if (events.length) {
        addEvents(events, e);
      }
    };

    window.addEventListener("storage", handleStorage);
    return () => window.removeEventListener("storage", handleStorage);
  });

  const handleNavigationEvents = useRef(false);
  // Route after the initial page hydration
  useEffect(() => {
    // The first time this effect runs is initial load, so don't handle
    // any navigation events.
    if (!handleNavigationEvents.current) {
      handleNavigationEvents.current = true;
      return;
    }
    if (location.state?.fromNotFound) {
      // If the redirect is from a 404 page, we skip onLoadInternalEvent,
      // since it was already run when the 404 page was first rendered.
      return;
    }
    // This will run when the location changes
    if (
      location.pathname + location.search ===
      prevLocationRef.current.pathname + prevLocationRef.current.search
    ) {
      if (location.hash) {
        // If the hash is the same, we don't need to do anything.
        return;
      }
    }

    // Equivalent to routeChangeStart - runs when navigation begins
    const main_state_dispatch = dispatch["reflex___state____state"];
    if (main_state_dispatch !== undefined) {
      main_state_dispatch({ is_hydrated_rx_state_: false });
    }

    // Equivalent to routeChangeComplete - runs after navigation completes
    addEvents(app.onLoadInternalEvent());

    // Update the ref
    prevLocationRef.current = location;
  }, [location, dispatch, addEvents]);

  return [addEvents, connectErrors];
};

/***
 * Check if a value is truthy in python.
 * @param val The value to check.
 * @returns True if the value is truthy, false otherwise.
 */
export const isTrue = (val) => {
  if (Array.isArray(val)) return val.length > 0;
  if (val === Object(val)) return Object.keys(val).length > 0;
  return Boolean(val);
};

/***
 * Check if a value is not null or undefined.
 * @param val The value to check.
 * @returns True if the value is not null or undefined, false otherwise.
 */
export const isNotNullOrUndefined = (val) => {
  return (val ?? undefined) !== undefined;
};

/***
 * Python-semantics OR: returns `a` if python-truthy, else evaluates and returns `b`.
 * `b` is a thunk so it is only evaluated when needed, preserving short-circuit.
 * @template A
 * @template B
 * @param {A} a The left-hand value.
 * @param {() => B} b Thunk producing the right-hand value.
 * @returns {A | B} `a` if python-truthy, otherwise the result of `b()`.
 */
export const pyOr = (a, b) => (isTrue(a) ? a : b());

/***
 * Python-semantics AND: returns `a` if python-falsy, else evaluates and returns `b`.
 * `b` is a thunk so it is only evaluated when needed, preserving short-circuit.
 * @template A
 * @template B
 * @param {A} a The left-hand value.
 * @param {() => B} b Thunk producing the right-hand value.
 * @returns {A | B} `a` if python-falsy, otherwise the result of `b()`.
 */
export const pyAnd = (a, b) => (isTrue(a) ? b() : a);

/***
 * Python-semantics modulo: the result takes the sign of the divisor
 * (`pyMod(-7, 3)` is 2), where JavaScript's `%` takes the dividend's (-1).
 * A zero result is 0, like Python's int `%`. With `float` set, it takes the
 * divisor's sign, like Python's float `%` (`6.0 % -3.0` is -0.0).
 * @param {number} a The dividend.
 * @param {number} b The divisor.
 * @param {boolean} [float] Whether an operand is a Python float.
 * @returns {number} The remainder of `a / b` with the sign of `b`.
 */
export const pyMod = (a, b, float = false) => {
  const r = a % b;
  if (r === 0) return float && b < 0 ? -0 : 0;
  return r < 0 !== b < 0 ? r + b : r;
};

/**
 * Round a binary64 value to the nearest decimal multiple, breaking ties to even.
 * @param {number} x
 * @param {number} [ndigits]
 * @returns {number}
 */
export const pyRound = (x, ndigits = 0) => {
  if (!Number.isFinite(x) || x === 0) return x;
  ndigits = Math.trunc(ndigits);
  if (ndigits > 323 || (Number.isInteger(x) && ndigits >= 0)) return x;
  if (ndigits < -308) return Math.sign(x) * 0;
  if (ndigits === 0) {
    const nearest = Math.round(x);
    return nearest - x === 0.5 && nearest % 2 !== 0 ? nearest - 1 : nearest;
  }

  const view = new DataView(new ArrayBuffer(8));
  view.setFloat64(0, x);
  const bits = view.getBigUint64(0);
  const biasedExponent = Number((bits >> 52n) & 0x7ffn);
  const shift = (biasedExponent || 1) - 1023 - 52;
  let numerator = bits & ((1n << 52n) - 1n);
  if (biasedExponent !== 0) numerator |= 1n << 52n;
  let denominator = 1n;
  if (shift < 0) denominator <<= BigInt(-shift);
  else numerator <<= BigInt(shift);
  if (ndigits < 0) denominator *= 10n ** BigInt(-ndigits);
  else numerator *= 10n ** BigInt(ndigits);

  let quotient = numerator / denominator;
  const twiceRemainder = 2n * (numerator % denominator);
  if (
    twiceRemainder > denominator ||
    (twiceRemainder === denominator && quotient % 2n !== 0n)
  ) {
    quotient += 1n;
  }
  const result = Number(`${quotient}e${-ndigits}`);
  if (!Number.isFinite(result)) {
    throw new RangeError("rounded value too large to represent");
  }
  return Math.sign(x) * result;
};

// The characters Python's str.strip() removes when given no argument.
// JavaScript's trim() differs in both directions: it keeps the file, group,
// record and unit separators and NEL, and it removes the zero width no-break
// space, which Python keeps.
const PYTHON_WHITESPACE = new Set(
  "\t\n\v\f\r\u001c\u001d\u001e\u001f \u0085\u00a0\u1680" +
    "\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a" +
    "\u2028\u2029\u202f\u205f\u3000",
);

/***
 * Python-semantics str.lstrip: remove leading characters in the given set.
 * @param {string} s The string to strip.
 * @param {string?} chars Characters to remove; null/undefined strips whitespace.
 * @returns {string} The stripped string.
 */
export const pyLstrip = (s, chars) => {
  const charSet = chars == null ? PYTHON_WHITESPACE : new Set(chars);
  let start = 0;
  while (start < s.length) {
    const cp = String.fromCodePoint(s.codePointAt(start));
    if (!charSet.has(cp)) break;
    start += cp.length;
  }
  return s.slice(start);
};

/***
 * Python-semantics str.rstrip: remove trailing characters in the given set.
 * @param {string} s The string to strip.
 * @param {string?} chars Characters to remove; null/undefined strips whitespace.
 * @returns {string} The stripped string.
 */
export const pyRstrip = (s, chars) => {
  const charSet = chars == null ? PYTHON_WHITESPACE : new Set(chars);
  let end = s.length;
  while (end > 0) {
    // step back over a full code point (surrogate pairs are 2 units wide)
    let cp = s[end - 1];
    if (end > 1) {
      const pair = String.fromCodePoint(s.codePointAt(end - 2));
      if (pair.length === 2) cp = pair;
    }
    if (!charSet.has(cp)) break;
    end -= cp.length;
  }
  return s.slice(0, end);
};

/***
 * Python-semantics str.strip: remove leading and trailing characters in the given set.
 * @param {string} s The string to strip.
 * @param {string?} chars Characters to remove; null/undefined strips whitespace.
 * @returns {string} The stripped string.
 */
export const pyStrip = (s, chars) => pyRstrip(pyLstrip(s, chars), chars);

const CASED_RE = /\p{Cased}/u;
const CASE_IGNORABLE_RE = /\p{Case_Ignorable}/u;

/***
 * Whether the nearest character before (step -1) or after (step 1) a position
 * that is not case-ignorable is cased.
 * @param {string[]} chars The string's code points.
 * @param {number} index The position.
 * @param {number} step The direction to look in.
 * @returns {boolean} Whether that character exists and is cased.
 */
const casedBeside = (chars, index, step) => {
  for (let i = index + step; i >= 0 && i < chars.length; i += step) {
    if (!CASE_IGNORABLE_RE.test(chars[i])) {
      return CASED_RE.test(chars[i]);
    }
  }
  return false;
};

// Python's capitalize() starts the string with the titlecase form of its
// first character. For these characters that differs from toUpperCase()
// (the same in CPython 3.12 and 3.14, Unicode 15.0 and 16.0). Two ranges
// follow a rule instead: Georgian letters keep their own form, and Greek
// letters with a iota subscript (U+1F80-U+1FAF) take the form with the iota
// written beside them.
const TITLECASE = new Map(
  Object.entries({
    "\u00df": "Ss",
    "\u01c4": "\u01c5",
    "\u01c5": "\u01c5",
    "\u01c6": "\u01c5",
    "\u01c7": "\u01c8",
    "\u01c8": "\u01c8",
    "\u01c9": "\u01c8",
    "\u01ca": "\u01cb",
    "\u01cb": "\u01cb",
    "\u01cc": "\u01cb",
    "\u01f1": "\u01f2",
    "\u01f2": "\u01f2",
    "\u01f3": "\u01f2",
    "\u0587": "\u0535\u0582",
    "\u1fb2": "\u1fba\u0345",
    "\u1fb3": "\u1fbc",
    "\u1fb4": "\u0386\u0345",
    "\u1fb7": "\u0391\u0342\u0345",
    "\u1fbc": "\u1fbc",
    "\u1fc2": "\u1fca\u0345",
    "\u1fc3": "\u1fcc",
    "\u1fc4": "\u0389\u0345",
    "\u1fc7": "\u0397\u0342\u0345",
    "\u1fcc": "\u1fcc",
    "\u1ff2": "\u1ffa\u0345",
    "\u1ff3": "\u1ffc",
    "\u1ff4": "\u038f\u0345",
    "\u1ff7": "\u03a9\u0342\u0345",
    "\u1ffc": "\u1ffc",
    "\ufb00": "Ff",
    "\ufb01": "Fi",
    "\ufb02": "Fl",
    "\ufb03": "Ffi",
    "\ufb04": "Ffl",
    "\ufb05": "St",
    "\ufb06": "St",
    "\ufb13": "\u0544\u0576",
    "\ufb14": "\u0544\u0565",
    "\ufb15": "\u0544\u056b",
    "\ufb16": "\u054e\u0576",
    "\ufb17": "\u0544\u056d",
  }),
);

/***
 * Python-semantics titlecase of a single character.
 * @param {string} char One code point.
 * @returns {string} Its titlecase form, which may be longer than one character.
 */
const toTitlecase = (char) => {
  const mapped = TITLECASE.get(char);
  if (mapped !== undefined) return mapped;
  const cp = char.codePointAt(0);
  if (cp >= 0x10d0 && cp <= 0x10ff) return char;
  if (cp >= 0x1f80 && cp <= 0x1faf) return String.fromCodePoint(cp | 8);
  return char.toUpperCase();
};

/***
 * Python-semantics str.capitalize(): the first code point in titlecase and
 * the rest lower-cased. The rest is cut from the whole string lower-cased,
 * so a capital sigma takes its final form with the first character as
 * context, as in Python.
 * @param {string} s The string.
 * @returns {string} The capitalized string.
 */
export const pyCapitalize = (s) => {
  const [first = ""] = s;
  return toTitlecase(first) + s.toLowerCase().slice(first.toLowerCase().length);
};

/***
 * Python-semantics str.title(): a character takes its titlecase form after a
 * character that is not cased and is lower-cased after one that is, so a word
 * starts after a hyphen, an apostrophe, a digit or any whitespace.
 * A capital sigma lower-cases to the final form by the rule Python's lower()
 * uses, which looks past case-ignorable characters on both sides.
 * @param {string} s The string.
 * @returns {string} The title-cased string.
 */
export const pyTitle = (s) => {
  const chars = Array.from(s);
  let previousIsCased = false;
  return chars
    .map((char, i) => {
      let mapped;
      if (!previousIsCased) {
        mapped = toTitlecase(char);
      } else if (char === "\u03a3") {
        const final = casedBeside(chars, i, -1) && !casedBeside(chars, i, 1);
        mapped = final ? "\u03c2" : "\u03c3";
      } else {
        mapped = char.toLowerCase();
      }
      previousIsCased = CASED_RE.test(char);
      return mapped;
    })
    .join("");
};

const SURROGATE_RE = /[\uD800-\uDFFF]/;

/***
 * Python-semantics code points of a string, skipping the copy when possible.
 * A string without surrogates has one code unit per code point, so it is
 * returned as-is and its native length/at/slice already match Python.
 * @param {string?} s The string; null/undefined counts as "".
 * @returns {string | string[]} The string itself, or its code points.
 */
const codePoints = (s) => {
  s ??= "";
  return SURROGATE_RE.test(s) ? Array.from(s) : s;
};

/***
 * Python-semantics len(s): count code points, not UTF-16 code units.
 * @param {string?} s The string.
 * @returns {number} The number of code points.
 */
export const pyStrLength = (s) => codePoints(s).length;

/***
 * Python-semantics s[i]: index by code point.
 * @param {string?} s The string.
 * @param {number} i The index; negative counts from the end.
 * @returns {string | undefined} The code point, or undefined out of range.
 */
export const pyStrAt = (s, i) => codePoints(s).at(i);

/***
 * Python-semantics s[start:stop]: slice by code point.
 * @param {string?} s The string.
 * @param {number?} start The start index; null/undefined slices from the start.
 * @param {number?} stop The stop index; null/undefined slices to the end.
 * @returns {string} The sliced string.
 */
export const pyStrSlice = (s, start, stop) => {
  const chars = codePoints(s);
  const slice = chars.slice(start ?? 0, stop ?? chars.length);
  return typeof slice === "string" ? slice : slice.join("");
};

/***
 * Python-semantics list(s): split a string into code points.
 * @param {string?} s The string.
 * @returns {string[]} The code points.
 */
export const pyStrChars = (s) => {
  const chars = codePoints(s);
  return typeof chars === "string" ? chars.split("") : chars;
};

/***
 * JS s.split(sep), except that an empty separator splits by code point like
 * Python list(s).
 * @param {string?} s The string.
 * @param {string} sep The separator.
 * @returns {string[]} The parts.
 */
export const pyStrSplit = (s, sep) =>
  sep === "" ? pyStrChars(s) : s.split(sep);

/***
 * Python-semantics flat map: map each element through fn and concatenate the
 * results, iterating each one the way Python does (arrays yield their
 * elements, strings yield characters, objects yield their keys).
 * @param {Array} arr The array to map over.
 * @param {Function} fn The mapping function applied to each element.
 * @returns {Array} The flattened array of mapped results.
 */
export const pyFlatMap = (arr, fn) =>
  arr.flatMap((element) => {
    const value = fn(element);
    if (Array.isArray(value)) return value;
    if (typeof value === "string") return Array.from(value);
    if (value === Object(value)) return Object.keys(value);
    throw new TypeError(`flat_map value is not iterable: ${value}`);
  });

/**
 * Merge refs into a single callback ref, attaching the node to all of them.
 *
 * Handles ref objects and callback refs, including React 19 callback refs
 * that return a cleanup function.
 * @param refsToMerge The refs to merge.
 * @returns The merged callback ref.
 */
export const mergeRefs =
  (...refsToMerge) =>
  (node) => {
    const cleanups = refsToMerge.map((ref) => {
      if (ref == null) {
        return null;
      }
      if (typeof ref === "function") {
        const cleanup = ref(node);
        return typeof cleanup === "function" ? cleanup : () => ref(null);
      }
      ref.current = node;
      return () => {
        ref.current = null;
      };
    });
    return () => {
      for (const cleanup of cleanups) {
        cleanup?.();
      }
    };
  };

// Composed refs and event handlers, keyed by the identity of the (own,
// injected) pair they were built from. A mounted wrapper rerendering with
// stable inputs gets the same composed function back, so React sees an
// unchanged prop: refs are not detached and reattached (no callback cleanup,
// no transient nulling of object refs) and a memoized root keeps its bailout.
// Both levels are weak, so an entry dies with whichever input dies first.
const composedRefCache = new WeakMap();
const composedHandlerCache = new WeakMap();

const canWeakKey = (value) =>
  value !== null && (typeof value === "object" || typeof value === "function");

const composeCached = (cache, own, injected, compose) => {
  if (!canWeakKey(own) || !canWeakKey(injected)) {
    return compose(own, injected);
  }
  let byInjected = cache.get(own);
  if (byInjected === undefined) {
    byInjected = new WeakMap();
    cache.set(own, byInjected);
  }
  let composed = byInjected.get(injected);
  if (composed === undefined) {
    composed = compose(own, injected);
    byInjected.set(injected, composed);
  }
  return composed;
};

const composeHandlers =
  (own, injected) =>
  (...args) => {
    own(...args);
    injected(...args);
  };

// Props named `on` followed by an uppercase letter are event handlers and get
// composed rather than overridden. Hoisted because evaluating a regex literal
// allocates a new RegExp every time.
const EVENT_HANDLER_PROP = /^on[A-Z]/;

// Whether a prop value can be deeply merged: plain objects only — never
// arrays, React elements (tagged with $$typeof), or class instances.
const isPlainObjectProp = (value) => {
  if (
    typeof value !== "object" ||
    value === null ||
    value.$$typeof !== undefined
  ) {
    return false;
  }
  const proto = Object.getPrototypeOf(value);
  return proto === Object.prototype || proto === null;
};

/**
 * Merge props injected by a parent at runtime (e.g. a Radix Slot cloning its
 * child) with a component's own compiled-in props.
 *
 * Follows Radix Slot semantics with the own props in the child role: own
 * props win for plain props, `on*` event handlers compose (own handler first,
 * then the injected one), refs compose via `mergeRefs`, `className` strings
 * concatenate, and object-valued props (e.g. `style`) merge deeply via
 * `mergician` with own keys winning. A prop the own side declares but leaves
 * valueless falls through to the injected value.
 *
 * Composed refs and handlers keep a stable identity for as long as the props
 * they were composed from do, so merging never re-triggers a ref attach or
 * defeats a memoized root's bailout. With nothing injected the own props
 * object is returned unchanged, so the common (non-Slot) call site renders
 * exactly as it did before.
 * @param injectedProps The props injected by the parent at runtime.
 * @param ownProps The component's own compiled-in props.
 * @param refProp The prop carrying the root's DOM ref when the root does not
 * accept `ref` directly (e.g. DebounceInput's `inputRef`, a class component
 * whose `ref` would resolve to the instance). An injected ref is routed there
 * and `ref` itself is never emitted.
 * @returns The merged props object.
 */
export const mergeSlotProps = (injectedProps, ownProps, refProp) => {
  let hasInjected = false;
  for (const _ in injectedProps) {
    hasInjected = true;
    break;
  }
  if (!hasInjected) {
    return ownProps;
  }
  const merged = { ...injectedProps, ...ownProps };
  if (refProp !== undefined) {
    const injectedRef = injectedProps.ref;
    delete merged.ref;
    if (injectedRef != null) {
      const own = ownProps[refProp];
      merged[refProp] =
        own == null
          ? injectedRef
          : composeCached(composedRefCache, own, injectedRef, mergeRefs);
    }
  }
  for (const propName in ownProps) {
    const injected = injectedProps[propName];
    if (injected == null || propName === refProp) {
      continue;
    }
    const own = ownProps[propName];
    if (own == null) {
      // The own side has no value for this prop, so the spread above
      // shadowed the injection with null/undefined. Keep the injection.
      merged[propName] = injected;
    } else if (EVENT_HANDLER_PROP.test(propName)) {
      merged[propName] =
        own && injected
          ? composeCached(composedHandlerCache, own, injected, composeHandlers)
          : own || injected;
    } else if (propName === "ref") {
      merged[propName] = composeCached(
        composedRefCache,
        own,
        injected,
        mergeRefs,
      );
    } else if (propName === "className") {
      merged[propName] =
        own && injected ? injected + " " + own : own || injected;
    } else if (isPlainObjectProp(injected) && isPlainObjectProp(own)) {
      // Own is a fresh object literal every render, so there is no identity
      // to cache the merge under — merge directly.
      merged[propName] = mergician(injected, own);
    }
  }
  return merged;
};

// getRefValue and getRefValues are kept for forms compiled by older
// reflex-components-core releases, which read field values from refs.
/**
 * Get the value from a ref.
 * @param ref The ref to get the value from.
 * @returns The value.
 */
export const getRefValue = (ref) => {
  if (!ref || !ref.current) {
    return null;
  }
  if (ref.current.type === "checkbox") {
    return ref.current.checked; // chakra
  } else if (
    ref.current.className?.includes("rt-CheckboxRoot") ||
    ref.current.className?.includes("rt-SwitchRoot")
  ) {
    return ref.current.ariaChecked === "true"; // radix
  } else if (ref.current.className?.includes("rt-SliderRoot")) {
    // find the actual slider
    return ref.current.querySelector(".rt-SliderThumb")?.ariaValueNow;
  } else {
    //querySelector(":checked") is needed to get value from radio_group
    return (
      ref.current.value ??
      ref.current.querySelector?.(":checked")?.value ??
      null
    );
  }
};

/**
 * Get the values from a ref array.
 * @param refs The refs to get the values from.
 * @returns The values array.
 */
export const getRefValues = (refs) => {
  if (!refs) {
    return;
  }
  // getAttribute is used by RangeSlider because it doesn't assign value
  return refs.map((ref) =>
    ref.current
      ? ref.current.value || ref.current.getAttribute("aria-valuenow")
      : null,
  );
};

/**
 * Spread two arrays or two objects.
 * @param first The first array or object.
 * @param second The second array or object.
 * @returns The final merged array or object.
 */
export const spreadArraysOrObjects = (first, second) => {
  if (Array.isArray(first) && Array.isArray(second)) {
    return [...first, ...second];
  } else if (typeof first === "object" && typeof second === "object") {
    return { ...first, ...second };
  } else {
    throw new Error("Both parameters must be either arrays or objects.");
  }
};

// Wire key wrapping a form's ordered [name, value] entries; must match
// FORM_DATA_ENTRIES_KEY in reflex_base.utils.form.
const FORM_DATA_ENTRIES_KEY = "__reflex_form_data__";
const formDataEntries = Symbol("formDataEntries");

/**
 * Collect the fields of a submitted form.
 * @param form The form element.
 * @returns An object mapping each field name to its last value, which also
 * carries every entry so repeated names reach the backend.
 */
export const getFormData = (form) => {
  const entries = [...new FormData(form).entries()];
  return Object.defineProperty(Object.fromEntries(entries), formDataEntries, {
    value: entries,
  });
};

/**
 * Wrap the form data among an event's arguments as its ordered entries.
 *
 * Done before the event reaches Socket.IO: its binary attachment handling (a
 * form with a file input) copies objects without their symbol-keyed entries.
 * @param event The event to send.
 * @returns The event, copied with wrapped entries when it carries form data.
 */
export const encodeFormDataArgs = (event) => {
  let payload;
  for (const [name, value] of Object.entries(event.payload ?? {})) {
    const entries = value?.[formDataEntries];
    if (entries) {
      payload ??= { ...event.payload };
      payload[name] = { [FORM_DATA_ENTRIES_KEY]: entries };
    }
  }
  return payload ? { ...event, payload } : event;
};
