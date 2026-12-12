// Plain WebSocket transport speaking the Reflex JSON event protocol: each
// frame is a JSON array `[event_name, payload]`. Mirrors the socket.io-client
// surface that state.js and upload.js rely on: connected, connect(),
// disconnect(), emit(), on(), once(), auth, io.opts.query, and _callbacks;
// oversize() stands in for socket.io's packet size internals.
import { parseJsonLenient, undefinedToNull } from "$/utils/helpers/json";

// Protocol-level message names (must match reflex/event_namespace.py).
const CONNECT_MESSAGE = "_connect";
const HANDSHAKE_MESSAGE = "_handshake";
const PING_MESSAGE = "_ping";
const PONG_MESSAGE = "_pong";
const OPEN_MESSAGE = "_open";
const OPENED_MESSAGE = "_opened";
const CHANNEL_ERROR_MESSAGE = "_error";

// Close reason prefix of a connect frame the backend refused for its size; the
// limit follows it (must match reflex/event_namespace.py).
const MAX_MESSAGE_SIZE_REASON = "max_message_size=";

// The code of the error that reports such a refused hydrate (must match
// ClientErrorType.HYDRATION_PAYLOAD_TOO_LARGE in reflex_base/constants/event.py).
export const HYDRATION_PAYLOAD_TOO_LARGE = "hydration_payload_too_large";

// Backend protocol version that speaks channels. A backend older than this
// closes the connection on a binary frame, so channels stay shut until the
// handshake proves otherwise.
const CHANNEL_PROTOCOL_VERSION = 2;

// Binary frames align every attachment to this boundary, so a handler can
// view one as a Float64Array without copying.
const FRAME_ALIGNMENT = 8;

// Reused across frames: both are stateless, and a channel streaming binary
// would otherwise allocate one per message.
const TEXT_ENCODER = new TextEncoder();
const TEXT_DECODER = new TextDecoder();

// Messages a channel buffers while it is not open, oldest dropped first.
const MAX_QUEUED_CHANNEL_MESSAGES = 64;

// Attachments one channel message may carry (must match
// reflex.channels.MAX_MESSAGE_BUFFERS). The backend closes the connection over
// a frame that breaks its limits, so they are enforced here, where the mistake
// is, rather than losing the app's socket for it.
const MAX_MESSAGE_BUFFERS = 64;

// A channel handle reports its own lifecycle under these names, so a message
// may not use them (must match reflex.channels.RESERVED_EVENTS). Names
// starting with an underscore are reserved too: the channel protocol uses them.
const LIFECYCLE_EVENTS = new Set(["connect", "disconnect", "error"]);

// Names a channel can be registered under (must match reflex.channels).
const CHANNEL_NAME_PATTERN = /^[A-Za-z0-9_./:-]{1,64}$/;

/**
 * Whether a channel message name is reserved for the handle or the protocol.
 * @param event The message name.
 * @returns Whether an application message may not use it.
 */
const isReservedEvent = (event) =>
  LIFECYCLE_EVENTS.has(event) || event.startsWith("_");

/**
 * Report an error without throwing it into the code that found it.
 * @param error The error to report.
 */
const report = (error) => (globalThis.reportError ?? console.error)(error);

/**
 * Serialize one channel message: binary when it carries attachments.
 * @param event The message name.
 * @param data The JSON metadata.
 * @param channel The channel name.
 * @param buffers Binary attachments (ArrayBuffers or typed arrays).
 * @returns The serialized frame, text or binary.
 */
const channelFrame = (event, data, channel, buffers) =>
  buffers?.length
    ? encodeChannelFrame(event, data, channel, buffers)
    : stringifyFrame([event, data, channel]);

/**
 * Whether a parsed frame names a channel, which only a channel message does.
 * @param message The parsed frame.
 * @returns Whether it carries a channel name after the event and its payload.
 */
const isChannelMessage = (message) =>
  Array.isArray(message) && message.length > 2;

/**
 * Parse a serialized frame back into its message.
 * @param frame The serialized text or binary frame.
 * @returns The parsed message, or undefined if malformed.
 */
const decodeFrame = (frame) =>
  typeof frame === "string"
    ? parseJsonLenient(frame, undefined)
    : decodeChannelFrame(frame);

