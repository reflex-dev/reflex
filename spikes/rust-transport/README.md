# Spike: the Reflex event socket, and the code behind it, in Rust

A spike, not a feature. Nothing here is part of the uv workspace, CI or a
release, and `reflex` itself is unchanged.

The question was whether Reflex can keep user code in Python and move its own
hot work to Rust, as django-bolt does. The spike has two steps:

1. **The socket** between the browser and `EventNamespace`, the one part of
   Reflex that never touches a user's Python object. It handles about twice the
   events per second on small deltas.
2. **The three areas behind the socket**: event handling, state and deltas, and
   JSON. Their hot paths are native and can be turned on one by one. JSON
   gains. The other two do not. The largest saving found there needs no Rust.

## Step 1: the socket

The same Reflex app and the same load generator, with only the transport
changed. Each number is the median of three rounds. A round restarts the backend
for each transport, and the order alternates between rounds. "Server CPU" counts
every thread of the backend, the Rust ones included.

`increment` adds one to a counter (a 110-byte delta). `fill` replaces a table of
200 rows (8 KB) or 2,000 rows (87 KB). `c` is the number of sockets, each
sending its next event when the reply to the last one arrives.

| Scenario | Transport | Events/s | vs. granian | p50 ms | p99 ms | Server CPU us/event | Rounds (events/s) |
|---|---|--:|--:|--:|--:|--:|---|
| increment c=1 | python-socketio, granian | 2,498 | 1.00x | 0.34 | 1.72 | 390 | 2498, 2486, 3226 |
| increment c=1 | python-socketio, uvicorn | 4,049 | 1.62x | 0.22 | 0.80 | 233 | 3674, 4102, 4049 |
| increment c=1 | Rust transport | 5,540 | 2.22x | 0.17 | 0.28 | 182 | 6328, 5414, 5540 |
| increment c=64 | python-socketio, granian | 3,870 | 1.00x | 16.00 | 29.54 | 291 | 3870, 3888, 3848 |
| increment c=64 | python-socketio, uvicorn | 4,992 | 1.29x | 12.35 | 20.49 | 191 | 4549, 4992, 5032 |
| increment c=64 | Rust transport | 8,496 | 2.20x | 7.55 | 11.18 | 150 | 10024, 8174, 8496 |
| increment c=512 | python-socketio, granian | 3,411 | 1.00x | 148.49 | 198.50 | 361 | 3416, 2855, 3411 |
| increment c=512 | python-socketio, uvicorn | 3,004 | 0.88x | 163.64 | 255.85 | 334 | 2942, 3084, 3004 |
| increment c=512 | Rust transport | 7,215 | 2.12x | 71.07 | 95.65 | 177 | 8326, 7215, 7065 |
| fill 200 rows c=64 | python-socketio, granian | 2,143 | 1.00x | 29.03 | 53.72 | 522 | 2143, 1709, 2258 |
| fill 200 rows c=64 | python-socketio, uvicorn | 1,819 | 0.85x | 33.69 | 53.86 | 531 | 1792, 2393, 1819 |
| fill 200 rows c=64 | Rust transport | 3,508 | 1.64x | 17.60 | 26.21 | 329 | 3508, 3730, 2537 |
| fill 2000 rows c=16 | python-socketio, granian | 376 | 1.00x | 41.05 | 81.91 | 2,562 | 330, 405, 376 |
| fill 2000 rows c=16 | python-socketio, uvicorn | 342 | 0.91x | 44.77 | 87.47 | 2,914 | 342, 398, 327 |
| fill 2000 rows c=16 | Rust transport | 514 | 1.37x | 29.94 | 49.89 | 1,976 | 557, 514, 412 |

3,000 sockets connect, then stay idle for 35 seconds:

| Scenario | Transport | Server CPU s | Slowest connect ms | Memory growth MB | Errors |
|---|---|--:|--:|--:|--:|
| idle c=3000 | python-socketio, granian | 6.8 | 354 | 545 | 0 |
| idle c=3000 | python-socketio, uvicorn | 4.8 | 326 | 158 | 0 |
| idle c=3000 | Rust transport | 2.8 | 85 | 64 | 0 |

What the numbers say:

