//! Python bindings of the event socket server.

mod accel;
mod json;
mod server;

use std::collections::{HashMap, VecDeque};
use std::io::Read;
use std::net::{IpAddr, SocketAddr};
use std::os::fd::AsRawFd;
use std::os::unix::net::UnixStream;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use std::time::Duration;

use parking_lot::Mutex;
use pyo3::exceptions::{PyOSError, PyRuntimeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBytes, PyList, PyTuple};
use socket2::{Domain, Protocol, Socket, Type};
use tokio::runtime::{Builder, Runtime};
use tokio::sync::Notify;

use json::{Encoder, Stop};

use server::{Config, Inbound, Outbound, Shared, Stats};

/// The kinds of message `Server.drain` returns.
const CONNECT: u8 = 0;
const EVENT: u8 = 1;
const DISCONNECT: u8 = 2;

/// The event socket server.
#[pyclass(module = "reflex_rs_transport._native")]
struct Server {
    shared: Arc<Shared>,
    wake_rx: UnixStream,
    address: SocketAddr,
    threads: usize,
    runtime: Mutex<Option<Runtime>>,
    /// `4`, `2`, the namespace and a comma: the start of every event frame.
    event_prefix: String,
    /// Whether `drain` decodes the JSON of events.
    decode_events: bool,
}

#[pymethods]
impl Server {
    #[new]
    #[pyo3(signature = (host, port, path, namespace, ping_interval, ping_timeout, max_payload, threads=2, upstream_port=None, decode_events=false, batch_sends=false))]
    #[allow(clippy::too_many_arguments)]
    fn new(
        host: &str,
        port: u16,
        path: &str,
        namespace: &str,
        ping_interval: f64,
        ping_timeout: f64,
        max_payload: usize,
        threads: usize,
        upstream_port: Option<u16>,
        decode_events: bool,
        batch_sends: bool,
    ) -> PyResult<Self> {
        let ip: IpAddr = host
            .parse()
            .map_err(|_| PyValueError::new_err(format!("{host:?} is not an IP address")))?;
        let (wake_rx, wake_tx) = UnixStream::pair()?;
        wake_rx.set_nonblocking(true)?;
        wake_tx.set_nonblocking(true)?;
        let shared = Arc::new(Shared {
            cfg: Config {
                path: path.trim_end_matches('/').to_owned(),
                namespace: namespace.to_owned(),
                ping_interval: Duration::from_secs_f64(ping_interval),
                ping_timeout: Duration::from_secs_f64(ping_timeout),
                max_payload,
                upstream: upstream_port.map(|port| SocketAddr::from(([127, 0, 0, 1], port))),
            },
            senders: Mutex::new(HashMap::new()),
            inbox: Mutex::new(VecDeque::new()),
            wake_pending: AtomicBool::new(false),
            wake_tx,
            outbox: Mutex::new(Vec::new()),
            outbox_pending: AtomicBool::new(false),
            outbox_ready: Notify::new(),
            batch_sends,
            stats: Stats::default(),
        });
        Ok(Self {
            shared,
            wake_rx,
            address: SocketAddr::new(ip, port),
            threads: threads.max(1),
            runtime: Mutex::new(None),
            event_prefix: format!("42{namespace},"),
            decode_events,
        })
    }

    /// Bind the address and start serving on the server's own threads.
    ///
    /// Returns:
    ///     The port the server listens on.
    fn start(&self) -> PyResult<u16> {
        let mut runtime = self.runtime.lock();
        if runtime.is_some() {
            return Err(PyRuntimeError::new_err("The server is already running."));
        }
        let socket = Socket::new(
            Domain::for_address(self.address),
            Type::STREAM,
            Some(Protocol::TCP),
        )?;
        socket.set_reuse_address(true)?;
        // Every worker process of the app binds the same port.
        socket.set_reuse_port(true)?;
        socket.set_nonblocking(true)?;
        socket.bind(&self.address.into())?;
        socket.listen(1024)?;
        let listener: std::net::TcpListener = socket.into();
        let port = listener.local_addr()?.port();

        let built = Builder::new_multi_thread()
            .worker_threads(self.threads)
            .thread_name("reflex-rs-transport")
            .enable_all()
            .build()
            .map_err(|error| PyOSError::new_err(error.to_string()))?;
        let shared = self.shared.clone();
        let listener = {
            let _guard = built.enter();
            tokio::net::TcpListener::from_std(listener)?
        };
        built.spawn(server::dispatch_outbox(shared.clone()));
        built.spawn(server::serve(shared, listener));
        *runtime = Some(built);
        Ok(port)
    }