/**
 * The size a serialized frame occupies on the wire.
 * @param frame The serialized text or binary frame.
 * @returns The size in bytes.
 */
const frameByteLength = (frame) =>
  typeof frame === "string"
    ? TEXT_ENCODER.encode(frame).byteLength
    : frame.byteLength;

/**
 * Whether a serialized frame is over the backend's inbound message limit.
 *
 * Mirrors the check the backend applies before closing the connection: the
 * limit counts UTF-8 bytes, and UTF-8 is 1-4 bytes per character, so a text
 * frame is only measured exactly when the cheap bounds cannot settle it.
 * @param frame The serialized text or binary frame.
 * @param limit The limit in bytes; falsy while it is unknown.
 * @returns Whether the frame exceeds it.
 */
const exceedsMessageLimit = (frame, limit) => {
  if (!limit) {
    return false;
  }
  if (typeof frame === "string") {
    if (frame.length > limit) {
      return true;
    }
    if (frame.length * 4 <= limit) {
      return false;
    }
  }
  return frameByteLength(frame) > limit;
};

/**
 * Describe a frame over the backend's inbound message limit.
 * @param subject What the frame carries, starting the sentence.
 * @param frame The serialized frame.
 * @param limit The limit in bytes.
 * @returns The description, for the caller to finish with the consequence.
 */
const oversizedMessage = (subject, frame, limit) =>
  `${subject} is ${frameByteLength(frame)} bytes, over the ${limit} the ` +
  "backend accepts (REFLEX_SOCKET_MAX_HTTP_BUFFER_SIZE)";

/**
 * The error for a connect frame over the backend's inbound message limit.
 *
 * Every retry would carry the same hydrate, so the code marks it as final.
 * @param size The size of the connect frame.
 * @param limit The limit; falsy when the backend did not name it.
 * @param unit What the size and the limit count.
 * @returns The error.
 */
export const hydrationTooLargeError = (size, limit, unit = "bytes") => {
  /** @type {Error & { code?: string }} */
  const error = new Error(
    `Hydration payload (${size} ${unit}) exceeds the server limit` +
      (limit ? ` (${limit} ${unit})` : "") +
      ". Reduce browser storage data and reload.",
  );
  error.code = HYDRATION_PAYLOAD_TOO_LARGE;
  return error;
};

/**
 * Serialize an outgoing frame.
 * @param frame The frame array to serialize.
 * @returns The JSON string.
 */
const stringifyFrame = (frame) => JSON.stringify(frame, undefinedToNull);

/**
 * Whether a value is binary data an attachment can carry.
 *
 * Checked by tag rather than instanceof, so buffers from another realm (an
 * iframe, a worker) and shared buffers qualify.
 * @param value The candidate attachment.
 * @returns Whether it is an ArrayBuffer, SharedArrayBuffer or view of one.
 */
const isBinary = (value) =>
  ArrayBuffer.isView(value) ||
  ["[object ArrayBuffer]", "[object SharedArrayBuffer]"].includes(
    Object.prototype.toString.call(value),
  );

/**
 * View any binary value as bytes without copying it.
 * @param buffer An ArrayBuffer, SharedArrayBuffer, typed array or DataView.
 * @returns A Uint8Array over the same memory.
 */
const asBytes = (buffer) =>
  ArrayBuffer.isView(buffer)
    ? new Uint8Array(buffer.buffer, buffer.byteOffset, buffer.byteLength)
    : new Uint8Array(buffer);

/**
 * Bytes of padding needed to reach the next attachment boundary.
 * @param offset The current offset.
 * @returns The padding length.
 */
const padding = (offset) =>
  (FRAME_ALIGNMENT - (offset % FRAME_ALIGNMENT)) % FRAME_ALIGNMENT;

/**
 * Serialize a channel message carrying binary attachments.
 * @param event The message name.
 * @param data The JSON metadata.
 * @param channel The channel name.
 * @param buffers The binary attachments.
 * @returns The frame as an ArrayBuffer.
 */
