"""Browser regressions for client-storage writes during hydration and assigned defaults."""

import logging
import re
import time
from collections.abc import Callable, Generator
from itertools import pairwise
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import Page, WebSocketRoute, expect
from reflex_base.config import get_config

from reflex.testing import AppHarness, AppHarnessProd
from tests.integration.utils import CLIENT_TOKEN_JS, SESSION_REFRESH_KEY_JS


def HydrationStorageApp():
    """Create an app with mismatched defaults and hydration-time storage writes."""
    import uuid

    import reflex as rx
    from reflex.constants.state import FIELD_MARKER

    class StorageState(rx.State):
        local: str = rx.LocalStorage("local-default", name="hydrate-local")
        session: str = rx.SessionStorage("session-default", name="hydrate-session")
        cookie: str = rx.Cookie("cookie-default", name="hydrate-cookie")
        annotated_local: rx.Field[rx.LocalStorage] = rx.field(
            rx.LocalStorage("light", name="hydrate-annotated-local", sync=True)
        )
        annotated_session: rx.SessionStorage | None = rx.SessionStorage(
            "light", name="hydrate-annotated-session"
        )
        annotated_cookie: rx.Cookie = rx.Cookie(
            "light", name="hydrate-annotated-cookie"
        )
        nonce: rx.Field[str] = rx.field(default_factory=lambda: uuid.uuid4().hex)

        @rx.event
        def change_annotated(self):
            """Assign plain strings to storage-annotated vars."""
            for name in ("annotated_local", "annotated_session", "annotated_cookie"):
                setattr(self, name, "changed")

        @rx.var
        def checked(self) -> str:
            """Clear rejected values in each storage type.

            Returns:
                The current values for display.
            """
            if self.local == "bad":
                self.local = ""
            if self.session == "bad":
                self.session = ""
            if self.cookie == "bad":
                self.cookie = ""
            return f"{self.local}|{self.session}|{self.cookie}"

        @rx.event
        def load(self):
            """Provide an on-load event for the second page."""

    class ReconcileState(rx.State):
        token_hash: str = rx.LocalStorage("", name="hydrate-token-hash")

        @rx.state._override_base_method
        def get_delta(self):
            """Replace a stale token hash, as auth plugins reconcile theirs.

            Returns:
                The delta, with a stale token hash replaced.
            """
            delta = super().get_delta()
            subdelta = delta.get(self.get_full_name(), {})
            if subdelta.get("token_hash" + FIELD_MARKER) == "stale":
                subdelta["token_hash" + FIELD_MARKER] = "fresh"
            return delta

    class AssignedStorageState(rx.State):
        local: str = rx.LocalStorage("declared", name="assigned-local")
        session: str = rx.SessionStorage("declared", name="assigned-session")
        cookie: str = rx.Cookie("declared", name="assigned-cookie")

        @rx.event
        def change(self):
            """Change the values the browser stores."""
            self.local = "changed"
            self.session = "changed"
            self.cookie = "changed"

    fields = AssignedStorageState.__fields__
    fields["local"].set_default(rx.LocalStorage("assigned", name="assigned-local"))
    fields["session"].set_default(
        rx.SessionStorage("assigned", name="assigned-session")
    )
    fields["cookie"].set_default(rx.Cookie("assigned", name="assigned-cookie"))

    class PreferenceState(rx.ComponentState):
        pref: str = rx.LocalStorage("declared", name="assigned-pref")

        @rx.event
        def change(self):
            """Change the preference the browser stores."""
            self.pref = "changed"

        @classmethod
        def get_component(cls, initial: str) -> rx.Component:
            """Configure the preference default for this component.

            Args:
                initial: The preference's default value.

            Returns:
                The preference and a button changing it.
            """
            cls.__fields__["pref"].set_default(
                rx.LocalStorage(initial, name="assigned-pref")
            )
            return rx.box(
                rx.text(cls.pref, id="assigned-pref"),
                rx.button("Change", on_click=cls.change, id="change-pref"),
            )

    class SyncState(rx.State):
        value: str = rx.LocalStorage("", name="hydrate-sync", sync=True)

        @rx.event
        def set_value(self, value: str):
            """Store a value that other tabs pick up.

            Args:
                value: The value to store.
            """
            self.value = value

    class ReplaceState(rx.State):
        value: str = rx.LocalStorage("", name="hydrate-replace", sync=True)
        plain: str = rx.LocalStorage("", name="hydrate-replace-plain")
        _keep: bool = False

        @rx.event
        def keep_sent(self):
            """Store the value the override replaced at boot, now unreplaced."""
            self._keep = True
            self.value = self.plain = "sent"

        @rx.state._override_base_method
        def get_delta(self):
            """Replace the stored values until a handler stores them on purpose.

            Returns:
                The delta, with the values replaced.
            """
            delta = super().get_delta()
            subdelta = delta.get(self.get_full_name(), {})
            for var in ("value", "plain"):
                if not self._keep and subdelta.get(var + FIELD_MARKER) == "sent":
                    subdelta[var + FIELD_MARKER] = "replaced"
            return delta

    class SharedNameState(rx.State):
        synced: str = rx.LocalStorage("", name="hydrate-shared", sync=True)
        synced2: str = rx.LocalStorage("", name="hydrate-shared", sync=True)
        plain: str = rx.LocalStorage("", name="hydrate-shared")

        @rx.event
        def set_plain(self, value: str):
            """Store a value through the var that shares the synced var's name.

            Args:
                value: The value to store.
            """
            self.plain = value

        @rx.event
        def set_synced(self, value: str):
            """Store a value through the synced var.

            Args:
                value: The value to store.
            """
            self.synced = value

    class SharedOverrideState(rx.State):
        first: str = rx.LocalStorage("", name="hydrate-shared-override", sync=True)
        second: str = rx.LocalStorage("", name="hydrate-shared-override", sync=True)

        @rx.event
        def set_second(self, value: str):
            """Store a value through the second var.

            Args:
                value: The value to store.
            """
            self.second = value

        @rx.state._override_base_method
        def get_delta(self):
            """Replace the first var's "x".

            Returns:
                The delta, with the value replaced.
            """
            delta = super().get_delta()
            subdelta = delta.get(self.get_full_name(), {})
            if subdelta.get("first" + FIELD_MARKER) == "x":
                subdelta["first" + FIELD_MARKER] = "x-replaced"
            return delta

    class ClearState(rx.State):
        first: str = rx.LocalStorage("first default", name="hydrate-clear", sync=True)
        second: str = rx.LocalStorage("second default", name="hydrate-clear", sync=True)

        @rx.event
        def store(self):
            """Store a value under the storage name both vars share."""
            self.first = "stored"

    def synced():
        """Display a browser storage var synced across tabs.

        Returns:
            The page component.
        """
        return rx.box(
            rx.text(SyncState.value, id="sync-value"),
            rx.button("Old", on_click=SyncState.set_value("old"), id="set-old"),
            rx.button("New", on_click=SyncState.set_value("new"), id="set-new"),
            rx.text(ReplaceState.value, id="replace-value"),
            rx.text(ReplaceState.plain, id="replace-plain"),
            rx.button("Keep", on_click=ReplaceState.keep_sent, id="keep-sent"),
            rx.text(SharedNameState.synced, id="shared-value"),
            rx.text(SharedNameState.synced2, id="shared-value-2"),
            rx.button(
                "Synced new",
                on_click=SharedNameState.set_synced("new"),
                id="set-synced-new",
            ),
            rx.text(SharedOverrideState.first, id="override-first"),
            rx.text(SharedOverrideState.second, id="override-second"),
            rx.button(
                "Second x", on_click=SharedOverrideState.set_second("x"), id="set-x"
            ),
            rx.button(
                "Second y", on_click=SharedOverrideState.set_second("y"), id="set-y"
            ),
            rx.button(
                "Plain old",
                on_click=SharedNameState.set_plain("old"),
                id="set-plain-old",
            ),
            rx.text(ClearState.first, "|", ClearState.second, id="clear-values"),
            rx.button("Store", on_click=ClearState.store, id="store-clear"),
            rx.button("Clear", on_click=rx.clear_local_storage(), id="clear-storage"),
            rx.text(rx.cond(rx.State.is_hydrated, "true", "false"), id="hydrated"),
        )

    def index():
        """Display hydration and normalized storage values.

        Returns:
            The page component.
        """
        return rx.box(
            rx.text(StorageState.checked, id="checked"),
            rx.text(
                StorageState.annotated_local,
                "|",
                StorageState.annotated_session,
                "|",
                StorageState.annotated_cookie,
                id="annotated",
            ),
            rx.button(
                "Change annotated",
                on_click=StorageState.change_annotated,
                id="change-annotated",
            ),
            rx.text(rx.cond(rx.State.is_hydrated, "true", "false"), id="hydrated"),
            rx.text(ReconcileState.token_hash, id="token-hash"),
        )

    def assigned():
        """Display browser storage vars whose defaults are assigned to their class.

        Returns:
            The page component.
        """
        return rx.box(
            rx.text(AssignedStorageState.local, id="assigned-local"),
            rx.text(AssignedStorageState.session, id="assigned-session"),
            rx.text(AssignedStorageState.cookie, id="assigned-cookie"),
            rx.button("Change", on_click=AssignedStorageState.change, id="change"),
            PreferenceState.create(initial="assigned"),
            rx.text(rx.cond(rx.State.is_hydrated, "true", "false"), id="hydrated"),
        )

    app = rx.App()
    app.add_page(index)
    app.add_page(index, route="/loaded", on_load=StorageState.load)
    app.add_page(assigned, route="/assigned")
    app.add_page(synced, route="/synced")


