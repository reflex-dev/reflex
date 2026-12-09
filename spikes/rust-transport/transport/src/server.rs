//! The event socket: Engine.IO v4 over WebSocket carrying one Socket.IO v5
//! namespace, served without the GIL.
//!
//! Python sees three things: a queue of inbound messages it drains when its
//! wake file descriptor becomes readable, a sender per connected socket, and a
//! few counters. Framing, heartbeats and socket I/O stay on the Tokio threads.

use std::collections::{HashMap, VecDeque};
use std::io::Write;
use std::net::SocketAddr;
use std::os::unix::net::UnixStream;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::Arc;
use std::time::Duration;

use futures_util::{SinkExt, StreamExt};
use parking_lot::Mutex;
use tokio::io::copy_bidirectional;
use tokio::net::{TcpListener, TcpStream};
use tokio::sync::{mpsc, Notify};
use tokio::time::{interval_at, sleep_until, timeout, Instant, MissedTickBehavior};
use tokio_tungstenite::tungstenite::handshake::server::{ErrorResponse, Request, Response};
use tokio_tungstenite::tungstenite::http::{HeaderValue, StatusCode};
use tokio_tungstenite::tungstenite::protocol::WebSocketConfig;
use tokio_tungstenite::tungstenite::Message;

/// How long a new connection may take to send its request line.
const ROUTE_TIMEOUT: Duration = Duration::from_secs(10);

/// The settings of a server, fixed when it starts.
pub struct Config {
    /// The path prefix of the event socket, such as `/_event`.
    pub path: String,
    /// The Socket.IO namespace the app registered.
    pub namespace: String,
    /// The time between two server pings.
    pub ping_interval: Duration,
    /// How long a client may take to answer a ping.
    pub ping_timeout: Duration,
    /// The largest frame a client may send, in bytes.
    pub max_payload: usize,
    /// Where connections that are not for the event socket go.
    pub upstream: Option<SocketAddr>,
}

/// The upgrade request of a socket, kept for the connect handler.
pub struct Handshake {
    /// The request headers, names in lower case.
    pub headers: Vec<(Vec<u8>, Vec<u8>)>,
    /// The address of the peer.
    pub peer: SocketAddr,
    /// The request path.
    pub path: String,
    /// The request query string.
    pub query: String,
    /// The subprotocols the client offered.
    pub subprotocols: Vec<String>,
}

/// A message for Python.
pub enum Inbound {
    /// A client asked to join the namespace.
    Connect {
        sid: Arc<str>,
        auth: Option<String>,
        handshake: Handshake,
    },
    /// A client sent an event: the JSON array of its name and arguments.
    Event { sid: Arc<str>, data: String },
    /// A socket left the namespace.
    Disconnect { sid: Arc<str>, reason: &'static str },
}

/// A message for a connection task.
pub enum Outbound {
    /// A complete Engine.IO text frame.
    Frame(String),
    /// A frame that refuses the connect, after which the socket has no sid.
    Refuse(String),
    /// Close the connection.
    Close,
}

/// Counters, read by Python for the benchmark report.
#[derive(Default)]
pub struct Stats {
    pub connections: AtomicU64,
    pub frames_in: AtomicU64,
    pub frames_out: AtomicU64,
    pub wakeups: AtomicU64,
    pub proxied: AtomicU64,
}

/// The state the connection tasks and Python share.
pub struct Shared {
    pub cfg: Config,
    pub senders: Mutex<HashMap<Arc<str>, mpsc::UnboundedSender<Outbound>>>,
    pub inbox: Mutex<VecDeque<Inbound>>,
    pub wake_pending: AtomicBool,
    pub wake_tx: UnixStream,
    /// Frames Python queued and the dispatcher has not handed out yet.
    pub outbox: Mutex<Vec<(mpsc::UnboundedSender<Outbound>, Outbound)>>,
    pub outbox_pending: AtomicBool,
    pub outbox_ready: Notify,
    /// Whether Python's frames go through the outbox.
    pub batch_sends: bool,
    pub stats: Stats,
}

impl Shared {
    /// Queue a message for Python, waking its loop if it is not already awake.
    ///
    /// The wake is one byte on a socket pair the asyncio loop reads from, so a
    /// Tokio thread never waits for the GIL.
    fn push(&self, message: Inbound) {
        self.inbox.lock().push_back(message);
        if !self.wake_pending.swap(true, Ordering::AcqRel) {
            self.stats.wakeups.fetch_add(1, Ordering::Relaxed);
            // A full pipe already holds a wake.
            let _ = (&self.wake_tx).write(&[1]);
        }
    }