export const encodeChannelFrame = (event, data, channel, buffers) => {
  const views = buffers.map(asBytes);
  const header = TEXT_ENCODER.encode(
    stringifyFrame([event, data, channel, views.map((v) => v.byteLength)]),
  );
  let size = 4 + header.byteLength;
  for (const view of views) {
    size += padding(size) + view.byteLength;
  }
  const frame = new ArrayBuffer(size);
  const bytes = new Uint8Array(frame);
  new DataView(frame).setUint32(0, header.byteLength, true);
  bytes.set(header, 4);
  let offset = 4 + header.byteLength;
  for (const view of views) {
    offset += padding(offset);
    bytes.set(view, offset);
    offset += view.byteLength;
  }
  return frame;
};

/**
 * Deserialize a binary channel frame.
 * @param frame The received ArrayBuffer.
 * @returns [event, data, channel, buffers], or undefined if malformed.
 */
export const decodeChannelFrame = (frame) => {
  if (frame.byteLength < 4) {
    return undefined;
  }
  const headerSize = new DataView(frame).getUint32(0, true);
  if (4 + headerSize > frame.byteLength) {
    return undefined;
  }
  const header = parseJsonLenient(
    TEXT_DECODER.decode(new Uint8Array(frame, 4, headerSize)),
    undefined,
  );
  if (!Array.isArray(header) || !Array.isArray(header[3])) {
    return undefined;
  }
  const [event, data, channel, lengths] = header;
  const buffers = [];
  let offset = 4 + headerSize;
  for (const length of lengths) {
    offset += padding(offset);
    if (offset + length > frame.byteLength) {
      return undefined;
    }
    buffers.push(new Uint8Array(frame, offset, length));
    offset += length;
  }
  return [event, data, channel, buffers];
};

/**
 * Local handler registry shared by the transport and its channels.
 *
 * Handlers are keyed with socket.io's "$"-prefixed convention because
 * upload.js reads `socket._callbacks.$event` directly.
 */
class LocalEmitter {
  /**
   * Create an emitter with no handlers registered.
   */
  constructor() {
    this._callbacks = {};
  }

  /**
   * Register a handler for an event.
   * @param event The event name.
   * @param fn The handler function.
   */
  on(event, fn) {
    (this._callbacks["$" + event] ??= []).push(fn);
  }

  /**
   * Register a handler for the next time an event is emitted only.
   * @param event The event name.
   * @param fn The handler function.
   */
  once(event, fn) {
    const handler = (...args) => {
      this.off(event, handler);
      fn(...args);
    };
    this.on(event, handler);
  }

  /**
   * Remove a handler, every handler for an event, or all of them.
   * @param event The event name; omit to remove all handlers.
   * @param fn The handler to remove; omit to remove all handlers for event.
   */
  off(event, fn) {
    if (event === undefined) {
      this._callbacks = {};
      return;
    }
    if (fn === undefined) {
      delete this._callbacks["$" + event];
      return;
    }
    const handlers = this._callbacks["$" + event];
    const ix = handlers ? handlers.indexOf(fn) : -1;
    if (ix !== -1) {
      handlers.splice(ix, 1);
    }
  }

  /**
   * Invoke the registered handlers for a local event.
   * @param event The event name.
   * @param args The handler arguments.
   */
  _emitLocal(event, ...args) {
    const handlers = this._callbacks["$" + event];
    if (handlers === undefined) {
      return;
    }
    // A copy: a handler may remove itself, or add one, while this runs.
    for (const fn of [...handlers]) {
      try {
        fn(...args);
      } catch (error) {
        // A failing handler must not skip the others, nor abort the
        // transport bookkeeping that is reporting the event.
        report(error);
      }
    }
  }
}

// Channel handles by name, and the transport they currently ride. A handle
// outlives every transport: the event loop recreates the socket on remount and
// hot reload, and a channel must survive that without its consumer
// re-registering handlers.
const channels = new Map();
let activeTransport = null;
let channelsUnsupportedReason = null;

class ReflexChannel extends LocalEmitter {
  /**
   * Create a channel handle. Use getChannel() instead of constructing one.
   *
   * Handlers live on the channel rather than on the transport, whose table
   * the event loop clears wholesale with socket.off() on unmount.
   * @param name The channel name, matching the backend registration.
   */
  constructor(name) {
    super();
    this.name = name;
    this.connected = false;
    this._queue = [];
    this._transport = null;
  }