    /// Stop serving and close every connection.
    fn stop(&self) {
        if let Some(runtime) = self.runtime.lock().take() {
            runtime.shutdown_background();
        }
        self.shared.senders.lock().clear();
    }

    /// The file descriptor that becomes readable when messages are queued.
    fn wake_fd(&self) -> i32 {
        self.wake_rx.as_raw_fd()
    }

    /// Take every queued message.
    ///
    /// Returns:
    ///     A list of `(kind, sid, data, handshake)` tuples. A connect carries
    ///     its auth JSON and `(headers, host, port, path, query, subprotocols)`,
    ///     an event the JSON array of its name and arguments, a disconnect its
    ///     reason.
    fn drain<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyList>> {
        // The order matters. The pipe is emptied first: a wake byte written
        // after the flag is cleared must survive this call, or the flag would
        // stay set with nothing to read and no later message would wake the
        // loop. The flag is cleared before the queue is taken, so a message
        // queued after the swap wakes the loop again.
        let mut sink = [0u8; 64];
        while matches!((&self.wake_rx).read(&mut sink), Ok(n) if n == sink.len()) {}
        self.shared.wake_pending.store(false, Ordering::Release);
        let messages = std::mem::take(&mut *self.shared.inbox.lock());
        let list = PyList::empty(py);
        for message in messages {
            let item = match message {
                Inbound::Event { sid, data } => {
                    // Only an array is an event: anything else is Python's, and
                    // so is a frame that fails here, or the batch would be lost.
                    let decoded = if self.decode_events {
                        json::loads(py, &data)
                            .ok()
                            .flatten()
                            .filter(|value| value.is_instance_of::<PyList>())
                    } else {
                        None
                    };
                    (EVENT, &*sid, data, decoded).into_pyobject(py)?
                }
                Inbound::Connect {
                    sid,
                    auth,
                    handshake,
                } => {
                    let headers = PyList::empty(py);
                    for (name, value) in &handshake.headers {
                        headers.append((PyBytes::new(py, name), PyBytes::new(py, value)))?;
                    }
                    let extra = (
                        headers,
                        handshake.peer.ip().to_string(),
                        handshake.peer.port(),
                        handshake.path,
                        handshake.query,
                        handshake.subprotocols,
                    )
                        .into_pyobject(py)?;
                    (CONNECT, &*sid, auth, extra).into_pyobject(py)?
                }
                Inbound::Disconnect { sid, reason } => {
                    (DISCONNECT, &*sid, reason, py.None()).into_pyobject(py)?
                }
            };
            list.append::<Bound<'py, PyTuple>>(item)?;
        }
        Ok(list)
    }

    /// Queue an event for a socket.
    ///
    /// Args:
    ///     sid: The socket's id.
    ///     event: The event name.
    ///     payload: The JSON of the event's argument, if it has one.
    ///
    /// Returns:
    ///     Whether the socket is connected.
    #[pyo3(signature = (sid, event, payload=None))]
    fn emit(&self, sid: &str, event: &str, payload: Option<&str>) -> bool {
        let name = serde_json::to_string(event).expect("a string serializes");
        let mut frame = String::with_capacity(
            self.event_prefix.len() + name.len() + payload.map_or(0, str::len) + 3,
        );
        frame.push_str(&self.event_prefix);
        frame.push('[');
        frame.push_str(&name);
        if let Some(payload) = payload {
            frame.push(',');
            frame.push_str(payload);
        }
        frame.push(']');
        self.shared.send(sid, Outbound::Frame(frame))
    }

