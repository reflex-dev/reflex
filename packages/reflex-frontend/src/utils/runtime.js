// What every Reflex app runs on: the helpers compiled pages call, events, and
// the events the browser applies itself. Apps import it through
// utils/state.js, which also re-exports the backend connection of
// utils/transport.js.
import { mergician } from "mergician";
import Cookies from "universal-cookie";
import { useCallback, useEffect, useRef } from "react";
import { useNavigate, useParams } from "react-router";
import { eventLoop } from "$/utils/context-registry";
// This module's own exports, passed to the scripts runLocalScript runs.
import * as runtimeExports from "$/utils/runtime";
import {
  CLIENT_STATE_REF,
  getClientState,
  getClientStore,
  setClientState,
} from "$/utils/client_state";
import {
  ResultStream,
  debouncedResult,
  recordThrottled,
  throttledResult,
} from "$/utils/event_results";
import debounce from "$/utils/helpers/debounce";
import throttle from "$/utils/helpers/throttle";
import { localStore, sessionStore } from "$/utils/web_storage";

// What `ClientStateVar.global_value` and `global_set` compile to, exported so
// the server-provided scripts runScript evaluates can call them too.
export { getClientState, setClientState };

// Dictionary holding component references. Internal: not covered by any
// compatibility guarantee. Framework vars reach it through `Var._as_ref()`,
// whose var data imports `refs`. It is also published as a global, only so
// code written against 0.10 that reads `refs[...]` without the import keeps
// working; a module that binds its own `refs` shadows the global.
export const refs = {};
globalThis.refs = refs;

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
export const normalizeEvents = (events) => {
  const normalized = [];
  appendEvents(events, normalized);
  return normalized;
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
 * Invoke an event's result callback, if it declared one.
 *
 * A callback sent by the backend arrives as a string built by
 * ``format_queue_events``, which references ``addEvents`` and ``ReflexEvent``;
 * ``runScript`` provides them.
 * @param event The event whose callback to run.
 * @param eval_result The value to pass to the callback, awaited if thenable.
 * @param runScript Runs a script with the given ``addEvents`` in scope.
 */
const applyResultCallback = async (event, eval_result, runScript) => {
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
      ? runScript(event.payload.callback, addEvents)
      : event.payload.callback;
  callback(final_result);
};

/**
 * Run an event's code, then its result callback, logging what either throws.
 * @param event The event, whose name labels the log.
 * @param run Runs the event's code and returns its result.
 * @param runScript Runs a script with the given ``addEvents`` in scope.
 */
const applyCodeEvent = async (event, run, runScript) => {
  try {
    await applyResultCallback(event, run(), runScript);
  } catch (e) {
    console.log(event.name, e);
    if (window?.onerror) {
      window.onerror(e.message, null, null, null, e);
    }
  }
};

/**
 * Run the script of a ``_call_script`` event, or of a ``_call_function`` event
 * whose function arrived as a string.
 * @param event The event.
 * @param navigate The navigate function from useNavigate.
 * @param runScript Runs a script with the given ``addEvents`` in scope.
 */
const applyScriptEvent = async (event, navigate, runScript) => {
  // User code dispatches through addEvents like compiled event triggers do;
  // late-bound so a remounted EventLoopProvider is picked up.
  const addEvents = (...args) => eventLoop.addEvents(...args);
  await applyCodeEvent(
    event,
    () =>
      event.name === "_call_script"
        ? runScript(event.payload.javascript_code, addEvents)
        : runScript(event.payload.function, addEvents)(),
    runScript,
  );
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
 * The events the browser applies itself, by name; any other goes to the
 * backend. A handler returns true when it changed browser storage, which the
 * browser storage vars of an app with state mirror.
 * @type {Record<string, (event: any, navigate: any, runScript: any) => any>}
 */
const frontendEvents = {
  _redirect: (event, navigate) => {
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
  },

  _download: (event) => {
    const a = document.createElement("a");
    a.hidden = true;
    a.href = event.payload.url;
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
  },

  _set_focus: (event) => {
    const current = resolveRef(event.payload)?.current;
    if (current === undefined || current?.focus === undefined) {
      console.error(
        `No element found for ${event.payload.id ?? event.payload.ref} in _set_focus`,
      );
    } else {
      current.focus();
    }
  },

  _blur_focus: (event) => {
    const current = resolveRef(event.payload)?.current;
    if (current === undefined || current?.blur === undefined) {
      console.error(
        `No element found for ${event.payload.id ?? event.payload.ref} in _blur_focus`,
      );
    } else {
      current.blur();
    }
  },

  // A speculative update, shown until the backend sends the var.
  _dispatch_value: (event) => {
    const dispatchSubstate = eventLoop.dispatch[event.payload.state];
    if (dispatchSubstate === undefined) {
      console.warn(
        `No state ${event.payload.state} is mounted to dispatch a value to.`,
      );
    } else {
      dispatchSubstate(event.payload.delta);
    }
  },

  _set_value: (event) => {
    const current = resolveRef(event.payload)?.current;
    if (current) {
      current.value = event.payload.value;
    }
  },

  // Backend reads and writes go to the shared store directly, so a var that no
  // component renders is still reachable.
  _client_state_set: (event) => {
    setClientState(event.payload.var_name, event.payload.value);
  },

  _client_state_get: (event, navigate, runScript) =>
    applyCodeEvent(
      event,
      () => getClientState(event.payload.var_name),
      runScript,
    ),

  _call_function: (event, navigate, runScript) =>
    typeof event.payload.function === "string"
      ? applyScriptEvent(event, navigate, runScript)
      : applyCodeEvent(event, () => event.payload.function(), runScript),

  _call_script: applyScriptEvent,

  _remove_cookie: (event) => {
    new Cookies().remove(event.payload.key, { ...event.payload.options });
    return true;
  },

  _clear_local_storage: () => {
    localStore().clear();
    return true;
  },

  _remove_local_storage: (event) => {
    localStore().removeItem(event.payload.key);
    return true;
  },

  _clear_session_storage: () => {
    sessionStore().clear();
    return true;
  },

  _remove_session_storage: (event) => {
    sessionStore().removeItem(event.payload.key);
    return true;
  },
};

/**
 * Check whether the browser applies an event itself.
 * @param event The event to check.
 * @returns True for an event applyFrontendEvent applies, false for one that
 *   goes to the backend.
 */
export const isFrontendEvent = (event) =>
  Object.hasOwn(frontendEvents, event.name);

/**
 * Apply an event the browser handles without the backend.
 * @param event An event isFrontendEvent accepts.
 * @param navigate The navigate function from useNavigate.
 * @param runScript Runs a script with the given ``addEvents`` in scope.
 * @returns Whether the event changed browser storage.
 */
export const applyFrontendEvent = async (event, navigate, runScript) =>
  (await frontendEvents[event.name](event, navigate, runScript)) === true;

/**
 * Run a script in an app without state.
 *
 * Like ``runScript`` in utils/transport.js, without the transport: the script
 * sees every export of this module (compiled callbacks call ``ReflexEvent``),
 * ``addEvents``, ``navigate`` and ``params``. The exports of utils/state.js
 * would keep the transport it re-exports in the bundle.
 * @param code The JavaScript source to run.
 * @param addEvents The late-bound event dispatcher for this call.
 * @param navigate The navigate function from useNavigate.
 * @param params The params object from useParams.
 * @returns The completion value of the script.
 */
let evalLocalScript;
const runLocalScript = (code, addEvents, navigate, params) => {
  evalLocalScript ??= new Function(
    ...Object.keys(runtimeExports),
    "addEvents",
    "navigate",
    "params",
    "code",
    '"use strict"; return eval(code);',
  );
  return evalLocalScript(
    ...Object.values(runtimeExports),
    addEvents,
    navigate,
    params,
    code,
  );
};

// The connection errors of an app without state: there is no connection.
const NO_CONNECT_ERRORS = Object.freeze([]);

/**
 * Establish the event loop of an app compiled without state.
 *
 * The app has no backend, so nothing connects: events the browser handles
 * itself are applied in dispatch order, and any other event is reported as an
 * error.
 * @returns [addEvents, connectErrors], like useEventLoop in utils/transport.js.
 */
export const useLocalEventLoop = () => {
  const navigate = useNavigate();
  const paramsR = useParams();
  // A splat route's segments are kept as a list, so the values are not all strings.
  const params = useRef(
    /** @type {Record<string, string | string[] | undefined>} */ (paramsR),
  );

  useEffect(() => {
    const { "*": splat, ...remainingParams } = paramsR;
    if (splat) {
      params.current = { ...remainingParams, splat: splat.split("/") };
    } else {
      params.current = remainingParams;
    }
  }, [paramsR]);

  // Events wait here in dispatch order, and each drain takes the next one: an
  // event dispatched while an earlier one awaits still runs after the events
  // queued before it, as in the transport's queue.
  const queue = useRef([]);

  const addEvents = useCallback((events, args, event_actions) => {
    const _events = normalizeEvents(events);
    event_actions = Object.assign(
      {},
      event_actions,
      ..._events.map((e) => e.event_actions),
    );
    const runScript = (code, addEvents) =>
      runLocalScript(code, addEvents, navigate, params);
    const drain = async () => {
      const queued = queue.current.shift();
      if (queued === undefined) {
        return;
      }
      const [event, stream] = queued;
      try {
        if (isFrontendEvent(event)) {
          await applyFrontendEvent(event, navigate, runScript);
        } else {
          console.error(
            `The event "${event.name}" needs the backend, but this app is compiled without state (rx.App(enable_state=False)).`,
          );
        }
      } catch (error) {
        stream.fail(error);
        throw error;
      } finally {
        // Like a frontend event of an app with state, an event's stream
        // completes once it was applied (or dropped), without values.
        stream.close();
        // Continue draining queued events even if this one fails.
        await drain();
      }
    };
    return applyEventActions(
      () => {
        const streams = _events.map(() => new ResultStream());
        queue.current.push(..._events.map((event, i) => [event, streams[i]]));
        // A failed event fails its stream; log it too, so it stays visible
        // when nobody awaits the stream.
        drain().catch((error) =>
          console.error("Error dispatching events:", error),
        );
        return ResultStream.merge(streams);
      },
      event_actions,
      args,
      _events.map((e) => e.name).join("+++"),
      // Temporal events are dropped while the backend is down, and this app
      // has none.
      () => false,
    );
  }, []);

  return [addEvents, NO_CONNECT_ERRORS];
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

/***
 * Python-semantics str.lstrip: remove leading characters in the given set.
 * @param {string} s The string to strip.
 * @param {string?} chars Characters to remove; null/undefined strips whitespace.
 * @returns {string} The stripped string.
 */
export const pyLstrip = (s, chars) => {
  if (chars == null) return s.trimStart();
  const charSet = new Set(chars);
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
  if (chars == null) return s.trimEnd();
  const charSet = new Set(chars);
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
export const pyStrip = (s, chars) =>
  chars == null ? s.trim() : pyRstrip(pyLstrip(s, chars), chars);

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
 * Python-semantics str.title(): a character is upper-cased after a character
 * that is not cased and lower-cased after one that is, so a word starts after
 * a hyphen, an apostrophe, a digit or any whitespace.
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
        mapped = char.toUpperCase();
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