  /**
   * Send a message to the channel's backend, buffering until it is open.
   * @param event The message name.
   * @param data The JSON metadata.
   * @param buffers Binary attachments (ArrayBuffers or typed arrays).
   */
  emit(event, data, buffers = []) {
    // The backend closes the app's socket over a frame it cannot read, so a
    // malformed message is refused here, where the mistake is.
    if (typeof event !== "string" || event === "") {
      throw new TypeError(
        `Channel message name must be a non-empty string, not ${String(event)}.`,
      );
    }
    if (isReservedEvent(event)) {
      throw new Error(
        `Channel message name "${event}" is reserved: this handle reports its ` +
          'own lifecycle under it, names starting with "_" belong to the ' +
          "channel protocol, and the backend refuses both.",
      );
    }
    if (!Array.isArray(buffers) || !buffers.every(isBinary)) {
      throw new TypeError(
        `Channel message "${event}" attachments must be an array of ` +
          "ArrayBuffers or typed arrays; read a Blob with " +
          "`await blob.arrayBuffer()` first.",
      );
    }
    if (buffers.length > MAX_MESSAGE_BUFFERS) {
      throw new Error(
        `Channel message "${event}" carries ${buffers.length} attachments, ` +
          `over the ${MAX_MESSAGE_BUFFERS} a frame may hold.`,
      );
    }
    // Serialize now, connected or not: a queued frame must carry what was
    // emitted, not whatever the caller's payload and typed arrays hold by the
    // time the channel opens.
    const frame = channelFrame(event, data, this.name, buffers);
    const limit = this._transport?._maxMessageSize;
    if (exceedsMessageLimit(frame, limit)) {
      throw new Error(
        oversizedMessage(`Channel message "${event}"`, frame, limit) + ".",
      );
    }
    if (this.connected && this._transport) {
      this._transport._send(frame);
      return;
    }
    if (this._queue.length >= MAX_QUEUED_CHANNEL_MESSAGES) {
      // The backend is unreachable and the producer is not waiting for
      // "connect"; drop the oldest rather than grow without bound.
      this._queue.shift();
    }
    this._queue.push(frame);
  }

  /**
   * Open the channel on a newly connected transport.
   * @param transport The connected transport.
   */
  _attach(transport) {
    this._transport = transport;
    transport._send(stringifyFrame([OPEN_MESSAGE, null, this.name]));
  }

  /**
   * Report the transport going away; queued messages survive for the next one.
   * @param reason The disconnect reason.
   */
  _detach(reason) {
    this._transport = null;
    if (this.connected) {
      this.connected = false;
      this._emitLocal("disconnect", reason);
    }
  }

  /**
   * Report a queued message dropped for being over the backend's limit.
   * @param frame The serialized frame.
   * @param limit The limit in bytes.
   */
  _dropOversized(frame, limit) {
    this._emitLocal("error", {
      code: "message_too_large",
      message:
        oversizedMessage("A queued channel message", frame, limit) +
        "; it was dropped.",
    });
  }

  /**
   * Report that this deployment cannot carry channels at all.
   * @param reason Why channels are unavailable.
   */
  _unsupported(reason) {
    this._emitLocal("error", { code: "channels_unsupported", message: reason });
  }

  /**
   * Dispatch one message received for this channel.
   * @param event The message name.
   * @param data The JSON metadata.
   * @param buffers Binary attachments, as Uint8Array views.
   */
  _receive(event, data, buffers) {
    if (event === OPENED_MESSAGE) {
      if (this._transport === null || this.connected) {
        // A straggler from a transport this channel is no longer on (the
        // queue belongs to whichever it attaches to next), or the answer to
        // an open sent twice.
        return;
      }
      this.connected = true;
      const queued = this._queue;
      this._queue = [];
      flushFrames(this._transport, queued);
      this._emitLocal("connect");
      return;
    }
    if (event === CHANNEL_ERROR_MESSAGE) {
      this._emitLocal("error", data);
      return;
    }
    if (isReservedEvent(event)) {
      // The backend rejects these names; a frame carrying one is not from a
      // Reflex backend and must not be mistaken for the handle's own events.
      console.error(`Ignoring channel message named "${event}" (reserved)`);
      return;
    }
    this._emitLocal(event, data, buffers);
  }
}