    /// Send a message to the connection of a sid.
    ///
    /// Waking a connection task from the Python thread costs a system call
    /// when its worker sleeps. With `batch_sends`, the message goes to the
    /// outbox instead, and one wake of the dispatcher covers every message
    /// queued until it runs.
    pub fn send(&self, sid: &str, message: Outbound) -> bool {
        let Some(sender) = self.senders.lock().get(sid).cloned() else {
            return false;
        };
        if !self.batch_sends {
            return sender.send(message).is_ok();
        }
        self.outbox.lock().push((sender, message));
        if !self.outbox_pending.swap(true, Ordering::AcqRel) {
            self.outbox_ready.notify_one();
        }
        true
    }
}

/// A random identifier of 20 URL-safe characters, as Engine.IO's.
fn new_sid() -> String {
    const ALPHABET: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
    let mut bytes = [0u8; 20];
    getrandom::fill(&mut bytes).expect("the OS random source is available");
    bytes
        .iter()
        .map(|byte| ALPHABET[(byte & 63) as usize] as char)
        .collect()
}

/// Hand the frames Python queued to their connections.
pub async fn dispatch_outbox(shared: Arc<Shared>) {
    loop {
        shared.outbox_ready.notified().await;
        // Cleared before the outbox is taken: a later frame wakes this again.
        shared.outbox_pending.store(false, Ordering::Release);
        let batch = std::mem::take(&mut *shared.outbox.lock());
        for (sender, message) in batch {
            let _ = sender.send(message);
        }
    }
}

/// Accept connections until the runtime shuts down.
pub async fn serve(shared: Arc<Shared>, listener: TcpListener) {
    loop {
        let Ok((stream, peer)) = listener.accept().await else {
            tokio::time::sleep(Duration::from_millis(50)).await;
            continue;
        };
        let shared = shared.clone();
        tokio::spawn(async move {
            let _ = stream.set_nodelay(true);
            route(shared, stream, peer).await;
        });
    }
}

/// Whether a request line asks for the event socket.
fn is_event_request(head: &[u8], path: &str) -> bool {
    let Some(rest) = head.strip_prefix(b"GET ") else {
        return false;
    };
    let Some(rest) = rest.strip_prefix(path.as_bytes()) else {
        return false;
    };
    matches!(rest.first(), Some(b'/' | b'?' | b' '))
}

/// Serve the event socket, or hand the connection to the upstream server.
///
/// The choice reads the request line without consuming it, so the upstream
/// server receives the connection's bytes from the first one.
async fn route(shared: Arc<Shared>, mut stream: TcpStream, peer: SocketAddr) {
    if let Some(upstream) = shared.cfg.upstream {
        let needed = 4 + shared.cfg.path.len() + 1;
        let mut head = [0u8; 128];
        let is_event = timeout(ROUTE_TIMEOUT, async {
            loop {
                match stream.peek(&mut head).await {
                    Ok(0) | Err(_) => return None,
                    Ok(n) if n >= needed.min(head.len()) || head[..n].contains(&b'\n') => {
                        return Some(is_event_request(&head[..n], &shared.cfg.path));
                    }
                    Ok(_) => tokio::time::sleep(Duration::from_millis(1)).await,
                }
            }
        })
        .await;
        match is_event {
            Ok(Some(true)) => {}
            Ok(Some(false)) => {
                shared.stats.proxied.fetch_add(1, Ordering::Relaxed);
                if let Ok(mut upstream) = TcpStream::connect(upstream).await {
                    let _ = upstream.set_nodelay(true);
                    let _ = copy_bidirectional(&mut stream, &mut upstream).await;
                }
                return;
            }
            _ => return,
        }
    }
    connection(shared, stream, peer).await;
}

/// A refusal of the upgrade request.
fn refuse(status: StatusCode, reason: &str) -> ErrorResponse {
    let mut response = ErrorResponse::new(Some(reason.to_owned()));
    *response.status_mut() = status;
    response
}

/// The parts of a Socket.IO packet after its type digit.
struct Packet<'a> {
    namespace: &'a str,
    data: &'a str,
}

