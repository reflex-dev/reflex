"""Safari session QA app: counter, uploads, ticker, with server-side cookie instrumentation."""

import hashlib
import logging
import os
import time

import reflex as rx

LOG = os.environ.get("QA_LOG", os.path.join(os.path.dirname(__file__), "..", "qa.log"))


def qlog(msg: str):
    with open(LOG, "a") as f:
        f.write(f"{time.strftime('%H:%M:%S')} pid={os.getpid()} {msg}\n")


def _short(v: str) -> str:
    return hashlib.sha256(v.encode()).hexdigest()[:6]


try:  # 0.12 only
    from reflex import session_middleware as _sm

    _orig_call = _sm.SessionMiddleware.__call__

    async def _call(self, scope, receive, send):
        path = scope.get("path", "")
        if scope["type"] not in ("http", "websocket") or not (
            path.startswith(("/_reflex", "/_event", "/_upload"))
        ):
            return await _orig_call(self, scope, receive, send)
        origin = ""
        cookies = []
        for k, v in scope.get("headers", []):
            k = k.lower()
            if k == b"origin":
                origin = v.decode()
            elif k == b"cookie":
                for part in v.decode().split(";"):
                    n, _, val = part.strip().partition("=")
                    if "reflex_session" in n:
                        cookies.append(f"{'HOST' if n.startswith('__Host-') else 'PLAIN'}{'' if n.endswith(self.manager.cookie_name) else '(other:' + n[-4:] + ')'}#{_short(val)}")
        tag = f"{scope['type'][:2].upper()} {scope.get('method', '')} {path} origin={origin or '-'} cookies=[{','.join(cookies)}]"

        async def _send(message):
            t = message["type"]
            if t == "http.response.start":
                sc = []
                for k, v in message.get("headers", []):
                    if k.lower() == b"set-cookie":
                        s = v.decode()
                        n, _, rest = s.partition("=")
                        val, _, attrs = rest.partition(";")
                        sc.append(f"{'HOST' if n.startswith('__Host-') else 'PLAIN'}#{_short(val)}<{attrs.strip()}>")
                qlog(f"REQ {tag} -> {message['status']} set-cookie={sc}")
            elif t in ("websocket.accept", "websocket.close"):
                qlog(f"REQ {tag} -> {t} {message.get('code', '')}")
            await send(message)

        return await _orig_call(self, scope, receive, _send)

    _sm.SessionMiddleware.__call__ = _call
    if os.environ.get("QA_LOGHANDLER"):
        _h = logging.FileHandler(LOG)
        _h.setFormatter(logging.Formatter("%(asctime)s pid=%(process)d LOGGER %(name)s %(levelname)s %(message)s"))
        logging.getLogger("reflex.session_middleware").addHandler(_h)
except ImportError:  # 0.11.0 baseline
    pass


class S(rx.State):
    count: int = 0
    uploads: list[str] = []
    ticks: int = 0

    @rx.event
    def on_load(self):
        self.count += 1
        qlog(
            f"EVT on_load count={self.count} uploads={len(self.uploads)} "
            f"tok={self.router.session.client_token[:8]} path={self.router.url.path}"
        )

    @rx.event
    async def handle_upload(self, files: list[rx.UploadFile]):
        names = []
        for f in files:
            data = await f.read()
            names.append(f"{f.name}:{len(data)}")
        self.uploads = [*self.uploads, *names]
        qlog(f"EVT upload {names} total={len(self.uploads)} count={self.count} tok={self.router.session.client_token[:8]}")

    @rx.event
    def tick(self):
        self.ticks += 1
        qlog(f"EVT tick ticks={self.ticks} count={self.count} tok={self.router.session.client_token[:8]}")

    @rx.event
    def inc(self):
        self.count += 1
        qlog(f"EVT inc count={self.count} tok={self.router.session.client_token[:8]}")

    @rx.event
    def report(self, info: str):
        qlog(f"CLIENT {info} tok={self.router.session.client_token[:8]}")


REPORT_JS = (
    "JSON.stringify({ua: navigator.userAgent, secure: window.isSecureContext, "
    "href: location.href, reloads: sessionStorage.getItem('qa_reloads'), "
    "ss: Object.keys(sessionStorage), ls: Object.keys(localStorage)})"
)