/**
 * Get the handle for a named channel, creating it on first use.
 * @param name The channel name, matching the backend registration.
 * @returns The channel handle.
 */
export const getChannel = (name) => {
  if (typeof name !== "string" || !CHANNEL_NAME_PATTERN.test(name)) {
    throw new TypeError(
      `Invalid channel name ${String(name)}: expected 1-64 characters from ` +
        "[A-Za-z0-9_./:-].",
    );
  }
  let channel = channels.get(name);
  if (channel === undefined) {
    channel = new ReflexChannel(name);
    channels.set(name, channel);
    if (channelsUnsupportedReason !== null) {
      // After this turn: the caller registers its "error" handler on the
      // handle we are still returning.
      const reason = channelsUnsupportedReason;
      queueMicrotask(() => channel._unsupported(reason));
    } else if (activeTransport !== null) {
      channel._attach(activeTransport);
    }
  }
  return channel;
};

/**
 * Declare that channels cannot run against this backend, failing every handle.
 * @param reason Why channels are unavailable.
 */
export const disableChannels = (reason) => {
  if (channelsUnsupportedReason === reason) {
    // Already reported; a remount must not fire "error" at every consumer again.
    return;
  }
  channelsUnsupportedReason = reason;
  activeTransport = null;
  for (const channel of channels.values()) {
    channel._detach(reason);
    channel._unsupported(reason);
  }
};

/**
 * The error reported for an event message over the backend's limit.
 * @param name The event name.
 * @param frame The serialized frame.
 * @param limit The limit in bytes.
 * @returns The error, naming the event it dropped in `event`.
 */
const oversizedEventError = (name, frame, limit) => {
  /** @type {Error & { event?: string }} */
  const error = new Error(
    oversizedMessage(`Message "${name}"`, frame, limit) + "; it was not sent.",
  );
  error.event = name;
  return error;
};

/**
 * Report a queued frame dropped for being over the backend's limit: to its
 * channel, or as an error for an event.
 * @param frame The serialized text or binary frame.
 * @param limit The limit in bytes.
 */
const dropOversizedFrame = (frame, limit) => {
  const [event, data, channel] = decodeFrame(frame) ?? [];
  if (channel === undefined) {
    report(oversizedEventError(data?.name ?? event, frame, limit));
  } else {
    channels.get(channel)?._dropOversized(frame, limit);
  }
};

/**
 * Send frames queued before the backend's limit was known, dropping any over
 * it, which would cost the app its websocket and every frame flushed after it.
 * @param transport The connected transport.
 * @param frames The serialized frames, oldest first.
 */
const flushFrames = (transport, frames) => {
  const limit = transport._maxMessageSize;
  for (const frame of frames) {
    if (exceedsMessageLimit(frame, limit)) {
      dropOversizedFrame(frame, limit);
    } else {
      // The transport re-queues it if its socket closed mid-flush.
      transport._send(frame);
    }
  }
};

/**
 * Open every channel on a transport that just finished its handshake.
 * @param transport The connected transport.
 */
const attachChannels = (transport) => {
  channelsUnsupportedReason = null;
  activeTransport = transport;
  for (const channel of channels.values()) {
    channel._attach(transport);
  }
};

/**
 * Detach every channel from a transport that went away.
 * @param transport The transport reporting the disconnect.
 * @param reason The disconnect reason.
 */
const detachChannels = (transport, reason) => {
  if (activeTransport !== transport) {
    return;
  }
  activeTransport = null;
  for (const channel of channels.values()) {
    channel._detach(reason);
  }
};

