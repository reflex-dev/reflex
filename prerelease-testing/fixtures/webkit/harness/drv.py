"""Browser sessions (Safari via safaridriver, Firefox via Marionette) and server-log analysis for the session matrix."""

import collections
import os
import re
import shutil
import signal
import subprocess
import sys
import time

S = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, S)
from mn import MN  # noqa: E402
from wd import WD  # noqa: E402

FIREFOX = "/Applications/Firefox.app/Contents/MacOS/firefox"
TOAST = "const t = document.querySelector('[data-sonner-toast]'); return t ? t.innerText.replace(/\\s+/g, ' ') : null;"
STATE = (
    "const g = (s) => { const e = document.querySelector(s); return e ? e.textContent : null; };"
    "const t = document.querySelector('[data-sonner-toast]');"
    "return {title: document.title, count: g('#count'), uploads: g('#nup'), ticks: g('#ticks'),"
    " reloads: sessionStorage.getItem('qa_reloads'), secure: window.isSecureContext,"
    " toast: t ? t.innerText.replace(/\\s+/g, ' ') : null};"
)


class Browser:
    """One fresh browser session with a throwaway profile."""

    def __init__(self, kind, tag="x"):
        self.kind = kind
        self.proc = None
        if kind == "safari":
            self.d = WD()
        else:
            prof = f"{S}/ff/prof_{tag}_{int(time.time())}"
            os.makedirs(prof)
            shutil.copy(f"{S}/ff/user.js", prof)
            self.proc = subprocess.Popen(
                [FIREFOX, "--headless", "--marionette", "--no-remote", "--profile", prof],
                stdout=open(f"{S}/logs/firefox_{tag}.log", "w"),
                stderr=subprocess.STDOUT,
                env={**os.environ, "MOZ_REMOTE_ALLOW_SYSTEM_ACCESS": "1", "MOZ_HEADLESS_WIDTH": "1280", "MOZ_HEADLESS_HEIGHT": "900"},
            )
            self.d = MN()
            self.prof = prof

    def get(self, url):
        return self.d.get(url)

    def js(self, script, *args):
        return self.d.js(script, *args)

    def state(self):
        try:
            return self.d.js(STATE)
        except Exception as e:  # noqa: BLE001
            return {"error": f"{type(e).__name__}: {str(e)[:80]}"}

    def frame(self, i=0):
        return self.d.frame(i)

    def top(self):
        return self.d.top()

    def shot(self, name):
        sub = "sf" if self.kind == "safari" else "ff"
        try:
            return self.d.shot(f"{S}/shots/{sub}/{name}.png")
        except Exception as e:  # noqa: BLE001
            return f"<shot failed: {e}>"

    def cookies(self):
        """Cookies Firefox stores (with partition keys), or Safari's top-level cookie list."""
        try:
            if self.kind == "firefox":
                return [
                    f"{c['name'].rsplit('_', 1)[0]} host={c['host']} secure={c['secure']} "
                    f"sameSite={ {0: 'None', 1: 'Lax', 2: 'Strict', 256: 'unset'}.get(c['sameSite'], c['sameSite'])} "
                    f"partitionKey={c['partitionKey'] or '-'}"
                    for c in self.d.jar()
                ]
            return [
                f"{c['name'].rsplit('_', 1)[0]} secure={c.get('secure')} sameSite={c.get('sameSite')} domain={c.get('domain')}"
                for c in self.d.cookies()
                if "reflex_session" in c["name"]
            ]
        except Exception as e:  # noqa: BLE001
            return [f"<cookies failed: {e}>"]

    def wait_done(self, framed=False, timeout=60):
        """Poll until the auto loop sets the title to QA DONE; return the final page state."""
        end = time.time() + timeout
        st = {}
        while time.time() < end:
            try:
                if framed:
                    self.top()
                    self.frame(0)
                st = self.state()
            except Exception as e:  # noqa: BLE001
                st = {"error": str(e)[:80]}
            if st.get("title") == "QA DONE":
                break
            time.sleep(0.5)
        time.sleep(1.5)
        try:
            if framed:
                self.top()
                self.frame(0)
            st = self.state()
        finally:
            if framed:
                try:
                    self.top()
                except Exception:  # noqa: BLE001
                    pass
        return st

    def quit(self):
        try:
            if self.kind == "safari":
                self.d.quit()
            else:
                self.d.quit()
        except Exception:  # noqa: BLE001
            pass
        if self.proc:
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.send_signal(signal.SIGKILL)
                self.proc.wait(10)
            shutil.rmtree(self.prof, ignore_errors=True)


def mark(app, text):
    with open(f"{S}/apps/{app}/qa.log", "a") as f:
        f.write(f"{time.strftime('%H:%M:%S')} === MARK {text}\n")


def log_slice(app, start, end):
    lines = open(f"{S}/apps/{app}/qa.log").read().splitlines()
    out, on = [], False
    for ln in lines:
        if ln.endswith(f"=== MARK {start}"):
            on = True
            continue
        if ln.endswith(f"=== MARK {end}"):
            break
        if on:
            out.append(ln)
    return out


REQ = re.compile(r"REQ (HT|WE) (\S*) ?(\S+) origin=(\S+) cookies=\[([^\]]*)\] -> (\S+)( \S+)?(?: set-cookie=\[(.*)\])?")


def summarize(lines):
    """Condense one test's server log: requests by path/status/cookies, on_load counts and tokens, uploads, warnings."""
    reqs = collections.Counter()
    loads, toks, ups, warns = [], [], [], []
    for ln in lines:
        m = REQ.search(ln)
        if m:
            kind, method, path, origin, cookies, status = m.group(1, 2, 3, 4, 5, 6)
            ck = ",".join(sorted({c.split("#")[0] for c in cookies.split(",") if c})) or "none"
            if kind == "WE":
                status = status.replace("websocket.", "ws.")
            reqs[f"{method or 'WS'} {path} {status} ck={ck}"] += 1
            continue
        m = re.search(r"EVT on_load count=(\d+) uploads=(\d+) tok=(\w+)", ln)
        if m:
            loads.append(int(m.group(1)))
            toks.append(m.group(3))
            continue
        m = re.search(r"EVT upload .* total=(\d+) count=\d+ tok=(\w+)", ln)
        if m:
            ups.append(int(m.group(1)))
            toks.append(m.group(2))
            continue
        if "LOGGER" in ln and "WARNING" in ln:
            warns.append(ln.split("WARNING", 1)[1].strip()[:110])
    return {
        "on_load": loads,
        "uploads": ups,
        "tokens": len(set(toks)),
        "reqs": dict(reqs),
        "warnings": warns,
    }
