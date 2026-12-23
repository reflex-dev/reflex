/**
 * Measure Socket.IO messages the way the Engine.IO server limits them.
 *
 * The server drops a transport whose frame exceeds the limit its handshake
 * announced (`REFLEX_SOCKET_MAX_HTTP_BUFFER_SIZE`), and tells neither side.
 * These read socket.io-client internals: `engine._maxPayload`,
 * `engine.transport.name` and the packet encoder. socket.io-client is pinned,
 * and the real-socket tests fail when an upgrade moves them.
 */

// Set on an event the encoder did not send because it is too large, to
// `{ size, unit, max }`.
export const EVENT_TOO_LARGE = Symbol("reflex.event_too_large");

/**
 * Measure encoded text the way the Engine.IO server limits a frame.
 * @param frame The encoded text.
 * @param transport The transport that carries it.
 * @returns The code points for a websocket text frame, or the UTF-8 bytes for a polling body.
 */
export const frameSize = (frame, transport) => {
  if (transport !== "websocket") {
    return new TextEncoder().encode(frame).byteLength;
  }
  let size = 0;
  for (const _ of frame) size++;
  return size;
};

/**
 * Measure an encoded Socket.IO packet the way the Engine.IO server limits it.
 *
 * A websocket sends the text and each binary attachment in a frame of its own.
 * Polling may post them in one request body, each attachment base64-encoded
 * behind a one-character marker, separated by one character.
 * @param encoded The packet as the encoder returns it: its text, then its
 * binary attachments.
 * @param transport The transport that carries it.
 * @returns The size of its largest websocket frame, or of the polling request
 * body that carries all of it, and its unit: "characters" when the largest
 * websocket frame is the text, "bytes" otherwise.
 */
export const messageSize = ([text, ...attachments], transport) => {
  // The Engine.IO message type ("4") prefixes the text.
  const textSize = 1 + frameSize(text, transport);
  const bytes = attachments.map((data) => data.byteLength ?? data.size);
  if (transport !== "websocket") {
    const size = bytes.reduce(
      (total, n) => total + 2 + 4 * Math.ceil(n / 3),
      textSize,
    );
    return { size, unit: "bytes" };
  }
  const largest = Math.max(0, ...bytes);
  return largest > textSize
    ? { size: largest, unit: "bytes" }
    : { size: textSize, unit: "characters" };
};

/**
 * Make a socket drop an event the server would drop, and mark it instead.
 *
 * The check runs on the encoding socket.io makes to send the event, so the
 * event is not encoded twice. An event over the limit is not sent: the encoder
 * sets EVENT_TOO_LARGE on it and returns no frames, and the caller of
 * `socket.emit` reads the mark once it returns, which it does at once on a
 * connected socket.
 * @param socket The socket.io-client socket.
 */
export const limitEventSize = (socket) => {
  const { encoder } = socket.io;
  const encode = encoder.encode.bind(encoder);
  encoder.encode = (packet) => {
    const encoded = encode(packet);
    // An EVENT or BINARY_EVENT packet of the "event" handler.
    if (packet.data?.[0] !== "event") {
      return encoded;
    }
    const { engine } = socket.io;
    const transport = engine.transport.name;
    const max = engine._maxPayload;
    // A code point is at most one UTF-16 unit, a UTF-8 byte at most three:
    // most events fit without being counted.
    if (
      encoded.length === 1 &&
      1 + encoded[0].length * (transport === "websocket" ? 1 : 3) <= max
    ) {
      return encoded;
    }
    const { size, unit } = messageSize(encoded, transport);
    if (size <= max) {
      return encoded;
    }
    packet.data[1][EVENT_TOO_LARGE] = { size, unit, max };
    return [];
  };
};
