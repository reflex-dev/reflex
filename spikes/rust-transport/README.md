# Spike: the Reflex event socket served from Rust

A spike, not a feature. Nothing here is part of the uv workspace, CI or a
release, and `reflex` itself is unchanged.

The question was whether Reflex can keep user code in Python and move its own
hot work to Rust, as django-bolt does. This spike tests the one part of Reflex
that never touches a user's Python object: the socket between the browser and
`EventNamespace`.

## Result

The three-round benchmark is still running; the table follows in the next commit.

## What moved to Rust, and what did not

```
browser ── WebSocket ──▶ Rust (Tokio threads, no GIL)         Python (the app's loop)
                         ├ HTTP upgrade, subprotocol
                         ├ Engine.IO: open packet, ping/pong
                         ├ Socket.IO: packet framing      ──▶ EventNamespace.on_connect
                         ├ per-socket send queue          ──▶ EventNamespace.on_event
                         └ other connections ─▶ backend   ◀── EventNamespace.emit(...)
```

Unchanged, and still Python: `EventNamespace`, the event processor, state,
deltas, the JSON encoder with its custom serializers, the state manager, and the
user's handlers.

`RustSocketServer` implements the few methods of `socketio.AsyncServer` that the
app calls (`register_namespace`, `emit`, `get_environ`, `disconnect`,
`shutdown`). An app opts in through the public `rx.App(sio=...)` field:

```python
from reflex_rs_transport import RustSocketServer

sio = RustSocketServer(port=8000, upstream_port=8001)
app = rx.App(sio=sio)
app.register_lifespan_task(sio.lifespan)
```

The boundary follows django-bolt's rules:

- **The Tokio threads never take the GIL.** They queue inbound messages and
  write one byte to a socket pair. The asyncio loop watches the other end with
  `add_reader` and drains the whole queue in one call, so a burst of events
  costs one wake.
- **A handler that does not suspend costs no loop iteration.** Each message
  starts as an eager task. A socket's messages stay in order: one that arrives
  while its predecessor is suspended waits for it, as with python-socketio's
  `async_handlers=False`.
- **Python hands over finished JSON.** `emit` encodes the payload with the app's
  own encoder, and Rust adds the frame around it and writes it.
- **The app's own session middleware runs for each socket**, so the session
  cookie, the event context and the cookie-free headers are what a socket
  served through ASGI gets.

With `upstream_port`, the Rust server is the app's public port. It reads the
request line of each connection without consuming it and hands every connection
that is not for `/_event` to the backend. In prod mode the backend also serves
the frontend, so a browser needs only this port.

## Why it is faster

`py-spy` on the backend under `increment c=64`, self time by package:

| | python-socketio, granian | Rust transport |
|---|--:|--:|
| asyncio | 26.6% | 4.3% |
| python-socketio and python-engineio | 9.2% | 0.7% |
| the shim (`reflex_rs_transport`) | | 7.3% |
| reflex | 21.3% | 34.7% |

The library code is the smaller part. Most of the saving is scheduling: under
ASGI every frame crosses from the server's thread to the loop on its own
(`call_soon_threadsafe` and its self-pipe write are 11.8% of the samples), then
passes through a receive future, a queue and a writer task. The same samples
show where the next limit is: with the Rust transport the loop spends its time
in Reflex's event processing and the state manager, which this spike does not
touch.

## What was checked

- `tests/test_transport.py`: 8 tests drive the Rust server with a real WebSocket
  client and compare every frame: connect with auth, events, per-socket order,
  refused connect, unknown namespace, heartbeat and its timeout, server
  disconnect, and the hand-off of other requests.
- The compiled frontend in Chromium, against `reflex run --env prod` with the
  Rust server as the public port: clicks update the counter, a 200-row delta
  arrives, and a reload keeps the state through the session cookie. No console
  errors.
- The frames of connect, hydrate, event and ping are the same as
  python-socketio's for the same input.

## What a spike leaves out

Protocol:

- Only the `websocket` transport. `transport="polling"` is not served.
- No binary packets, acknowledgements, rooms or broadcasts. The app uses none.
- An origin that is not allowed is refused at the Socket.IO connect, after the
  upgrade. engine.io answers 400 to the upgrade request.
- A socket's send queue has no bound. A client that stops reading grows it.

Integration:

- The hand-off is plain TCP. The backend sees `127.0.0.1` as the client of
  HTTP requests such as uploads. A real version hosts the ASGI app in the Rust
  server, as `bolt-asgi` does, or sets the forwarding headers.
- No TLS, no HTTP/2, Unix only (a socket pair and `add_reader`).
- Several backend workers would each bind the port with `SO_REUSEPORT`. Not
  tested.
- `AppHarness`, dev mode reload and the OpenTelemetry socket metrics are not
  wired.
- Python 3.12 or later, for eager tasks.

Packaging: a compiled extension means a wheel per platform, where
`reflex-base` ships one pure-Python wheel today.

Measurement: one machine with 4 cores shared by the server and the load
generator, loopback only, one backend worker, the default disk state manager,
and a closed-loop client. The numbers compare the transports. They do not
predict a deployment.

## Run it

```sh
cd spikes/rust-transport
cargo build --release
cp target/release/lib_native.so python/reflex_rs_transport/_native.abi3.so

uv run pytest tests                                  # from the repository root: spikes/rust-transport/tests
uv run python bench.py --rounds 3                    # writes results/raw
uv run python summarize.py results/raw

./run_backend.sh rust                                # or: python, uvicorn
./target/release/loadgen --mode increment --conns 64 --duration 8
```
