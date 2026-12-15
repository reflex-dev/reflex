// What every Reflex web app runs on: refs, the event queue and the events the
// browser handles by itself, and the python-semantics helpers compiled code
// calls. The connection to the backend is in utils/socket.js, which only an
// app with state bundles.
import { mergician } from "mergician";
import env from "$/env.json";
import { app, eventLoop } from "$/utils/context-registry";
import {
  RESULT_STREAM,
  SYNC_LOCAL_STORAGE,
  backend,
  event_queue,
  normalizeEvents,
  runtime,
  useLocalEventLoop,
} from "$/utils/event_loop";
// This module's own exports, passed to server-provided scripts by runScript.
import * as stateExports from "$/utils/state";
import {
  CLIENT_STATE_REF,
  getClientState,
  getClientStore,
  setClientState,
} from "$/utils/client_state";
import debounce from "$/utils/helpers/debounce";
import throttle from "$/utils/helpers/throttle";
import { localStore, sessionStore } from "$/utils/helpers/storage";
import { uploadFiles } from "$/utils/helpers/upload";
import { getRegisteredRef, refs, useRegisteredRef } from "$/utils/refs";

// What `ClientStateVar.global_value` and `global_set` compile to, exported so
// the server-provided scripts runScript evaluates can call them too.
export { getClientState, setClientState };

// These hostnames indicate that the backend and frontend are reachable via the same domain.
// They are compared with URL.hostname, which gives an IPv6 address in brackets
// and in its shortest form: "[::]" is every spelling of the IPv6 wildcard.
const SAME_DOMAIN_HOSTNAMES = ["localhost", "0.0.0.0", "[::]"];

// The registry of refs lives in utils/refs.js, which a page registering a ref
// imports alone; exported here too, for the pages and scripts that reach it
// through this module.
export { getRegisteredRef, refs, useRegisteredRef };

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
 * Get the token for the current session.
 * @returns The token, or an empty string in an app without state.
 */
export const getToken = () => backend.getToken?.() ?? "";

/** Wait until credentialed HTTP calls can use the initial session cookie. */
export const waitForSession = async () => {
  await backend.waitForSession?.();
};

/**
 * Call a function of the backend connection, which an app without state lacks.
 * @param name The name utils/socket.js registers the function under.
 * @returns The function, failing with a reason when the app has no state.
 */
