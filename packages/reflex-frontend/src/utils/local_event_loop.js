// The event loop of an app compiled without state, which only that app's
// context module imports. utils/state.js does not re-export it, so an app with
// state builds without it.
import { useCallback, useEffect, useRef } from "react";
import { useNavigate, useParams } from "react-router";
import { ResultStream } from "$/utils/event_results";
// The runtime's exports, passed to the scripts runLocalScript runs.
import * as runtimeExports from "$/utils/runtime";
import {
  applyEventActions,
  applyFrontendEvent,
  isFrontendEvent,
  normalizeEvents,
} from "$/utils/runtime";

/**
 * Run a script in an app without state.
 *
 * Like ``runScript`` in utils/transport.js, without the transport: the script
 * sees every export of utils/runtime.js (compiled callbacks call
 * ``ReflexEvent``), ``addEvents``, ``navigate`` and ``params``. The exports of
 * utils/state.js would keep the transport it re-exports in the bundle.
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