export class ReflexWebSocket extends LocalEmitter {
  /**
   * Create the transport; it dials on open() or connect().
   * @param url The http(s) endpoint URL of the backend event route.
   * @param opts Options: `query` (object) and `protocols` (subprotocol list).
   */
  constructor(url, opts) {
    super();
    this._url = new URL(url);
    // Exposed as io.opts for socket.io API compatibility.
    this.io = { opts };
    // Sent in the connect frame, like the auth of a socket.io CONNECT packet:
    // an object, or a function that hands one to its callback.
    this.auth = {};
    this.connected = false;
    this._ws = null;
    // Set by connect(): from then on, a socket opens its session once open.
    this._sessionRequested = false;
    // Frames emitted while disconnected, flushed on (re)connect.
    this._sendQueue = [];
    this._watchdogTimer = null;
    // Heartbeat window: 145 seconds (25s ping interval + 120s ping timeout)
    // in ms; refined by the server handshake.
    this._watchdogMs = (25 + 120) * 1000;
    // Give up on a session not acknowledged within 20 seconds, so a
    // connect_error always fires and retries proceed.
    this._connectTimeoutMs = 20 * 1000;
    this._connectTimer = null;
    // The backend's inbound message limit, learned from the handshake.
    this._maxMessageSize = null;
    // The connect frame awaiting its handshake, measured only if refused.
    this._connectFrame = null;
    // Network emulation and OS offline do not interrupt established
    // websockets, so treat the browser's offline event as a disconnect.
    // Localhost connections keep working offline.
    this._offlineListener = null;
    if (
      typeof addEventListener === "function" &&
      this._url.hostname !== "localhost"
    ) {
      this._offlineListener = () =>
        this._dropConnection("transport close", {
          description: "network connection lost",
        });
      addEventListener("offline", this._offlineListener, false);
    }
  }

  /**
   * Remove registered handlers. With no arguments, also releases the global
   * offline listener (transport disposal).
   * @param event The event name; omit to remove all handlers.
   * @param fn The handler to remove; omit to remove all handlers for event.
   */
  off(event, fn) {
    super.off(event, fn);
    if (event === undefined && this._offlineListener) {
      removeEventListener("offline", this._offlineListener, false);
      this._offlineListener = null;
    }
  }

  /**
   * Open a session, dialing first if needed.
   *
   * The connect frame goes out as soon as the socket is open, without waiting
   * for the handshake that acknowledges it, and carries `auth`.
   */
  connect() {
    if (
      this._sessionRequested &&
      this._ws &&
      this._ws.readyState <= WebSocket.OPEN
    ) {
      // The session is already opening or open on this socket.
      return;
    }
    this._sessionRequested = true;
    this.open();
    const ws = this._ws;
    if (ws === null) {
      // The dial failed outright; its connect_error is on the way.
      return;
    }
    if (ws.readyState === WebSocket.OPEN) {
      // Dialed ahead by open().
      this._sendConnect();
    }
    clearTimeout(this._connectTimer);
    this._connectTimer = setTimeout(() => {
      if (this._ws === ws && !this.connected) {
        // Reported now rather than from onclose, which a dead link delays by
        // up to a minute.
        this._teardown("transport close", undefined);
        this._emitLocal(
          "connect_error",
          new Error("websocket connection timed out"),
        );
      }
    }, this._connectTimeoutMs);
  }

  /**
   * Dial the backend without opening a session, so connect() skips the dial.
   */
  open() {
    if (this._ws && this._ws.readyState <= WebSocket.OPEN) {
      // CONNECTING (0) or OPEN (1): already dialing or connected.
      return;
    }
    const url = new URL(this._url);
    // Secure endpoints (https or already-wss) stay secure.
    url.protocol =
      url.protocol === "https:" || url.protocol === "wss:" ? "wss:" : "ws:";
    // Proxy rules written for Socket.IO route "/_event/*", which the bare
    // path misses; the backend serves both.
    url.pathname = url.pathname.replace(/\/?$/, "/");
    url.search = new URLSearchParams(this.io.opts.query ?? {}).toString();
    let ws;
    try {
      ws = new WebSocket(url, this.io.opts.protocols);
    } catch (error) {
      // Mixed content and CSP violations fail the constructor itself. Report
      // it like a failed dial, after the caller has attached its handlers.
      this._ws = null;
      queueMicrotask(() => this._emitLocal("connect_error", error));
      return;
    }
    // Channel attachments arrive as binary frames; take them as ArrayBuffers
    // so handlers can view them as typed arrays without a copy.
    ws.binaryType = "arraybuffer";
    this._ws = ws;
    ws.onopen = () => {
      if (this._ws === ws && this._sessionRequested) {
        this._sendConnect();
      }
    };
    ws.onmessage = (msg) => {
      if (this._ws === ws) {
        // Ignore stragglers from a superseded connection.
        this._onMessage(msg.data);
      }
    };
    ws.onclose = (event) => {
      if (this._ws !== ws) {
        // A newer connection or an explicit disconnect() superseded this one.
        return;
      }
      const details = { code: event.code, reason: event.reason };
      if (!this._settleClose("transport close", details)) {
        // Never handshaked: this was a failed connection attempt. A 1009
        // refused the connect frame for its size, naming the limit unless an
        // older backend or a proxy sent it.
        this._emitLocal(
          "connect_error",
          event.code === 1009
            ? hydrationTooLargeError(
                frameByteLength(this._connectFrame),
                event.reason.startsWith(MAX_MESSAGE_SIZE_REASON) &&
                  event.reason.slice(MAX_MESSAGE_SIZE_REASON.length),
              )
            : new Error("websocket connection failed"),
        );
      }
    };
  }