const fromBackend =
  (name) =>
  (...args) => {
    if (!backend[name]) {
      throw new Error(
        `${name} needs the connection to the backend, which an app without state does not load.`,
      );
    }
    return backend[name](...args);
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
export const connect = fromBackend("connect");

/**
 * Package client-side storage values as payload to send to the
 * backend with the hydrate event
 * @param client_storage The client storage object from context.js
 * @returns payload dict of client storage values
 */
export const hydrateClientStorage = fromBackend("hydrateClientStorage");

/**
 * Remove a cookie.
 * @param name The name of the cookie.
 * @param options The domain, path and flags the cookie was set with.
 */
const removeCookie = (name, options = {}) => {
  let cookie = `${name}=; Max-Age=0`;
  if (options.domain) cookie += `; Domain=${options.domain}`;
  if (options.path) cookie += `; Path=${options.path}`;
  cookie += "; Expires=Thu, 01 Jan 1970 00:00:00 GMT";
  if (options.secure) cookie += "; Secure";
  if (options.partitioned) cookie += "; Partitioned";
  if (options.sameSite) {
    const sameSite = options.sameSite === true ? "strict" : options.sameSite;
    cookie += `; SameSite=${sameSite[0].toUpperCase()}${sameSite.slice(1).toLowerCase()}`;
  }
  // biome-ignore lint/suspicious/noDocumentCookie: the Cookie Store API is asynchronous, and not in every browser.
  document.cookie = cookie;
};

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
 * Apply a delta to the state.
 *
 * Unchanged values keep their previous identity, and a delta that changes
 * nothing returns the same state object so useReducer skips the render.
 * @param state The state to apply the delta to.
 * @param delta The delta to apply.
 * @returns The new state, or state itself if nothing changed.
 */
export const applyDelta = (state, delta) => {
  let out;
  for (const key in delta) {
    const own = Object.hasOwn(state, key);
    const value = own ? replaceEqualDeep(state[key], delta[key]) : delta[key];
    if (!own || !Object.is(value, state[key])) {
      out ??= { ...state };
      out[key] = value;
    }
  }
  return out ?? state;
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

// The source text a backend handler sends for an url built on
// `rx.get_upload_url`: the upload endpoint concatenated with JSON string
// literals, such as `((getBackendURL(env.UPLOAD)+"/a.txt")+"?v=2")`.
const UPLOAD_URL_ENDPOINT = "getBackendURL(env.UPLOAD)";
const UPLOAD_URL_TOKEN =
  /(getBackendURL\(env\.UPLOAD\))|("(?:[^"\\]|\\.)*")|([()+])/y;

/**
 * Build the url of an uploaded file from the source text a backend handler sent.
 *
 * Parses the concatenation instead of evaluating it, so no payload runs as
 * code. Concatenation is associative, so the parentheses only need to balance.
 * The endpoint must be the first operand and appear once, which keeps the url
 * on the upload origin.
 * @param {string} source The source text, which contains UPLOAD_URL_ENDPOINT.
 *
 * @returns {string | undefined} The upload url, undefined when the source is
 * anything but such a concatenation.
 */
function uploadUrlFrom(source) {
  let depth = 0;
  let afterOperand = false;
  let hasEndpoint = false;
  let suffix = "";
  UPLOAD_URL_TOKEN.lastIndex = 0;
  while (UPLOAD_URL_TOKEN.lastIndex < source.length) {
    const token = UPLOAD_URL_TOKEN.exec(source);
    if (!token) {
      return undefined;
    }
    const [, endpoint, literal, punctuation] = token;
    if (punctuation === ")") {
      if (!afterOperand || --depth < 0) {
        return undefined;
      }
    } else if (punctuation === "+") {
      if (!afterOperand) {
        return undefined;
      }
      afterOperand = false;
    } else if (afterOperand) {
      return undefined;
    } else if (punctuation === "(") {
      depth++;
    } else if (endpoint) {
      if (hasEndpoint) {
        return undefined;
      }
      hasEndpoint = afterOperand = true;
    } else {
      if (!hasEndpoint) {
        return undefined;
      }
      try {
        suffix += JSON.parse(literal);
      } catch {
        return undefined;
      }
      afterOperand = true;
    }
  }
  if (!afterOperand || depth !== 0) {
    return undefined;
  }
  return `${getBackendURL(env.UPLOAD)}${suffix}`;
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
    backend.getToken?.(),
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
    removeCookie(event.payload.key, event.payload.options);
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
    const a = document.createElement("a");
    a.hidden = true;
    let href = event.payload.url;
    if (typeof href === "string" && href.includes(UPLOAD_URL_ENDPOINT)) {
      href = uploadUrlFrom(href);
      if (href === undefined) {
        console.error(
          "Blocked _download of an upload url that is not a string concatenation.",
        );
        return;
      }
    }
    a.href = href;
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
      // The backend awaits the result: an error is its to handle. Sending it
      // is utils/socket.js's, reached through the registry; only the backend
      // sends a rid, so an app without state never gets here.
      void backend.sendScriptResult(socket, event.payload.rid, () =>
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
    backend.sendEvent(event, socket, params);
  }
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
 * @returns The target result. In an app with state, a debounced call gets the
 *   stream of the dispatch its window ends with, a throttled-out one the
 *   stream of the last dispatch while it is open, and a skipped one a stream
 *   already completed. In an app without state, nothing reports a result:
 *   only a call that runs immediately returns one.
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
  // The result streams of utils/socket.js, through the registry: only a
  // backend reports results.
  const results = backend.results;
  if (event_actions?.temporal && temporal_handler && !temporal_handler()) {
    return results?.completed();
  }

  const invokeTarget = () => target(...args);
  const resolved_action_key = action_key ?? target.toString();

  let throttle_key;
  if (event_actions?.throttle) {
    throttle_key = `${resolved_action_key}__${event_actions.throttle}`;
    if (!throttle(resolved_action_key, event_actions.throttle)) {
      return results?.throttled(throttle_key);
    }
  }
  let result;
  if (!event_actions?.debounce) {
    result = invokeTarget();
  } else if (results) {
    result = results.debounced(
      `${resolved_action_key}__${event_actions.debounce}`,
      (run) => debounce(resolved_action_key, run, event_actions.debounce),
      invokeTarget,
    );
  } else {
    debounce(resolved_action_key, invokeTarget, event_actions.debounce);
  }
  return throttle_key === undefined || !results
    ? result
    : results.recordThrottled(throttle_key, result);
};

/**
 * Queue events in an app without state: there is no backend, so they are the
 * events the browser handles by itself (a redirect, a script, a download),
 * and nothing is ever sent. The event loop in utils/event_loop.js calls it,
 * so that the root of such an app runs without this module.
 * @param events The events, as a page dispatches them.
 * @param args The arguments of the trigger, such as the DOM event.
 * @param event_actions The event actions of the trigger.
 * @param navigate The navigate function of the router.
 * @param params The ref to the route params.
 * @returns What applyEventActions returns.
 */
runtime.addLocalEvents = (events, args, event_actions, navigate, params) => {
  const _events = normalizeEvents(events);
  return applyEventActions(
    () => queueEvents(_events, null, false, navigate, params),
    Object.assign({}, event_actions, ..._events.map((e) => e.event_actions)),
    args,
    _events.map((e) => e.name).join("+++"),
    // A temporal event is dropped while the backend is away, as it always is here.
    () => false,
  );
};

/**
 * Establish the event loop for a React Router page: over the websocket when
 * the app has state, in the browser alone when it has none.
 * @param dispatch The reducer dispatch function to update state.
 * @param initial_events The initial app events.
 * @param client_storage The client storage object from context.js
 *
 * @returns [addEvents, connectErrors] -
 *   addEvents is used to queue an event, and
 *   connectErrors is an array of reactive js error from the websocket connection (or null if connected).
 */
export const useEventLoop = (dispatch, initial_events, client_storage) =>
  // Whether the app has state is settled before the first render, so the
  // same hooks run on every one.
  (backend.useEventLoop ?? useLocalEventLoop)(
    dispatch,
    initial_events,
    client_storage,
  );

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
