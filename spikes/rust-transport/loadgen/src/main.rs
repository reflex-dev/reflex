//! A closed-loop load generator for the Reflex event socket.
//!
//! It speaks the same Engine.IO and Socket.IO frames as the frontend, so the
//! Python and the Rust transport are measured through one client.

use std::sync::Arc;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use futures_util::{SinkExt, StreamExt};
use tokio::net::TcpStream;
use tokio::sync::{Barrier, Semaphore};
use tokio_tungstenite::tungstenite::client::IntoClientRequest;
use tokio_tungstenite::tungstenite::Message;
use tokio_tungstenite::{MaybeTlsStream, WebSocketStream};

type Socket = WebSocketStream<MaybeTlsStream<TcpStream>>;

struct Options {
    url: String,
    namespace: String,
    conns: usize,
    duration: Duration,
    warmup: Duration,
    mode: String,
    rows: usize,
    state: String,
}

/// What one connection measured.
#[derive(Default)]
struct Sample {
    latencies: Vec<u32>,
    sent: u64,
    bytes_in: u64,
    connect: Duration,
}

fn options() -> Options {
    let mut options = Options {
        url: "ws://127.0.0.1:8000/_event/".into(),
        namespace: "/_event".into(),
        conns: 32,
        duration: Duration::from_secs(10),
        warmup: Duration::from_secs(2),
        mode: "increment".into(),
        rows: 200,
        state: "reflex___state____state.bench_app___bench_app____state".into(),
    };
    let mut args = std::env::args().skip(1);
    while let Some(flag) = args.next() {
        let value = args
            .next()
            .unwrap_or_else(|| panic!("{flag} needs a value"));
        match flag.as_str() {
            "--url" => options.url = value,
            "--namespace" => options.namespace = value,
            "--conns" => options.conns = value.parse().expect("--conns is a number"),
            "--duration" => {
                options.duration =
                    Duration::from_secs_f64(value.parse().expect("--duration is seconds"));
            }
            "--warmup" => {
                options.warmup =
                    Duration::from_secs_f64(value.parse().expect("--warmup is seconds"));
            }
            "--mode" => options.mode = value,
            "--rows" => options.rows = value.parse().expect("--rows is a number"),
            "--state" => options.state = value,
            other => panic!("unknown option {other}"),
        }
    }
    options
}

/// Read frames until one starts with `prefix`, answering server pings.
async fn read_until(socket: &mut Socket, prefix: &str, bytes: &mut u64) -> Result<(), String> {
    loop {
        match socket.next().await {
            Some(Ok(Message::Text(text))) => {
                *bytes += text.len() as u64;
                if text.as_str() == "2" {
                    socket
                        .send(Message::text("3"))
                        .await
                        .map_err(|e| e.to_string())?;
                } else if text.as_str().starts_with(prefix) {
                    return Ok(());
                }
            }
            Some(Ok(Message::Close(frame))) => return Err(format!("closed: {frame:?}")),
            Some(Ok(_)) => {}
            Some(Err(error)) => return Err(error.to_string()),
            None => return Err("connection ended".into()),
        }
    }
}