  /**
   * Send the connect frame that opens the session on the open socket.
   *
   * A frame over the limit an earlier handshake announced is refused instead,
   * so it is not uploaded only for the backend to close the socket over it.
   */
  _sendConnect() {
    // Like socket.io, an auth function is called as the frame is sent, so it
    // reads the route current at that moment.
    if (typeof this.auth === "function") {
      this.auth((auth) => this._sendConnectFrame(auth));
    } else {
      this._sendConnectFrame(this.auth);
    }
  }

  /**
   * Send a connect frame carrying the given auth payload.
   * @param auth The payload the backend reads the boot event from.
   */
  _sendConnectFrame(auth) {
    const frame = stringifyFrame([CONNECT_MESSAGE, auth]);
    const limit = this._maxMessageSize;
    if (exceedsMessageLimit(frame, limit)) {
      this._teardown("io client disconnect", undefined);
      this._emitLocal(
        "connect_error",
        hydrationTooLargeError(frameByteLength(frame), limit),
      );
      return;
    }
    this._connectFrame = frame;
    this._ws.send(frame);
  }

  /**
   * Close the connection deliberately (reason "io client disconnect").
   */
  disconnect() {
    this._teardown("io client disconnect", undefined);
  }

  /**
   * Tear down the current connection, reporting the disconnect synchronously
   * (onclose may never fire during page unload or while offline).
   * @param reason The disconnect reason to report.
   * @param details The disconnect details to report.
   */
  _teardown(reason, details) {
    const ws = this._ws;
    if (!ws) {
      return;
    }
    // Detach so the onclose handler does not double-report.
    this._ws = null;
    if (ws.readyState <= WebSocket.OPEN) {
      ws.onclose = null;
      ws.onmessage = null;
      ws.close(1000);
    }
    this._settleClose(reason, details);
  }

  /**
   * Settle the transport's state once its socket is gone, then report it.
   * @param reason The disconnect reason to report.
   * @param details The disconnect details to report.
   * @returns Whether a session was open, so a disconnect was reported.
   */
  _settleClose(reason, details) {
    clearTimeout(this._connectTimer);
    clearTimeout(this._watchdogTimer);
    const wasConnected = this.connected;
    this.connected = false;
    // Report only once the transport's own state is settled: the handlers
    // run application code.
    detachChannels(this, reason);
    if (wasConnected) {
      this._emitLocal("disconnect", reason, details);
    }
    return wasConnected;
  }

  /**
   * Measure the frame emit() would send for an event, if the backend's limit
   * refuses it.
   * @param event The event name.
   * @param data The event payload.
   * @returns The frame's UTF-8 size and the limit in bytes, or null when the
   *   frame fits or the limit is not known yet.
   */
  oversize(event, data) {
    const frame = stringifyFrame([event, data]);
    const limit = this._maxMessageSize;
    return exceedsMessageLimit(frame, limit)
      ? { size: frameByteLength(frame), limit }
      : null;
  }

