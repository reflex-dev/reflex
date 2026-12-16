// The connection to the backend: the socket, the session, the browser storage
// the backend state syncs with, and the event loop that drives them. Only an
// app with state imports this module (from its compiled utils/context), so an
// app without state bundles neither it nor socket.io and the cookie library.
import io from "socket.io-client";
import env from "$/env.json";
import Cookies from "universal-cookie";
import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router";
import { app } from "$/utils/context-registry";
import {
  RESULT_STREAM,
  SYNC_LOCAL_STORAGE,
  backend,
  event_queue,
  locationRef,
  normalizeEvents,
  useEventRoute,
} from "$/utils/event_loop";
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
import { parseJson } from "$/utils/helpers/json";
import {
  EVENT_TOO_LARGE,
  frameSize,
  limitEventSize,
  messageSize,
} from "$/utils/helpers/message_size";
import showError from "$/utils/helpers/show_error";
import {
  localStore,
  sessionStorageDenied,
  sessionStore,
} from "$/utils/helpers/storage";
import { refs } from "$/utils/refs";
import {
  ReflexEvent,
  applyEventActions,
  encodeFormDataArgs,
  generateUUID,
  getBackendURL,
  isBackendDisabled,
  processEvent,
  queueEvents,
} from "$/utils/state";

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

// Global variable to hold the token.
let token;

// Share cookie exchange and refresh requests in this tab.
let initialSessionExchange;

// create cookie instance
const cookies = new Cookies();

// The event that sends browser storage values to the backend.
const UPDATE_VARS_INTERNAL =
  "reflex___state____update_vars_internal_state.update_vars_internal";

// Synced localStorage values sent to the backend and not yet echoed back, by
// state key, oldest first, with this tab's localStorage write count at the send.
const sentStorageValues = {};
// Bounds a key whose echoes a get_delta override changes, so they never match.
const MAX_SENT_STORAGE_VALUES = 256;
// This tab's localStorage write count, and its last write by storage name
// (vars of different state keys may share one).
let localStorageWrites = 0;
const lastLocalStorageWrites = {};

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

/** Namespace browser state by the backend URL, including its port and path. */
const sessionStorageKey = () => `reflex:${getBackendURL(EVENTURL).href}`;
const LEGACY_TOKEN_STORAGE_KEY = "token";
const clientTokenStorageKey = () => `${sessionStorageKey()}:token`;
const sessionRefreshStorageKey = () => `${sessionStorageKey()}:expires_at`;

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
 * @param max The limit the server announced.
 * @returns The error to fail the send with.
 */
const reportEventTooLarge = (event, { size, max }) => {
  const error = new RangeError(
    `The event ${event.name} is too large to send (${size} of the ${max} bytes the backend accepts in one message). Send less data, upload files with rx.upload, or raise REFLEX_SOCKET_MAX_HTTP_BUFFER_SIZE on the backend.`,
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
 * Send an event to the backend over the socket.
 * @param event The event to send.
 * @param socket The socket object to send the event on.
 * @param params The params object from useParams
 */
const sendEvent = (event, socket, params) => {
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
  const last_reload =
    parseInt(sessionStore().getItem(LAST_RELOADED_KEY), 10) || 0;
  // A page without sessionStorage forgets the reload, so it would loop.
  if (
    !sessionStorageDenied() &&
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
    const size = messageSize(encoded, transport);
    if (size > engine._maxPayload) {
      const unit = transport === "websocket" ? "characters" : "bytes";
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
  socket.current.on("event", (update) => {
    // Skip unknown substates in both reducer and client-storage updates.
    const delta = withoutUnknownSubstates(update.delta);
    try {
      if (delta) {
        for (const substate in delta) {
          dispatch[substate](delta[substate]);
        }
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
  const [navigate, params, location] = useEventRoute();
  const prevLocationRef = useRef(location);
  const [searchParams] = useSearchParams();
  const [connectErrors, setConnectErrors] = useState([]);
  const mounted = useRef(false);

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

// utils/state.js reaches these through the registry: it cannot import this
// module, which an app without state leaves out of its bundle.
Object.assign(backend, {
  connect,
  getToken,
  hydrateClientStorage,
  // The result streams applyEventActions returns for a call it does not run.
  results: {
    completed: () => ResultStream.completed(),
    debounced: debouncedResult,
    recordThrottled,
    throttled: throttledResult,
  },
  sendEvent,
  sendScriptResult,
  useEventLoop,
  waitForSession,
});