async fn client(
    id: usize,
    options: Arc<Options>,
    connecting: Arc<Semaphore>,
    ready: Arc<Barrier>,
) -> Result<Sample, String> {
    let mut sample = Sample::default();
    let namespace = &options.namespace;
    let connected: Result<Socket, String> = async {
        let _permit = connecting
            .acquire()
            .await
            .expect("the semaphore stays open");
        let started = Instant::now();
        let request = format!("{}?EIO=4&transport=websocket", options.url)
            .into_client_request()
            .map_err(|e| e.to_string())?;
        let (mut socket, _) = tokio_tungstenite::connect_async_with_config(request, None, true)
            .await
            .map_err(|e| format!("connect: {e}"))?;
        read_until(&mut socket, "0{", &mut sample.bytes_in).await?;
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let token = format!(
            "{:016x}{:016x}",
            nanos as u64,
            id as u64 ^ (std::process::id() as u64) << 32
        );
        socket
            .send(Message::text(format!(
                "40{namespace},{{\"token\":\"{token}\"}}"
            )))
            .await
            .map_err(|e| e.to_string())?;
        read_until(
            &mut socket,
            &format!("40{namespace},"),
            &mut sample.bytes_in,
        )
        .await?;
        sample.connect = started.elapsed();
        Ok(socket)
    }
    .await;
    // A client that failed to connect still arrives, or the others would wait.
    ready.wait().await;
    let mut socket = connected?;

    let (handler, payload) = match options.mode.as_str() {
        "increment" => ("increment", "{}".to_owned()),
        "fill" => ("fill", format!("{{\"n\":{}}}", options.rows)),
        "idle" => {
            let hold = tokio::time::sleep(options.duration);
            tokio::pin!(hold);
            loop {
                tokio::select! {
                    _ = &mut hold => return Ok(sample),
                    result = read_until(&mut socket, "\u{0}", &mut sample.bytes_in) => result?,
                }
            }
        }
        other => return Err(format!("unknown mode {other}")),
    };
    let frame = format!(
        "42{namespace},[\"event\",{{\"name\":\"{}.{handler}\",\"payload\":{payload},\"router_data\":{{\"pathname\":\"/\",\"query\":{{}}}}}}]",
        options.state
    );
    let reply = format!("42{namespace},[\"event\",");
    let begin = Instant::now();
    let measure_from = begin + options.warmup;
    let end = measure_from + options.duration;
    sample.bytes_in = 0;
    loop {
        let sent = Instant::now();
        if sent >= end {
            break;
        }
        socket
            .send(Message::text(frame.as_str()))
            .await
            .map_err(|e| e.to_string())?;
        let mut bytes = 0;
        read_until(&mut socket, &reply, &mut bytes).await?;
        sample.sent += 1;
        if sent >= measure_from {
            sample.latencies.push(sent.elapsed().as_micros() as u32);
            sample.bytes_in += bytes;
        }
    }
    let _ = socket.close(None).await;
    Ok(sample)
}

fn percentile(sorted: &[u32], p: f64) -> u32 {
    if sorted.is_empty() {
        return 0;
    }
    sorted[((sorted.len() - 1) as f64 * p).round() as usize]
}

#[tokio::main(flavor = "multi_thread", worker_threads = 2)]
async fn main() {
    let options = Arc::new(options());
    let connecting = Arc::new(Semaphore::new(64));
    let ready = Arc::new(Barrier::new(options.conns));
    let started = Instant::now();
    let tasks: Vec<_> = (0..options.conns)
        .map(|id| {
            tokio::spawn(client(
                id,
                options.clone(),
                connecting.clone(),
                ready.clone(),
            ))
        })
        .collect();
    let mut latencies = Vec::new();
    let mut bytes_in = 0;
    let mut sent = 0;
    let mut errors = 0;
    let mut first_error = String::new();
    let mut connect_max = Duration::ZERO;
    for task in tasks {
        match task.await.expect("a client task does not panic") {
            Ok(sample) => {
                latencies.extend(sample.latencies);
                bytes_in += sample.bytes_in;
                sent += sample.sent;
                connect_max = connect_max.max(sample.connect);
            }
            Err(error) => {
                errors += 1;
                if first_error.is_empty() {
                    first_error = error;
                }
            }
        }
    }
    latencies.sort_unstable();
    let events = latencies.len();
    let seconds = options.duration.as_secs_f64();
    println!(
        "{{\"mode\":\"{}\",\"conns\":{},\"errors\":{},\"first_error\":{:?},\"events\":{},\"events_total\":{},\"events_per_s\":{:.0},\"p50_us\":{},\"p90_us\":{},\"p99_us\":{},\"max_us\":{},\"bytes_per_event\":{},\"connect_max_ms\":{},\"wall_s\":{:.1}}}",
        options.mode,
        options.conns,
        errors,
        first_error,
        events,
        sent,
        events as f64 / seconds,
        percentile(&latencies, 0.50),
        percentile(&latencies, 0.90),
        percentile(&latencies, 0.99),
        latencies.last().copied().unwrap_or(0),
        if events == 0 { 0 } else { bytes_in / events as u64 },
        connect_max.as_millis(),
        started.elapsed().as_secs_f64(),
    );
}