  /**
   * Send an event to the backend, buffering while disconnected.
   * @param event The event name.
   * @param data The event payload.
   * @throws {Error} When the frame is over the backend's limit; it is not sent.
   */
  emit(event, data) {
    const frame = stringifyFrame([event, data]);
    const limit = this._maxMessageSize;
    if (exceedsMessageLimit(frame, limit)) {
      // The backend closes the connection over an oversized frame, losing
      // every update in flight with it; refuse this one message instead.
      throw oversizedEventError(data?.name ?? event, frame, limit);
    }
    this._send(frame);
  }

  /**
   * Write one serialized frame, buffering while disconnected.
   * @param frame The serialized text or binary frame.
   */
  _send(frame) {
    if (this.connected && this._ws?.readyState === WebSocket.OPEN) {
      this._ws.send(frame);
    } else {
      this._sendQueue.push(frame);
    }
  }

  /**
   * Handle one incoming frame.
   * @param data The raw frame: text, or an ArrayBuffer for a channel message.
   */
  _onMessage(data) {
    if (data instanceof ArrayBuffer) {
      const frame = decodeChannelFrame(data);
      if (frame === undefined) {
        console.error("Failed to parse binary websocket message");
        return;
      }
      const [event, payload, channel, buffers] = frame;
      channels.get(channel)?._receive(event, payload, buffers);
      return;
    }
    const text = data;
    const message = parseJsonLenient(text, undefined);
    if (!Array.isArray(message)) {
      console.error("Failed to parse websocket message", text);
      return;
    }
    const [event, payload] = message;
    if (event === PING_MESSAGE) {
      // The server pings every interval regardless of traffic, so resetting
      // the watchdog only here avoids timer churn per data message.
      this._resetWatchdog();
      this._ws?.send(stringifyFrame([PONG_MESSAGE]));
      return;
    }
    if (event === HANDSHAKE_MESSAGE) {
      // Application-level liveness confirmed; adopt the server's heartbeat
      // settings (sent in seconds, converted to ms) for the connection
      // watchdog.
      clearTimeout(this._connectTimer);
      this._watchdogMs = (payload.ping_interval + payload.ping_timeout) * 1000;
      this._resetWatchdog();
      this.connected = true;
      this._connectFrame = null;
      this._maxMessageSize = payload.max_message_size ?? null;
      // Open the channels first: a frame queued on the transport for one of
      // them has to arrive after its _open, or the backend has no session to
      // dispatch it to and answers channel_not_open.
      if ((payload.protocol ?? 1) >= CHANNEL_PROTOCOL_VERSION) {
        attachChannels(this);
      } else {
        // A backend older than the channel protocol closes the connection on
        // the binary frames channels use, so never open one against it.
        disableChannels(
          "This backend predates channel support; upgrade Reflex to use channels.",
        );
        // A channel frame queued against an earlier connection would reach a
        // backend that closes the socket over it, costing the app its state
        // updates too.
        this._sendQueue = this._sendQueue.filter(
          (frame) => !isChannelMessage(decodeFrame(frame)),
        );
      }
      const queued = this._sendQueue;
      this._sendQueue = [];
      flushFrames(this, queued);
      this._emitLocal("connect");
      return;
    }
    if (isChannelMessage(message)) {
      channels.get(message[2])?._receive(event, payload, []);
      return;
    }
    this._emitLocal(event, payload);
  }

  /**
   * Drop the socket as a transport failure, which the event loop reconnects
   * from -- unlike disconnect(), which reports an intentional close.
   * @param reason The disconnect reason to report.
   * @param details The disconnect details to report.
   */
  _dropConnection(reason, details) {
    if (this.connected) {
      // Reported now rather than from onclose: on a dead link the browser
      // fires that only when its closing handshake times out, up to a minute
      // later, and the transport would claim to be connected until then.
      this._teardown(reason, details);
    }
  }

  /**
   * (Re)arm the dead-connection watchdog; fires when no message (heartbeat
   * included) arrives within the server's ping interval + timeout.
   */
  _resetWatchdog() {
    clearTimeout(this._watchdogTimer);
    this._watchdogTimer = setTimeout(
      () => this._dropConnection("ping timeout"),
      this._watchdogMs,
    );
  }
}