- Against Reflex's default (python-socketio under granian), the Rust transport
  handles about 2.1x to 2.2x the events per second when deltas are small, with
  about half the CPU per event and a p99 latency between a sixth and a half.
- The gain shrinks as the delta grows: 1.6x at 8 KB and 1.4x at 87 KB. There
  the time goes to state, the delta and its JSON, which are still Python.
- uvicorn is a control for granian's share. It is faster than granian with few
  sockets and no faster with many. The Rust transport is ahead of both in every
  scenario.
- With 3,000 sockets connecting, the slowest connect takes a quarter of the
  time, and the server grows by 64 MB, against 545 MB (granian) and 158 MB
  (uvicorn).
- The rounds differ from each other by up to 30%, as the last column shows. An
  earlier full run, before the read buffer of a socket was reduced, gave ratios
  from 1.6x to 3.1x. Read the result as "about twice the events on small
  deltas", not as a precise factor.

The raw results of each round are in `results/raw`.

## What moved to Rust, and what did not

```
browser ── WebSocket ──▶ Rust (Tokio threads, no GIL)         Python (the app's loop)
                         ├ HTTP upgrade, subprotocol
                         ├ Engine.IO: open packet, ping/pong
                         ├ Socket.IO: packet framing      ──▶ EventNamespace.on_connect
                         ├ per-socket send queue          ──▶ EventNamespace.on_event
                         └ other connections ─▶ backend   ◀── EventNamespace.emit(...)
```

Unchanged in this step, and still Python: `EventNamespace`, the event
processor, state, deltas, the JSON encoder with its custom serializers, the
state manager, and the user's handlers. Step 2 is about the first three.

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

## Step 2: the three areas behind the socket

### What is native

Each part is off unless `REFLEX_RS_NATIVE` names it (`json,state`, or `all`).
`accel.install` puts the native function in the place of the Python one, by
name. Every native function does what its original does on the same objects,
and hands whatever it does not handle back to the original.

| Area | Part | Native | Still Python |
|---|---|---|---|
| `EventNamespace` and the event processor | `events` | The part of `on_event` between the frame and `enqueue`: it makes the `Event`, merges the socket's router data and resolves the route. | `on_connect`, `on_disconnect`, the session refresh, telemetry, every frame `on_event` rejects, and the whole event processor: its queues, tasks, locks and the call of the handler. |
| | `txid` | The transaction id of an event context: 48 bits from a generator inside the process, where Python asks the system for each id. | |
| State, dirty tracking, computed vars, deltas | `state` | `build_delta` and `clean_state`. | `Field.__set__`, dirty tracking, computed vars. A state with an uncached computed var, and a replay of client storage, go to Python's `build_delta`. |
| JSON of payloads | `json` | An encoder with the output of `json_dumps`, byte for byte, which calls the app's serializers for every type that is not a JSON type. A decoder for event frames. The delta goes from Python objects into the socket frame without a Python `str` between. | What is rare: a dict subclass, a string with a lone surrogate, nesting deeper than 200, `NaN` in a frame, and every error message. |

Only the hot path, because the rest of areas 1 and 2 is not computation. The
event processor is asyncio queues, tasks and locks around the call of a user's
handler. State is a Python class that user code subclasses, and reading or
writing its attributes is the interpreter's own work. A Rust function there
makes one C API call for each attribute, which is what the interpreter does
already, with inline caches.

### Results

Each function against its Python original, on objects of the bench app
(`micro.py functions`; the least of 15 samples each, taken in alternation):

| Function | Python | Rust | Python / Rust |
| --- | ---: | ---: | ---: |
| encode the delta of increment (90 bytes) | 1.37 us | 0.44 us | 3.14x |
| decode the delta of increment | 0.84 us | 0.33 us | 2.57x |
| encode the delta of 200 rows (7,779 bytes) | 54.09 us | 17.55 us | 3.08x |
| decode the delta of 200 rows | 50.43 us | 37.94 us | 1.33x |
| encode the delta of 2000 rows (82,779 bytes) | 529.66 us | 165.10 us | 3.21x |
| decode the delta of 2000 rows | 519.28 us | 414.77 us | 1.25x |
| decode an event frame (140 bytes) | 1.07 us | 0.49 us | 2.19x |
| build_delta and clean_state, one dirty var | 0.72 us | 0.87 us | 0.82x |
| build_delta and clean_state, two dirty vars | 0.82 us | 0.93 us | 0.88x |
| transaction id | 0.55 us | 0.04 us | 12.33x |

