/**
 * Sockets for tests that send to the backend, limited to a frame size the way
 * the Engine.IO server limits it.
 */
import {
  XHR as PollingTransport,
  WebSocket as WebSocketTransport,
} from "engine.io-client";
import { io } from "socket.io-client";
import { Encoder } from "socket.io-parser";
import { expect, vi } from "vitest";

import { limitEventSize } from "$/utils/helpers/message_size";

/**
 * A connected socket whose server limits a frame to maxPayload, with the
 * namespace and packet encoder of the app's.
 * @param maxPayload The frame limit the server announced.
 * @param transport The name of the transport it is connected through.
 * @returns The fake socket, its emit a mock.
 */
export const connectedSocket = (
  maxPayload = 1_000_000,
  transport = "websocket",
) => ({
  emit: vi.fn(),
  connected: true,
  nsp: "/_event",
  io: {
    encoder: new Encoder(),
    engine: { _maxPayload: maxPayload, transport: { name: transport } },
  },
});

/**
 * A real socket.io-client socket on /_event, connected through the given
 * transport to an in-memory server that announces maxPayload, and limited to
 * it like the app's sockets.
 *
 * The size checks read private socket.io-client fields (engine._maxPayload,
 * encoder, transport.name), which connectedSocket only imitates: the cases
 * using this fail when an upgrade moves them.
 * @param transport "websocket" or "polling".
 * @param maxPayload The frame limit the server announces.
 * @returns The socket, its emit spied on, and the frames, or polling request
 * bodies, the server received after the connection.
 */
export const realSocket = async (transport, maxPayload) => {
  const received = [];
  const handshake = `0${JSON.stringify({ sid: "e", upgrades: [], pingInterval: 25000, pingTimeout: 20000, maxPayload })}`;
  const accept = (frame) =>
    typeof frame === "string" && frame.startsWith("40/_event,")
      ? ['40/_event,{"sid":"s"}']
      : [];
  class MemoryWebSocket extends WebSocketTransport {
    createSocket() {
      const ws = {
        send: (frame) => {
          received.push(frame);
          for (const data of accept(frame)) {
            queueMicrotask(() => ws.onmessage({ data }));
          }
        },
        close: () => {},
      };
      queueMicrotask(() => {
        ws.onopen();
        ws.onmessage({ data: handshake });
      });
      return ws;
    }
  }
  class MemoryPolling extends PollingTransport {
    outbox = [handshake];
    waiting = false;
    flush() {
      if (this.waiting && this.outbox.length) {
        const body = this.outbox.splice(0).join("\x1e");
        this.waiting = false;
        queueMicrotask(() => this.onData(body));
      }
    }
    doPoll() {
      this.waiting = true;
      this.flush();
    }
    doWrite(body, drained) {
      received.push(body);
      this.outbox.push(...body.split("\x1e").flatMap(accept));
      this.flush();
      queueMicrotask(drained);
    }
  }
  const socket = io("http://backend.test/_event", {
    transports: [transport === "websocket" ? MemoryWebSocket : MemoryPolling],
    reconnection: false,
  });
  limitEventSize(socket);
  await vi.waitFor(() => expect(socket.connected).toBe(true));
  vi.spyOn(socket, "emit");
  received.length = 0;
  return { socket, received };
};