/// Split a Socket.IO packet body into its namespace and its JSON.
///
/// An acknowledgement id is skipped: the frontend sends none.
fn parse_packet(body: &str) -> Packet<'_> {
    let (namespace, rest) = if body.starts_with('/') {
        match body.find(',') {
            Some(comma) => (&body[..comma], &body[comma + 1..]),
            None => (body, ""),
        }
    } else {
        ("/", body)
    };
    let data = rest.trim_start_matches(|c: char| c.is_ascii_digit());
    Packet { namespace, data }
}

/// Run one connection from its upgrade request to its close.
async fn connection(shared: Arc<Shared>, stream: TcpStream, peer: SocketAddr) {
    let cfg = &shared.cfg;
    let mut handshake = None;
    let callback = |request: &Request, mut response: Response| {
        let uri = request.uri();
        let query = uri.query().unwrap_or("");
        if !query.split('&').any(|pair| pair == "EIO=4") {
            return Err(refuse(
                StatusCode::BAD_REQUEST,
                "The client is using an unsupported version of the Socket.IO or Engine.IO protocols",
            ));
        }
        if !query.split('&').any(|pair| pair == "transport=websocket") {
            return Err(refuse(StatusCode::BAD_REQUEST, "Invalid transport"));
        }
        let headers: Vec<(Vec<u8>, Vec<u8>)> = request
            .headers()
            .iter()
            .map(|(name, value)| (name.as_str().as_bytes().to_vec(), value.as_bytes().to_vec()))
            .collect();
        let subprotocols: Vec<String> = request
            .headers()
            .get_all("sec-websocket-protocol")
            .iter()
            .filter_map(|value| value.to_str().ok())
            .flat_map(|value| value.split(','))
            .map(|value| value.trim().to_owned())
            .filter(|value| !value.is_empty())
            .collect();
        // The frontend offers its version as the subprotocol and a browser
        // fails a handshake that does not select one of its offers.
        if let Some(first) = subprotocols.first() {
            if let Ok(value) = HeaderValue::from_str(first) {
                response
                    .headers_mut()
                    .insert("sec-websocket-protocol", value);
            }
        }
        handshake = Some(Handshake {
            headers,
            peer,
            path: uri.path().to_owned(),
            query: query.to_owned(),
            subprotocols,
        });
        Ok(response)
    };
    // The default read buffer is 128 KiB for every socket, which is most of an
    // idle socket's memory. The frontend's frames are a few hundred bytes.
    let ws_config = WebSocketConfig::default()
        .read_buffer_size(4096)
        .max_message_size(Some(cfg.max_payload))
        .max_frame_size(Some(cfg.max_payload));
    let Ok(ws) =
        tokio_tungstenite::accept_hdr_async_with_config(stream, callback, Some(ws_config)).await
    else {
        return;
    };
    if handshake.is_none() {
        return;
    }
    shared.stats.connections.fetch_add(1, Ordering::Relaxed);
    let (mut sink, mut source) = ws.split();

    let open = format!(
        "0{{\"sid\":\"{}\",\"upgrades\":[],\"pingTimeout\":{},\"pingInterval\":{},\"maxPayload\":{}}}",
        new_sid(),
        cfg.ping_timeout.as_millis(),
        cfg.ping_interval.as_millis(),
        cfg.max_payload,
    );
    if sink.send(Message::text(open)).await.is_err() {
        return;
    }

    let (sender, mut receiver) = mpsc::unbounded_channel::<Outbound>();
    let mut sid: Option<Arc<str>> = None;
    let mut ping = interval_at(Instant::now() + cfg.ping_interval, cfg.ping_interval);
    ping.set_missed_tick_behavior(MissedTickBehavior::Delay);
    let mut pong_deadline: Option<Instant> = None;
    let mut reason = "transport close";

    'conn: loop {
        tokio::select! {
            frame = source.next() => {
                let text = match frame {
                    Some(Ok(Message::Text(text))) => text,
                    Some(Ok(Message::Ping(_) | Message::Pong(_))) => continue,
                    Some(Ok(Message::Close(_))) | None => break,
                    Some(Ok(_)) => { reason = "transport error"; break }
                    Some(Err(_)) => { reason = "transport error"; break }
                };
                shared.stats.frames_in.fetch_add(1, Ordering::Relaxed);
                let text = text.as_str();
                match text.as_bytes().first() {
                    Some(b'3') => pong_deadline = None,
                    Some(b'2') => {
                        if sink.send(Message::text("3")).await.is_err() { break }
                    }
                    Some(b'1') => break,
                    Some(b'4') => {
                        let body = &text[1..];
                        let kind = body.as_bytes().first().copied();
                        let packet = parse_packet(body.get(1..).unwrap_or(""));
                        match kind {
                            Some(b'2') => {
                                if let Some(sid) = &sid {
                                    if packet.namespace == cfg.namespace {
                                        shared.push(Inbound::Event {
                                            sid: sid.clone(),
                                            data: packet.data.to_owned(),
                                        });
                                    }
                                }
                            }
                            Some(b'0') => {
                                if packet.namespace != cfg.namespace {
                                    let frame = format!("44{},\"Unable to connect\"", packet.namespace);
                                    if sink.send(Message::text(frame)).await.is_err() { break }
                                } else if let Some(handshake) = handshake.take() {
                                    let new: Arc<str> = new_sid().into();
                                    // Registered before Python hears of it, so
                                    // the connect handler can already emit.
                                    shared.senders.lock().insert(new.clone(), sender.clone());
                                    shared.push(Inbound::Connect {
                                        sid: new.clone(),
                                        auth: (!packet.data.is_empty()).then(|| packet.data.to_owned()),
                                        handshake,
                                    });
                                    sid = Some(new);
                                }
                            }
                            Some(b'1') => {
                                if let Some(sid) = sid.take() {
                                    shared.senders.lock().remove(&sid);
                                    shared.push(Inbound::Disconnect { sid, reason: "client namespace disconnect" });
                                }
                            }
                            _ => {}
                        }
                    }
                    _ => {}
                }
            }
            message = receiver.recv() => {
                let mut next = message;
                // Everything queued goes out in one flush.
                while let Some(message) = next {
                    match message {
                        Outbound::Frame(frame) => {
                            shared.stats.frames_out.fetch_add(1, Ordering::Relaxed);
                            if sink.feed(Message::text(frame)).await.is_err() { break 'conn }
                        }
                        Outbound::Refuse(frame) => {
                            if let Some(sid) = sid.take() {
                                shared.senders.lock().remove(&sid);
                            }
                            if sink.feed(Message::text(frame)).await.is_err() { break 'conn }
                        }
                        Outbound::Close => {
                            reason = "server namespace disconnect";
                            let _ = sink.flush().await;
                            break 'conn;
                        }
                    }
                    next = receiver.try_recv().ok();
                }
                if sink.flush().await.is_err() { break }
            }
            _ = ping.tick() => {
                if sink.send(Message::text("2")).await.is_err() { break }
                if pong_deadline.is_none() {
                    pong_deadline = Some(Instant::now() + cfg.ping_timeout);
                }
            }
            _ = sleep_until(pong_deadline.unwrap_or_else(Instant::now)), if pong_deadline.is_some() => {
                reason = "ping timeout";
                break;
            }
        }
    }

    if let Some(sid) = sid {
        shared.senders.lock().remove(&sid);
        shared.push(Inbound::Disconnect { sid, reason });
    }
    let _ = sink.close().await;
}