The same parts in the running app, without the socket (`micro.py pipeline`).
One process runs the app's lifespan, the shim, `EventNamespace`, the event
processor, the disk state manager and the JSON of each frame, with 64 sockets
(16 for 2,000 rows) that each send their next event when their delta is out.
The process turns one part off and on between segments of events. The numbers
are CPU microseconds of the loop thread for one event, with the part off and
with it on. The change compares each segment that has the part on with the two
segments around it, and the brackets hold the least and the greatest change of
three processes:

| Native part | increment | fill 200 rows | fill 2000 rows |
| --- | ---: | ---: | ---: |
| txid | 85 to 65, -23.1% (-23.5% to -22.9%) | 287 to 278, -4.8% (-5.3% to -2.0%) | 2,132 to 2,118, -0.7% (-1.9% to -0.3%) |
| events | 85 to 85, -0.3% (-0.8% to +0.9%) | 286 to 291, +0.6% (+0.5% to +0.7%) | 2,115 to 2,109, +0.1% (-1.6% to +1.2%) |
| state | 84 to 86, +0.7% (-0.3% to +0.8%) | 294 to 293, -0.2% (-0.5% to +0.9%) | 2,136 to 2,176, +0.5% (-0.0% to +0.8%) |
| json | 86 to 83, -4.8% (-4.9% to -2.8%) | 286 to 236, -17.8% (-18.0% to -16.7%) | 2,173 to 1,784, -17.4% (-19.0% to -17.3%) |
| all | 86 to 62, -27.6% (-27.7% to -25.5%) | 291 to 220, -23.3% (-24.5% to -22.8%) | 2,155 to 1,839, -17.5% (-18.5% to -15.6%) |

End to end, as in step 1: the same load generator over real sockets, three
rounds, alternating order:

| Scenario, events/s | python-socketio, granian | Rust transport | with `txid` | with `json` | with all four |
|---|--:|--:|--:|--:|--:|
| increment c=64 | 4,123 | 9,668 | 11,796 (+22%) | 10,156 (+5%) | 12,624 (+31%) |
| fill 200 rows c=64 | 2,049 | 3,166 | 3,515 (+11%) | 3,789 (+20%) | 4,115 (+30%) |
| fill 2000 rows c=16 | 344 | 443 | 449 (+1%) | 523 (+18%) | 519 (+17%) |

Each number is the median of three rounds, and the percentages compare with
the Rust transport alone. With all four parts the server handles 3.1x, 2.0x
and 1.5x the events of python-socketio under granian. `summarize.py
results/raw-parts` prints the rounds, the latencies and the CPU for each event.

What the numbers say:

- **JSON is the one area where Rust wins on its own merits.** The encoder is
  3.1x to 3.2x as fast as CPython's C encoder, the decoder 1.25x to 2.6x. In
  the app that is 5% of the loop's CPU for a 93-byte delta and 17% to 18% for
  8 KB and 87 KB. End to end the server handles 18% to 20% more of the large
  events.
- **`state` gains nothing, and is slower as a function** (0.82x to 0.88x). In
  the app the difference is within one percent of zero. `build_delta` reads
  attributes and fills a dict, and the interpreter does that as fast as the C
  API calls a Rust function makes for it.
- **`events` gains nothing**: within one percent of zero in every scenario,
  for the same reason. Making the `Event` is a call of a Python class either
  way.
- **`txid` is the largest saving on small events, and it is not a Rust
  result.** One id takes Python 0.55 us in a tight loop and 6.4 us inside the
  running app, and removing it saves 20 us for each event, 23% of the loop's
  CPU. `os.urandom` is a system call, and on this machine two: it has no
  `getrandom`, so Python checks and reads `/dev/urandom` (`strace` shows one
  `fstat` and one `read` for each event). The likely reason for the rest is
  what entering the kernel does to the caches and branch predictors of the
  thread, which was not measured. A pure-Python id that reads random bytes for
  4,096 ids at a time gives the same saving (94 to 74 us for each event, in
  alternating runs), so this belongs in `reflex_base/event/context.py`, not in
  an extension. On a host with `getrandom` and cheaper system calls the saving
  is smaller: measure it there before trusting the 23%.