    /// Queue an event for a socket, encoding its argument into the frame.
    ///
    /// Args:
    ///     sid: The socket's id.
    ///     event: The event name.
    ///     obj: The event's argument.
    ///     default: The function that converts what JSON has no type for.
    ///
    /// Returns:
    ///     Whether the socket is connected, or None when Python's encoder must
    ///     handle the argument.
    fn emit_object(
        &self,
        py: Python<'_>,
        sid: &str,
        event: &str,
        obj: &Bound<'_, PyAny>,
        default: &Bound<'_, PyAny>,
    ) -> PyResult<Option<bool>> {
        let mut frame = Vec::with_capacity(self.event_prefix.len() + event.len() + 256);
        frame.extend_from_slice(self.event_prefix.as_bytes());
        frame.push(b'[');
        json::write_string(&mut frame, event.as_bytes());
        frame.push(b',');
        let mut encoder = Encoder::new(frame, default.as_ptr(), b",", b":");
        // SAFETY: the GIL is held and both objects are alive for the call.
        match unsafe { encoder.encode(obj.as_ptr()) } {
            Ok(()) => {}
            Err(Stop::Fallback) => return Ok(None),
            Err(Stop::Error) => return Err(PyErr::fetch(py)),
        }
        let mut frame = encoder.out;
        frame.push(b']');
        let Ok(frame) = String::from_utf8(frame) else {
            return Ok(None);
        };
        Ok(Some(self.shared.send(sid, Outbound::Frame(frame))))
    }

    /// Acknowledge the connect of a socket.
    fn accept(&self, sid: &str) -> bool {
        let frame = format!("40{},{{\"sid\":\"{sid}\"}}", self.shared.cfg.namespace);
        self.shared.send(sid, Outbound::Frame(frame))
    }

    /// Refuse the connect of a socket with the JSON of the reason.
    fn refuse(&self, sid: &str, payload: &str) -> bool {
        let frame = format!("44{},{payload}", self.shared.cfg.namespace);
        self.shared.send(sid, Outbound::Refuse(frame))
    }

    /// Close the connection of a socket.
    fn disconnect(&self, sid: &str) -> bool {
        self.shared.send(sid, Outbound::Close)
    }

    /// The counters of the server.
    ///
    /// Returns:
    ///     A dict of the connections accepted, frames received and sent, loop
    ///     wakeups, connections handed upstream, and sockets connected now.
    fn stats(&self) -> HashMap<&'static str, u64> {
        let stats = &self.shared.stats;
        HashMap::from([
            ("connections", stats.connections.load(Ordering::Relaxed)),
            ("frames_in", stats.frames_in.load(Ordering::Relaxed)),
            ("frames_out", stats.frames_out.load(Ordering::Relaxed)),
            ("wakeups", stats.wakeups.load(Ordering::Relaxed)),
            ("proxied", stats.proxied.load(Ordering::Relaxed)),
            ("connected", self.shared.senders.lock().len() as u64),
        ])
    }
}

#[pymodule(gil_used = false)]
fn _native(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<Server>()?;
    module.add_class::<accel::DeltaBuilder>()?;
    module.add_class::<accel::EventPreparer>()?;
    module.add_function(wrap_pyfunction!(accel::dumps, module)?)?;
    module.add_function(wrap_pyfunction!(accel::loads, module)?)?;
    module.add_function(wrap_pyfunction!(accel::txid, module)?)?;
    module.add_function(wrap_pyfunction!(accel::clean_state, module)?)?;
    module.add("CONNECT", CONNECT)?;
    module.add("EVENT", EVENT)?;
    module.add("DISCONNECT", DISCONNECT)?;
    Ok(())
}