@pytest.fixture(
    scope="module",
    params=[
        (AppHarness, "websocket"),
        (AppHarnessProd, "websocket"),
        # The Socket.IO client hydrates in its CONNECT packet, which state.js
        # measures against the server's limit through socket.io-client internals.
        (AppHarness, "socketio"),
    ],
    ids=["dev", "prod", "dev-socketio"],
)
def hydration_storage_app(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Generator[AppHarness, None, None]:
    """Run the same storage app in development and production, and on Socket.IO.

    Args:
        request: The fixture request, whose param names the harness and the
            event transport.
        tmp_path_factory: The temporary directory factory.

    Yields:
        The running app harness.
    """
    harness_type, transport = request.param
    with pytest.MonkeyPatch.context() as env:
        env.setenv("REFLEX_TRANSPORT", transport)
        with harness_type.create(
            root=tmp_path_factory.mktemp("hydration_storage"),
            app_source=HydrationStorageApp,
        ) as harness:
            yield harness


@pytest.mark.parametrize("route", ["", "loaded"])
def test_hydration_storage(hydration_storage_app: AppHarness, page: Page, route: str):
    """Defaults stay absent, and computed-var corrections persist after reload.

    Args:
        hydration_storage_app: The running app.
        page: A fresh browser page.
        route: The page with or without on-load handlers.
    """
    assert hydration_storage_app.frontend_url is not None
    page.goto(f"{hydration_storage_app.frontend_url.rstrip('/')}/{route}")
    expect(page.locator("#hydrated")).to_have_text("true")
    expect(page.locator("#checked")).to_have_text(
        "local-default|session-default|cookie-default"
    )
    assert page.evaluate("localStorage.getItem('hydrate-local')") is None
    assert page.evaluate("sessionStorage.getItem('hydrate-session')") is None
    assert not any(
        cookie.get("name") == "hydrate-cookie" for cookie in page.context.cookies()
    )

    page.evaluate("""() => {
        localStorage.setItem('hydrate-local', 'bad');
        sessionStorage.setItem('hydrate-session', 'bad');
        document.cookie = 'hydrate-cookie=bad; path=/';
    }""")
    page.reload()
    expect(page.locator("#hydrated")).to_have_text("true")
    expect(page.locator("#checked")).to_have_text("||")
    page.wait_for_function("""() =>
        localStorage.getItem('hydrate-local') === '' &&
        sessionStorage.getItem('hydrate-session') === '' &&
        document.cookie.split('; ').includes('hydrate-cookie=')
    """)
    page.reload()
    expect(page.locator("#hydrated")).to_have_text("true")
    expect(page.locator("#checked")).to_have_text("||")


@pytest.mark.parametrize("route", ["", "loaded"])
def test_hydration_reconciles_storage_in_get_delta(
    hydration_storage_app: AppHarness, page: Page, route: str
):
    """A get_delta override reconciles the client storage a page boots with.

    Args:
        hydration_storage_app: The running app.
        page: A fresh browser page.
        route: The page with or without on-load handlers.
    """
    assert hydration_storage_app.frontend_url is not None
    page.goto(f"{hydration_storage_app.frontend_url.rstrip('/')}/{route}")
    expect(page.locator("#hydrated")).to_have_text("true")
    assert page.evaluate("localStorage.getItem('hydrate-token-hash')") is None

    page.evaluate("localStorage.setItem('hydrate-token-hash', 'stale')")
    page.reload()
    expect(page.locator("#hydrated")).to_have_text("true")
    expect(page.locator("#token-hash")).to_have_text("fresh")
    page.wait_for_function("localStorage.getItem('hydrate-token-hash') === 'fresh'")


def test_storage_annotations_hydrate_and_persist(
    hydration_storage_app: AppHarness,
    page: Page,
    caplog: pytest.LogCaptureFixture,
    request: pytest.FixtureRequest,
):
    """Storage-annotated vars accept browser strings without logging type errors.

    Args:
        hydration_storage_app: The running app.
        page: A fresh browser page.
        caplog: Captured server log records.
        request: The request used to remove the log handler after the test.
    """
    field_logger = logging.getLogger("reflex_base.vars.base")
    field_logger.addHandler(caplog.handler)
    request.addfinalizer(lambda: field_logger.removeHandler(caplog.handler))
    assert hydration_storage_app.frontend_url is not None
    page.goto(hydration_storage_app.frontend_url)
    expect(page.locator("#hydrated")).to_have_text("true")
    expect(page.locator("#annotated")).to_have_text("light|light|light")
    page.evaluate("""() => {
        localStorage.setItem('hydrate-annotated-local', 'saved');
        sessionStorage.setItem('hydrate-annotated-session', 'saved');
        document.cookie = 'hydrate-annotated-cookie=saved; path=/';
    }""")

    page.reload()
    expect(page.locator("#hydrated")).to_have_text("true")
    expect(page.locator("#annotated")).to_have_text("saved|saved|saved")
    page.locator("#change-annotated").click()
    page.wait_for_function("""() =>
        localStorage.getItem('hydrate-annotated-local') === 'changed' &&
        sessionStorage.getItem('hydrate-annotated-session') === 'changed' &&
        document.cookie.split('; ').includes('hydrate-annotated-cookie=changed')
    """)
    page.reload()
    expect(page.locator("#hydrated")).to_have_text("true")
    expect(page.locator("#annotated")).to_have_text("changed|changed|changed")
    assert not [
        record.getMessage()
        for record in caplog.records
        if record.name == field_logger.name and record.levelno >= logging.ERROR
    ]


# The browser storage vars of the assigned page, by element id suffix.
VARS = ("local", "session", "cookie", "pref")


def test_assigned_storage_default_persists(
    hydration_storage_app: AppHarness, page: Page
):
    """A browser storage default set through its field keeps the var in the browser.

    Args:
        hydration_storage_app: The running app.
        page: A fresh browser page.
    """
    assert hydration_storage_app.frontend_url is not None
    url = f"{hydration_storage_app.frontend_url.rstrip('/')}/assigned"
    page.goto(url)
    expect(page.locator("#hydrated")).to_have_text("true")
    for var in VARS:
        expect(page.locator(f"#assigned-{var}")).to_have_text("assigned")

    page.locator("#change").click()
    page.locator("#change-pref").click()
    page.wait_for_function("""() =>
        localStorage.getItem('assigned-local') === 'changed' &&
        sessionStorage.getItem('assigned-session') === 'changed' &&
        localStorage.getItem('assigned-pref') === 'changed' &&
        document.cookie.split('; ').includes('assigned-cookie=changed')
    """)

    # A new tab starts a new session, which reads the values from the browser.
    other = page.context.new_page()
    other.goto(url)
    expect(other.locator("#hydrated")).to_have_text("true")
    # Session storage belongs to its tab, so the new tab starts from the default.
    for var in VARS:
        expected = "assigned" if var == "session" else "changed"
        expect(other.locator(f"#assigned-{var}")).to_have_text(expected)

    # Reloading the tab keeps its session storage.
    page.reload()
    expect(page.locator("#hydrated")).to_have_text("true")
    for var in VARS:
        expect(page.locator(f"#assigned-{var}")).to_have_text("changed")
    assert page.evaluate("sessionStorage.getItem('assigned-session')") == "changed"


# Records the page's own writes of the synced var, and stores values as another
# tab would: its storage event carries `event` (the value stored by default, none
# if null).
SYNC_HELPERS = """
window.syncWrites = [];
const setItem = Storage.prototype.setItem;
Storage.prototype.setItem = function (key, value) {
    if (key === "hydrate-sync") {
        window.syncWrites.push(value);
    }
    return setItem.call(this, key, value);
};
window.otherTabStores = (value, { key = "hydrate-sync", event = value } = {}) => {
    setItem.call(localStorage, key, value);
    if (event !== null) {
        window.dispatchEvent(new StorageEvent("storage", {
            key, newValue: event, storageArea: localStorage,
        }));
    }
};
"""


def open_synced(app: AppHarness, page: Page) -> str:
    """Open the synced page with the helpers above and wait for hydration.

    Args:
        app: The running app.
        page: The page to open it in.

    Returns:
        The URL of the synced page.
    """
    assert app.frontend_url is not None
    url = f"{app.frontend_url.rstrip('/')}/synced"
    page.add_init_script(SYNC_HELPERS)
    page.goto(url)
    expect(page.locator("#hydrated")).to_have_text("true")
    return url


def wait_until(page: Page, condition: Callable[[], bool]):
    """Wait for a condition while Playwright keeps dispatching websocket messages.

    Args:
        page: The page whose event loop dispatches the messages.
        condition: The condition to wait for.

    Raises:
        TimeoutError: If the condition does not hold within 10 seconds.
    """
    for _ in range(100):
        if condition():
            return
        page.wait_for_timeout(100)
    msg = "Condition not met within 10 seconds."
    raise TimeoutError(msg)


class EventSocket:
    """Records a page's event messages and holds back the server's replies on request."""

    def __init__(self, page: Page, hold: bool = False):
        """Route the page's event websocket through this object.

        Args:
            page: The page whose websocket to route.
            hold: Whether to hold back the replies from the start.
        """
        self.page = page
        self.sent: list[str] = []
        self.held: list[str | bytes] | None = [] if hold else None
        self.route: WebSocketRoute | None = None
        page.route_web_socket(re.compile(r".*/_event"), self._connect)

    def _connect(self, route: WebSocketRoute):
        """Forward the page's messages and the server's, except held replies.

        Args:
            route: The intercepted websocket.
        """
        server = route.connect_to_server()
        self.route = route

        def to_server(message: str | bytes):
            self.sent.append(str(message))
            server.send(message)

        def to_page(message: str | bytes):
            if self.held is not None and '"event"' in str(message):
                self.held.append(message)
            else:
                route.send(message)

        route.on_message(to_server)
        server.on_message(to_page)

    def wait_sent(self, *parts: str):
        """Wait until the page sent a message containing all the parts.

        Args:
            parts: The substrings of the message.
        """
        wait_until(
            self.page,
            lambda: any(all(part in m for part in parts) for m in self.sent),
        )

    def hold(self):
        """Hold back the server's replies from now on."""
        self.held = []

    def release(self):
        """Deliver the held replies in order and stop holding them back."""
        assert self.route is not None
        assert self.held is not None
        held, self.held = self.held, None
        for message in held:
            self.route.send(message)


def test_synced_storage_echo_keeps_newer_value(
    hydration_storage_app: AppHarness, page: Page
):
    """A booting tab does not write back a synced value another tab changed meanwhile.

    The second tab boots with the stored value while its replies are held back,
    and the first tab stores a newer value before they arrive.

    Args:
        hydration_storage_app: The running app.
        page: A fresh browser page.
    """
    url = open_synced(hydration_storage_app, page)
    page.locator("#set-old").click()
    page.wait_for_function("localStorage.getItem('hydrate-sync') === 'old'")

    other = page.context.new_page()
    other.add_init_script(SYNC_HELPERS)
    socket = EventSocket(other, hold=True)
    other.goto(url)
    # The boot event is sent once the page's effects, storage listener included, ran.
    socket.wait_sent("hydrate_and_load", '"old"')

    page.locator("#set-new").click()
    page.wait_for_function("localStorage.getItem('hydrate-sync') === 'new'")
    socket.wait_sent("update_vars_internal", '"new"')

    socket.release()
    expect(other.locator("#hydrated")).to_have_text("true")
    expect(other.locator("#sync-value")).to_have_text("new")
    expect(page.locator("#sync-value")).to_have_text("new")
    other.wait_for_timeout(500)
    assert "old" not in other.evaluate("window.syncWrites")
    assert page.evaluate("localStorage.getItem('hydrate-sync')") == "new"


def test_synced_storage_event_sends_stored_value(
    hydration_storage_app: AppHarness, page: Page
):
    """A late storage event syncs the value stored now, not the event's ``newValue``.

    Args:
        hydration_storage_app: The running app.
        page: A fresh browser page.
    """
    open_synced(hydration_storage_app, page)
    page.evaluate("window.otherTabStores('stored', { event: 'late' })")
    expect(page.locator("#sync-value")).to_have_text("stored")
    page.wait_for_timeout(500)
    assert "late" not in page.evaluate("window.syncWrites")
    assert page.evaluate("localStorage.getItem('hydrate-sync')") == "stored"


def test_cleared_storage_resets_synced_vars_in_other_tabs(
    hydration_storage_app: AppHarness, page: Page
):
    """Clearing localStorage resets the synced vars of every tab to their defaults.

    The vars share one storage name but keep their own defaults, and no tab
    writes a default back to the cleared storage.

    Args:
        hydration_storage_app: The running app.
        page: A fresh browser page.
    """
    url = open_synced(hydration_storage_app, page)
    other = page.context.new_page()
    other.goto(url)
    expect(other.locator("#hydrated")).to_have_text("true")
    page.locator("#store-clear").click()
    expect(other.locator("#clear-values")).to_have_text("stored|stored")

    page.locator("#clear-storage").click()
    for tab in (page, other):
        expect(tab.locator("#clear-values")).to_have_text(
            "first default|second default"
        )
    other.wait_for_timeout(500)
    for tab in (page, other):
        assert tab.locator("#clear-values").inner_text() == (
            "first default|second default"
        )
    assert page.evaluate("localStorage.getItem('hydrate-clear')") is None


@pytest.mark.parametrize("notified", [True, False])
def test_synced_storage_echo_crossed_by_another_tab_is_not_written(
    hydration_storage_app: AppHarness, page: Page, notified: bool
):
    """An echo of a value another tab replaced after it was sent is not written back.

    The tab may get the echo before the storage event of the newer value.

    Args:
        hydration_storage_app: The running app.
        page: A fresh browser page.
        notified: Whether the tab got the newer value's storage event before the echo.
    """
    open_synced(hydration_storage_app, page)
    # Another tab stores "sent", then "newer" before the echo of "sent" arrives.
    page.evaluate(
        """notified => {
            window.otherTabStores('sent');
            window.otherTabStores('newer', { event: notified ? 'newer' : null });
        }""",
        notified,
    )
    if not notified:
        expect(page.locator("#sync-value")).to_have_text("sent")
        page.evaluate("window.otherTabStores('newer')")
    expect(page.locator("#sync-value")).to_have_text("newer")
    page.wait_for_timeout(500)
    assert "sent" not in page.evaluate("window.syncWrites")
    assert page.evaluate("localStorage.getItem('hydrate-sync')") == "newer"


@pytest.mark.parametrize(
    ("button", "key", "display"),
    [
        ("set-old", "hydrate-sync", "sync-value"),
        ("set-plain-old", "hydrate-shared", "shared-value"),
    ],
    ids=["same_var", "shared_name"],
)
def test_synced_storage_echo_after_own_write_is_written(
    hydration_storage_app: AppHarness, page: Page, button: str, key: str, display: str
):
    """An echo is written over a value the tab itself stored after sending it.

    The handler's reply is older than the echo, whether the handler stored the
    synced var or another var of the same name.

    Args:
        hydration_storage_app: The running app.
        page: A fresh browser page.
        button: The button whose handler stores "old".
        key: The storage name the handler writes.
        display: The id of the element showing the synced var.
    """
    socket = EventSocket(page)
    open_synced(hydration_storage_app, page)

    socket.hold()
    page.locator(f"#{button}").click()
    socket.wait_sent('"old"')
    page.evaluate("key => window.otherTabStores('sent', { key })", key)
    socket.wait_sent("update_vars_internal", '"sent"')

    socket.release()
    expect(page.locator(f"#{display}")).to_have_text("sent")
    page.wait_for_timeout(500)
    assert page.evaluate("key => localStorage.getItem(key)", key) == "sent"


def test_synced_storage_shared_name_syncs_siblings_in_writing_tab(
    hydration_storage_app: AppHarness, page: Page
):
    """A write to one var sharing a storage name updates the others in the writing tab.

    Args:
        hydration_storage_app: The running app.
        page: A fresh browser page.
    """
    socket = EventSocket(page)
    open_synced(hydration_storage_app, page)
    page.locator("#set-synced-new").click()
    expect(page.locator("#shared-value")).to_have_text("new")
    expect(page.locator("#shared-value-2")).to_have_text("new")
    page.wait_for_timeout(500)
    assert page.evaluate("localStorage.getItem('hydrate-shared')") == "new"
    assert not [m for m in socket.sent if "update_vars_internal" in m]


def test_synced_storage_shared_name_override_keeps_syncing(
    hydration_storage_app: AppHarness, page: Page
):
    """A get_delta override replacing one shared-name value leaves later writes synced.

    Args:
        hydration_storage_app: The running app.
        page: A fresh browser page.
    """
    socket = EventSocket(page)
    open_synced(hydration_storage_app, page)
    page.locator("#set-x").click()
    expect(page.locator("#override-first")).to_have_text("x-replaced")
    expect(page.locator("#override-second")).to_have_text("x")
    page.locator("#set-y").click()
    expect(page.locator("#override-first")).to_have_text("y")
    expect(page.locator("#override-second")).to_have_text("y")
    page.wait_for_timeout(500)
    assert page.evaluate("localStorage.getItem('hydrate-shared-override')") == "y"
    assert not [m for m in socket.sent if "update_vars_internal" in m]


@pytest.mark.parametrize("other_tab_stores", [False, True], ids=["alone", "other_tab"])
@pytest.mark.parametrize("synced", [True, False], ids=["synced", "plain"])
def test_replaced_storage_echo_does_not_hide_later_change(
    hydration_storage_app: AppHarness, page: Page, synced: bool, other_tab_stores: bool
):
    """A value sent at boot whose echo was replaced is written when a handler sets it.

    Also after another tab stored a value meanwhile, synced or not.

    Args:
        hydration_storage_app: The running app.
        page: A fresh browser page.
        synced: Whether the var is synced across tabs.
        other_tab_stores: Whether another tab stores a value before the handler runs.
    """
    key, display = (
        ("hydrate-replace", "#replace-value")
        if synced
        else ("hydrate-replace-plain", "#replace-plain")
    )
    open_synced(hydration_storage_app, page)
    page.evaluate("key => localStorage.setItem(key, 'sent')", key)
    page.reload()
    expect(page.locator("#hydrated")).to_have_text("true")
    expect(page.locator(display)).to_have_text("replaced")
    page.wait_for_function(f"localStorage.getItem('{key}') === 'replaced'")

    if other_tab_stores:
        page.evaluate("key => window.otherTabStores('newer', { key })", key)
        expect(page.locator(display)).to_have_text("newer" if synced else "replaced")

    page.locator("#keep-sent").click()
    expect(page.locator(display)).to_have_text("sent")
    page.wait_for_function(f"localStorage.getItem('{key}') === 'sent'")
    page.wait_for_timeout(500)
    expect(page.locator(display)).to_have_text("sent")
    assert page.evaluate("key => localStorage.getItem(key)", key) == "sent"


def test_synced_storage_event_while_disconnected_sends_current_value(
    hydration_storage_app: AppHarness, page: Page
):
    """A storage event received while disconnected syncs the value stored at send time.

    Args:
        hydration_storage_app: The running app.
        page: A fresh browser page.
    """
    socket = EventSocket(page)
    open_synced(hydration_storage_app, page)
    # Disconnect as on navigation, then another tab stores twice before the
    # reconnect sends the queued event.
    page.evaluate(
        """() => {
            window.dispatchEvent(new Event('pagehide'));
            window.otherTabStores('stale');
            window.otherTabStores('fresh', { event: null });
        }"""
    )
    socket.wait_sent("update_vars_internal")
    page.wait_for_timeout(500)
    expect(page.locator("#sync-value")).to_have_text("fresh")
    assert not any("update_vars_internal" in m and '"stale"' in m for m in socket.sent)
    assert page.evaluate("localStorage.getItem('hydrate-sync')") == "fresh"


def test_refused_hydration_retries_with_backoff(
    hydration_storage_app: AppHarness, page: Page
):
    """A CONNECT packet dropped by a proxy limit is retried with backoff and reported.

    Args:
        hydration_storage_app: The running app.
        page: A fresh browser page.
    """
    assert hydration_storage_app.frontend_url is not None
    opens: list[float] = []
    page.on(
        "websocket",
        lambda ws: opens.append(time.monotonic()) if "/_event" in ws.url else None,
    )

    def proxy(route: WebSocketRoute):
        """Close the transport on a large frame, like a proxy with its own limit.

        Args:
            route: The intercepted websocket.
        """
        server = route.connect_to_server()
        route.on_message(
            lambda m: route.close() if len(m) > 100_000 else server.send(m)
        )
        server.on_message(route.send)

    page.route_web_socket(re.compile(r".*/_event"), proxy)
    page.goto(hydration_storage_app.frontend_url)
    expect(page.locator("#hydrated")).to_have_text("true")

    page.evaluate("localStorage.setItem('hydrate-local', 'x'.repeat(200_000))")
    opens.clear()
    page.reload()
    expect(page.get_by_text("Cannot connect to server")).to_be_visible()
    deadline = time.monotonic() + 10
    while len(opens) < 4 and time.monotonic() < deadline:
        page.wait_for_timeout(100)
    # Each retry waits 200 ms longer than the one before; an immediate
    # reconnect retries within a few ms.
    gaps = [b - a for a, b in pairwise(opens[:4])]
    assert len(gaps) == 3, gaps
    assert all(gap > 0.15 for gap in gaps), gaps
    assert gaps[0] < gaps[2], gaps
    expect(page.locator("#hydrated")).to_have_text("false")

    page.evaluate("localStorage.removeItem('hydrate-local')")
    page.reload()
    expect(page.locator("#hydrated")).to_have_text("true")


def test_hydration_over_server_limit_is_reported_once(
    hydration_storage_app: AppHarness, page: Page
):
    """A hydrate over the server's limit is reported once and not retried.

    Socket.IO checks it against the limit its handshake announced, before
    sending it. The plain WebSocket sends it with its connect frame, which
    saves the handshake round trip, and reports the server refusing it.

    Args:
        hydration_storage_app: The running app.
        page: A fresh browser page.
    """
    assert hydration_storage_app.frontend_url is not None
    opens: list[str] = []
    page.on(
        "websocket", lambda ws: opens.append(ws.url) if "/_event" in ws.url else None
    )
    page.goto(hydration_storage_app.frontend_url)
    expect(page.locator("#hydrated")).to_have_text("true")

    page.evaluate("localStorage.setItem('hydrate-local', 'x'.repeat(1_100_000))")
    opens.clear()
    page.reload()
    # Each transport names the limit: the plain WebSocket from the close reason.
    expect(
        page.get_by_text(
            re.compile(
                r"server limit \(1000000 \w+\)\. Reduce browser storage data and reload"
            )
        )
    ).to_be_visible()
    page.wait_for_timeout(2000)
    assert len(opens) == 1, opens
    expect(page.locator("#hydrated")).to_have_text("false")

    page.evaluate("localStorage.removeItem('hydrate-local')")
    page.reload()
    expect(page.locator("#hydrated")).to_have_text("true")


def test_client_token_stays_out_of_socket_url(
    hydration_storage_app: AppHarness, page: Page
):
    """The event socket URL carries no client token, yet a reload keeps the token.

    The token rides in the connect's auth payload (the plain WebSocket's connect
    frame, or the Socket.IO CONNECT packet); a backend that did not read it
    there would give the reloaded tab a new token and fresh state.

    Args:
        hydration_storage_app: The running app.
        page: A fresh browser page.
    """
    assert hydration_storage_app.frontend_url is not None
    urls: list[str] = []
    page.on(
        "websocket", lambda ws: urls.append(ws.url) if "/_event" in ws.url else None
    )
    page.goto(hydration_storage_app.frontend_url)
    expect(page.locator("#hydrated")).to_have_text("true")
    # The cookie exchange settles the tab's token before the reload.
    page.wait_for_function(f"() => {SESSION_REFRESH_KEY_JS} !== undefined")
    token = page.evaluate(CLIENT_TOKEN_JS)

    page.reload()
    expect(page.locator("#hydrated")).to_have_text("true")

    assert page.evaluate(CLIENT_TOKEN_JS) == token
    frontend_host = urlsplit(hydration_storage_app.frontend_url).hostname
    api_port = urlsplit(get_config().api_url).port
    expected = f"ws://{frontend_host}:{api_port}/_event/"
    if get_config().transport != "websocket":
        expected += "?EIO=4&transport=websocket"
    assert len(urls) >= 2
    assert urls == [expected] * len(urls)