AUTO_JS = """
(async () => {
  const p = new URLSearchParams(location.search);
  const auto = parseInt(p.get('auto') || '-1');
  const watch = p.get('watch');
  const el = (id) => document.getElementById(id);
  const sleep = (ms) => new Promise(r => setTimeout(r, ms));
  if (watch && !window.__qa_watch) {
    window.__qa_watch = setInterval(() => el('tick').click(), parseInt(watch));
  }
  if (p.get('bf') && !sessionStorage.getItem('qa_bf')) {
    for (let i = 0; i < 100 && el('count').textContent === '0'; i++) await sleep(100);
    sessionStorage.setItem('qa_bf', '1');
    await sleep(5000);
    location.href = 'http://' + location.hostname + ':9400/back.html?from=' + encodeURIComponent(location.href);
    return;
  }
  if (auto < 0 || window.__qa_auto) return;
  window.__qa_auto = true;
  const n = parseInt(sessionStorage.getItem('qa_reloads') || '0');
  for (let i = 0; i < 100 && el('count').textContent === '0'; i++) await sleep(100);
  const before = el('nup').textContent;
  const input = document.querySelector('#up input[type=file]');
  const dt = new DataTransfer();
  dt.items.add(new File(['hello ' + n], 'f' + n + '.txt', {type: 'text/plain'}));
  input.files = dt.files;
  input.dispatchEvent(new Event('change', {bubbles: true}));
  for (let i = 0; i < 60 && el('nup').textContent === before; i++) await sleep(100);
  if (n < auto) {
    sessionStorage.setItem('qa_reloads', String(n + 1));
    await sleep(500);
    location.reload();
  } else {
    document.title = 'QA DONE';
  }
})();
"""

BEACON_JS = """
(() => {
  const tag = new URLSearchParams(location.search).get('beacon');
  if (!tag || window.__qa_beacon) return;
  window.__qa_beacon = true;
  const url = location.protocol === 'https:' ? location.origin + '/__beacon' : 'http://' + location.hostname + ':9399/';
  const send = (o) => { try { navigator.sendBeacon(url, JSON.stringify({tag, ...o})); } catch (e) {} };
  for (const level of ['log', 'warn', 'error']) {
    const orig = console[level].bind(console);
    console[level] = (...a) => { send({t: 'console', level, msg: a.map(x => { try { return typeof x === 'string' ? x : (x && x.message) || JSON.stringify(x); } catch (e) { return String(x); } }).join(' ').slice(0, 300)}); orig(...a); };
  }
  window.addEventListener('error', (e) => send({t: 'onerror', msg: String(e.message)}));
  window.addEventListener('unhandledrejection', (e) => send({t: 'rejection', msg: String(e.reason && (e.reason.message || e.reason))}));
  let wsCount = 0, lastWs = null;
  const OrigWS = window.WebSocket;
  window.WebSocket = function (u, p) {
    const ws = p === undefined ? new OrigWS(u) : new OrigWS(u, p);
    const n = ++wsCount; lastWs = ws;
    send({t: 'ws-new', n, url: String(u).split('?')[0]});
    ws.addEventListener('open', () => send({t: 'ws-open', n}));
    ws.addEventListener('close', (e) => send({t: 'ws-close', n, code: e.code, clean: e.wasClean}));
    ws.addEventListener('error', () => send({t: 'ws-error', n}));
    return ws;
  };
  window.WebSocket.prototype = OrigWS.prototype;
  Object.assign(window.WebSocket, {CONNECTING: 0, OPEN: 1, CLOSING: 2, CLOSED: 3});
  if (navigator.locks) {
    const origReq = navigator.locks.request.bind(navigator.locks);
    navigator.locks.request = (name, ...rest) => {
      const cb = rest[rest.length - 1];
      send({t: 'lock-request', name});
      rest[rest.length - 1] = (lock) => { send({t: 'lock-granted', name}); const r = cb(lock); Promise.resolve(r).finally(() => send({t: 'lock-released', name})); return r; };
      return origReq(name, ...rest);
    };
  }
  document.addEventListener('visibilitychange', () => send({t: 'vis', v: document.visibilityState}));
  window.addEventListener('pagehide', (e) => send({t: 'pagehide', persisted: e.persisted}));
  window.addEventListener('pageshow', (e) => send({t: 'pageshow', persisted: e.persisted}));
  const hint = () => { const k = Object.keys(localStorage).find(k => k.endsWith(':expires_at')); return k ? Number(localStorage.getItem(k)) - Date.now() : null; };
  send({t: 'start', vis: document.visibilityState, focus: document.hasFocus(), hint: hint()});
  setInterval(() => send({t: 'hb', vis: document.visibilityState, focus: document.hasFocus(), wsCount, ws: lastWs && lastWs.readyState, hint: hint()}), 3000);
})();
"""


def index():
    return rx.vstack(
        rx.heading("Safari session QA"),
        rx.hstack(rx.text("count:"), rx.text(S.count, id="count")),
        rx.hstack(rx.text("uploads:"), rx.text(S.uploads.length(), id="nup"), rx.text(S.uploads.join(", "))),
        rx.hstack(rx.text("ticks:"), rx.text(S.ticks, id="ticks")),
        rx.button("inc", on_click=S.inc, id="inc"),
        rx.button("tick", on_click=S.tick, id="tick"),
        rx.upload(
            rx.text("drop a file here"),
            id="up",
            on_drop=S.handle_upload(rx.upload_files(upload_id="up")),
            border="1px dashed gray",
            padding="1em",
        ),
        on_mount=[
            rx.call_script(BEACON_JS),
            rx.call_script(REPORT_JS, callback=S.report),
            rx.call_script(AUTO_JS),
        ],
    )


app = rx.App()
app.add_page(index, route="/", on_load=S.on_load)
