"""AppHarness lifecycle probes for #7780 / #8292 (run against new and prev).

Each test prints `FACT <name> <value>` lines; the assertions encode the 0.12.1a1 changelog promises.
"""
import gc
import os
import socket
import sys
import threading
import time
import urllib.request

import psutil
import pytest

import reflex
from reflex.testing import AppHarness

EXPECT = os.environ["EXPECT_VENV"]
assert f"/envs/{EXPECT}/" in reflex.__file__, reflex.__file__


def fact(name, value):
    print(f"FACT {name} {value!r}", flush=True)


def CounterApp():
    import reflex as rx

    class S(rx.State):
        n: int = 0

        @rx.event
        def inc(self):
            self.n += 1

    def index():
        return rx.vstack(
            rx.button("inc", on_click=S.inc, id="inc"),
            rx.text(S.n, id="n"),
        )

    app = rx.App()
    app.add_page(index)


def http_ok(url):
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            return r.status
    except Exception as e:
        return repr(e)[:120]


def port_open(port):
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) == 0


def backend_port(h):
    return h.backend.servers[0].sockets[0].getsockname()[1]


def click_in_browser(url):
    """Load the page in Chromium, click #inc twice, return the counter text and console errors."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page()
        errs = []
        pg.on("console", lambda m: m.type == "error" and errs.append(m.text[:200]))
        pg.goto(url)
        pg.wait_for_selector("#inc")
        pg.wait_for_function("() => document.querySelector('#n') !== null")
        # wait for the websocket to connect before clicking
        deadline = time.time() + 30
        while time.time() < deadline:
            pg.click("#inc")
            time.sleep(0.5)
            if pg.inner_text("#n") != "0":
                break
        pg.click("#inc")
        time.sleep(0.8)
        txt = pg.inner_text("#n")
        b.close()
        return txt, errs


def descendants():
    return {c.pid for c in psutil.Process().children(recursive=True)}


@pytest.fixture(scope="module")
def app_root(tmp_path_factory):
    return tmp_path_factory.mktemp("counter_app")


def test_start_stop_twice_and_freeze(app_root):
    before_freeze = gc.get_freeze_count()
    fact("freeze_before", before_freeze)
    h = AppHarness.create(root=app_root, app_source=CounterApp)
    h.start()
    try:
        fact("frontend_url", h.frontend_url)
        bport = backend_port(h)
        fact("frontend_http", http_ok(h.frontend_url))
        fact("backend_ping", http_ok(f"http://127.0.0.1:{bport}/ping"))
        fact("freeze_running", gc.get_freeze_count())
        fact("froze_heap_flag", getattr(h, "_froze_heap", "n/a"))
        txt, errs = click_in_browser(h.frontend_url)
        fact("browser_counter", txt)
        fact("browser_console_errors", errs)
        assert txt == "2"
    finally:
        h.stop()
    fact("freeze_after_stop", gc.get_freeze_count())
    fact("backend_thread_alive", h.backend_thread.is_alive())
    fact("frontend_returncode", h.frontend_process.returncode)
    fact("backend_port_open_after_stop", port_open(bport))
    try:
        h.stop()
        fact("second_stop", "ok")
    except Exception as e:
        fact("second_stop", f"{type(e).__name__}: {e}")
        raise
    if before_freeze == 0:
        assert gc.get_freeze_count() == 0
    else:
        assert gc.get_freeze_count() == before_freeze


def test_restart_waits_for_new_frontend(app_root):
    h = AppHarness.create(root=app_root, app_source=CounterApp)
    h.start()
    url1 = h.frontend_url
    fe1 = h.frontend_process.pid
    h.stop()
    fact("url1_after_stop_http", http_ok(url1))
    t0 = time.time()
    try:
        h.start()
        fact("restart_seconds", round(time.time() - t0, 1))
        url2 = h.frontend_url
        fact("url1", url1)
        fact("url2", url2)
        fact("frontend_pid_changed", h.frontend_process.pid != fe1)
        fact("url2_http_immediately", http_ok(url2))
        txt, errs = click_in_browser(url2)
        fact("browser_counter_after_restart", txt)
        fact("browser_console_errors", errs)
        assert http_ok(url2) == 200
        assert txt == "2"
    finally:
        h.stop()


def test_failed_start_stops_backend(app_root, monkeypatch):
    """Frontend never comes up (node cannot start): start() must raise and leave nothing running."""
    monkeypatch.setenv("NODE_OPTIONS", "--require /nonexistent/qa-preload.js")
    pre_threads = {t.ident for t in threading.enumerate()}
    pre_children = descendants()
    h = AppHarness.create(root=app_root, app_source=CounterApp)
    err = None
    try:
        h.start()
    except BaseException as e:  # noqa: BLE001
        err = e
    fact("start_error", f"{type(err).__name__}: {err}" if err else None)
    fact("start_error_notes", getattr(err, "__notes__", None))
    time.sleep(2)
    bt = h.backend_thread
    fact("backend_thread_alive_after_failed_start", bt.is_alive() if bt else None)
    port = None
    try:
        port = backend_port(h)
    except Exception:
        pass
    fact("backend_port", port)
    fact("backend_port_open_after_failed_start", port_open(port) if port else None)
    leaked_threads = [t.name for t in threading.enumerate() if t.ident not in pre_threads and t.is_alive()]
    fact("leaked_threads", leaked_threads)
    fact("leaked_child_pids", sorted(descendants() - pre_children))
    fact("freeze_after_failed_start", gc.get_freeze_count())
    fact("frontend_url_after_failed_start", h.frontend_url)
    leaked = bool(bt and bt.is_alive())
    try:
        h.stop()
        fact("stop_after_failed_start", "ok")
    except Exception as e:
        fact("stop_after_failed_start", f"{type(e).__name__}: {e}")
    if bt:
        bt.join(timeout=10)
    assert err is not None
    assert not leaked, "backend thread still running after start() failed"


def test_with_block_failed_enter(app_root, monkeypatch):
    """`with AppHarness.create(...)` whose start fails: nothing must keep running."""
    monkeypatch.setenv("NODE_OPTIONS", "--require /nonexistent/qa-preload.js")
    holder = {}
    orig = AppHarness.start

    def spy(self):
        holder["h"] = self
        return orig(self)

    monkeypatch.setattr(AppHarness, "start", spy)
    with pytest.raises(BaseException) as ei:  # noqa: PT011
        with AppHarness.create(root=app_root, app_source=CounterApp):
            pass
    h = holder["h"]
    fact("enter_error", f"{ei.type.__name__}: {ei.value}")
    time.sleep(2)
    alive = h.backend_thread.is_alive() if h.backend_thread else None
    fact("backend_thread_alive_after_failed_enter", alive)
    if alive:
        h.backend.should_exit = True
        h.backend_thread.join(timeout=10)
    assert not alive


def test_user_freeze_is_not_unfrozen(app_root):
    """A suite that froze objects itself: the harness must neither freeze on top nor unfreeze it."""
    sentinel = [object() for _ in range(10)]  # noqa: F841
    if gc.get_freeze_count() == 0:
        gc.freeze()
        froze_here = True
    else:
        froze_here = False
    user_count = gc.get_freeze_count()
    fact("user_freeze_count", user_count)
    h = AppHarness.create(root=app_root, app_source=CounterApp)
    h.start()
    try:
        fact("freeze_running", gc.get_freeze_count())
        fact("froze_heap_flag", getattr(h, "_froze_heap", "n/a"))
    finally:
        h.stop()
    after = gc.get_freeze_count()
    fact("freeze_after_stop", after)
    h.stop()
    fact("freeze_after_second_stop", gc.get_freeze_count())
    if froze_here:
        gc.unfreeze()
    # frozen objects can still be freed by refcounting, so allow a tiny drop; an unfreeze drops to 0
    assert after >= user_count * 0.99, (after, user_count)


def test_freeze_made_while_running_is_thawed_by_stop(app_root):
    """Documented: stop() after a start() that froze also thaws freezes made meanwhile."""
    if gc.get_freeze_count():
        pytest.skip("interpreter starts with frozen objects: harness never freezes")
    h = AppHarness.create(root=app_root, app_source=CounterApp)
    h.start()
    try:
        c1 = gc.get_freeze_count()
        junk = [dict(a=i) for i in range(1000)]  # noqa: F841
        gc.freeze()
        c2 = gc.get_freeze_count()
        fact("freeze_running_then_user_freeze", (c1, c2))
    finally:
        h.stop()
    fact("freeze_after_stop", gc.get_freeze_count())


def test_prod_harness_stop_twice_and_restart(tmp_path_factory):
    from reflex.testing import AppHarnessProd

    root = tmp_path_factory.mktemp("prod_app")
    before = gc.get_freeze_count()
    h = AppHarnessProd.create(root=root, app_source=CounterApp)
    h.start()
    try:
        fact("prod_url1", h.frontend_url)
        fact("prod_freeze_running", (before, gc.get_freeze_count(), getattr(h, "_froze_heap", "n/a")))
        txt, errs = click_in_browser(h.frontend_url)
        fact("prod_counter", txt)
        fact("prod_console_errors", errs)
    finally:
        h.stop()
    try:
        h.stop()
        fact("prod_second_stop", "ok")
    except Exception as e:
        fact("prod_second_stop", f"{type(e).__name__}: {e}")
    fact("prod_freeze_after_stop", gc.get_freeze_count())
    h.start()
    try:
        fact("prod_url2", h.frontend_url)
        txt2, errs2 = click_in_browser(h.frontend_url)
        fact("prod_counter_after_restart", txt2)
        fact("prod_console_errors_after_restart", errs2)
    finally:
        h.stop()
    assert txt == "2" and txt2 == "2"