- **A fifth part, `batch`, was tried and removed.** It gave the frames of one
  loop pass to the Rust threads with one wake. End to end it was 6% to 8%
  slower in all three scenarios (`results/raw-batch`), so the hand-off is as
  in step 1.
- **Together** the four parts take 28%, 23% and 18% off the loop's CPU for an
  event, and add 31%, 30% and 17% to the events per second of the Rust
  transport. Two of the four carry all of it: `json` and `txid`.

So of the three areas, one was worth porting. The pattern is the one step 1
showed: Rust pays where the work is bytes that no Python object needs to see
(frames, JSON text), and does not pay where the work is reading and writing
Python objects (state, events, the processor).

### What was checked in step 2

- `tests/test_accel.py`: the encoder and the decoder against Python's `json`
  on generated values and on generated text that may not be JSON (Hypothesis),
  with a guard that the values really took the native path; corner cases of
  both; the delta builder and the event preparation against exact values; and
  that `install` puts parts in and takes them out again.
- Reflex's own unit tests on the native parts:
  `REFLEX_RS_NATIVE=all uv run pytest tests/units -p reflex_rs_transport.pytest_accel`
  replaces `json_dumps`, `build_delta`, `clean_state`, `on_event` and the
  transaction id for the whole run. 16,597 tests pass and 71 are skipped, the
  same as without the parts.
- The frames of one session are byte for byte the same with
  `REFLEX_RS_NATIVE=all` as without, once the random ids of a run are replaced:
  connect, hydrate, two increments, a fill, a ping, with a query string that
  needs escaping. Both servers run with `PYTHONHASHSEED=0`, because the order
  of a delta's keys follows the iteration order of a set.
- `tests/test_transport.py` runs every test with Python's JSON and with the
  native JSON.

## What was checked in step 1

- `tests/test_transport.py`: its tests drive the Rust server with a real WebSocket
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

The native parts of step 2:

- They are installed by replacing functions by name, one of them inside the
  closure of a generated `__init__`. A product would call them from the
  original modules.
- The encoder uses CPython's unlimited C API, so the extension is no longer
  abi3: one wheel for each Python version and platform. It relies on the GIL.
- When the encoder meets something it leaves to Python, Python's encoder starts
  again from the top. A serializer that already ran for an earlier object runs
  a second time, so serializers must have no side effects.
- A non-ASCII string keeps a UTF-8 copy of itself after it is encoded once
  (`PyUnicode_AsUTF8AndSize`). For state that lives long, that is memory.
- With OpenTelemetry on, the native JSON and the native `on_event` are off:
  the payload metrics are taken inside Python's encoder and decoder.

Packaging: a compiled extension means a wheel per platform, where
`reflex-base` ships one pure-Python wheel today.

Measurement: one machine with 4 cores shared by the server and the load
generator, loopback only, one backend worker, the default disk state manager,
and a closed-loop client. The numbers compare the transports. They do not
predict a deployment. The machine is a virtual machine in which system calls
are costly and `getrandom` is not available, which matters for the `txid`
result above.

## Run it

```sh
cd spikes/rust-transport
# The extension is built for one Python: the one of the repo's environment.
PYO3_PYTHON="$PWD/../../.venv/bin/python" cargo build --release
cp target/release/lib_native.so python/reflex_rs_transport/_native.so

uv run --with hypothesis pytest tests
uv run python bench.py --rounds 3                    # writes results/raw
uv run python summarize.py results/raw

# Step 2: each function, each part in the app, and end to end
uv run python micro.py functions
uv run python micro.py pipeline --processes 3
uv run python bench.py --variants python rust rust:json rust:all --out results/raw-parts

./run_backend.sh rust                                # or: python, uvicorn
REFLEX_RS_NATIVE=all ./run_backend.sh rust           # with the native parts
./target/release/loadgen --mode increment --conns 64 --duration 8
```

`uvx maturin build --release` builds the same extension as a wheel.
