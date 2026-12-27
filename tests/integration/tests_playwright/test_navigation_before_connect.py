"""Regressions for navigation while the initial websocket is connecting."""

from collections.abc import Generator

import pytest
from playwright.sync_api import Page, WebSocketRoute, expect

from reflex.testing import AppHarness

# Keeps the event socket CONNECTING, as the page sees it, until released. Its
# first message is the Engine.IO handshake, which comes after the open event.
# With window.__passHandshake set, both get through and the page sends its
# CONNECT packet: what is held then starts with the acknowledgement.
# page.route_web_socket can only connect a held socket from the test, too late
# to land between a navigation and its render.
HOLD_EVENT_SOCKETS = """
(() => {
  const NativeWebSocket = window.WebSocket;
  let releases = [];
  let heldMessages = 0;
  window.__heldEventMessages = () => heldMessages;
  window.__releaseEventSockets = () => {
    const released = releases;
    releases = null;
    released.forEach((release) => release());
    return released.length;
  };
  window.WebSocket = class extends NativeWebSocket {
    constructor(url, protocols) {
      super(url, protocols);
      if (releases === null || !String(url).includes("/_event")) {
        return;
      }
      let holding = true;
      let passing = window.__passHandshake === true;
      const queued = [];
      const hold = (event) => {
        if (passing) {
          passing = event.type !== "message";
        } else if (holding) {
          event.stopImmediatePropagation();
          queued.push(event);
          if (event.type === "message") {
            heldMessages++;
          }
        }
      };
      this.addEventListener("open", hold);
      this.addEventListener("message", hold);
      Object.defineProperty(this, "readyState", {
        get: () =>
          holding && !window.__passHandshake
            ? NativeWebSocket.CONNECTING
            : Reflect.get(NativeWebSocket.prototype, "readyState", this),
      });
      releases.push(() => {
        holding = false;
        for (const event of queued) {
          this.dispatchEvent(
            event.type === "open"
              ? new Event("open")
              : new MessageEvent("message", { data: event.data, origin: event.origin }),
          );
        }
      });
    }
  };
})();
"""


def NavigationBeforeConnectApp():
    """App whose first route redirects if its stale on_load runs."""
    import reflex as rx

    class NavigationState(rx.State):
        loads: list[str] = []
        left_slow: bool = False

        @rx.event
        def slow_load(self):
            self.loads.append("slow")
            return rx.redirect("/hijack")

        @rx.event
        def other_load(self):
            self.loads.append("other")

        @rx.event
        def post_load(self):
            self.loads.append(f"post {self.pid}")  # pyright: ignore[reportAttributeAccessIssue]

        @rx.event
        def leave_slow(self):
            self.left_slow = True

        @rx.event
        def done(self):
            self.loads.append("done")

    app = rx.App()

    def page_content(**props):
        return rx.vstack(
            rx.vstack(
                rx.foreach(NavigationState.loads, lambda item: rx.text(item)),
                id="loads",
            ),
            rx.text(rx.State.router.url.path, id="backend-path"),
            rx.text(rx.cond(NavigationState.left_slow, "yes", "no"), id="left-slow"),
            rx.link("Other", href="/other", id="other-link"),
            rx.link("Post 1", href="/post/1"),
            rx.link("Post 2", href="/post/2"),
            rx.button("Clear storage", on_click=rx.clear_local_storage(), id="clear"),
            rx.button("Done", on_click=NavigationState.done),
            **props,
        )

    app.add_page(
        page_content(on_unmount=NavigationState.leave_slow),
        route="/slow",
        on_load=NavigationState.slow_load,
    )
    app.add_page(
        page_content(id="other-page"),
        route="/other",
        on_load=NavigationState.other_load,
    )
    app.add_page(page_content, route="/post/[pid]", on_load=NavigationState.post_load)
    app.add_page(page_content, route="/hijack")


# React Router pushes the URL (replaces it for a link to the current page) and
# takes the new location in one synchronous block; React renders the route in a
# transition after that. A socket event is a task, so the earliest it can land
# is a microtask queued by the push.
RUN_AFTER_PUSH = """
(() => {
  for (const method of ["pushState", "replaceState"]) {
    const update = history[method].bind(history);
    history[method] = (...args) => {
      update(...args);
      const run = window.__afterPush;
      if (run) {
        window.__afterPush = undefined;
        queueMicrotask(run);
      }
    };
  }
})();
"""

# A function, as evaluate would call one that the script merely returns.
RELEASE_AFTER_NEXT_PUSH = """
(holdRender) => {
  window.__afterPush = () => {
    if (holdRender) {
      window.__holdRender();
    }
    window.__released = window.__releaseEventSockets();
  };
}
"""

# React's scheduler runs a transition from a MessageChannel, and state updates
# without it: holding its messages lets the backend answer before the commit.
HOLD_RENDER = """
(() => {
  const post = MessagePort.prototype.postMessage;
  const held = [];
  window.__holdRender = () => {
    MessagePort.prototype.postMessage = function (...args) {
      held.push(() => post.apply(this, args));
    };
  };
  window.__resumeRender = () => {
    MessagePort.prototype.postMessage = post;
    held.splice(0).forEach((resume) => resume());
  };
})();
"""


@pytest.fixture(scope="module")
def navigation_before_connect_app(
    app_harness_env: type[AppHarness],
    tmp_path_factory: pytest.TempPathFactory,
) -> Generator[AppHarness, None, None]:
    """Start the app in dev or production mode.

    Yields:
        The running app harness.
    """
    with app_harness_env.create(
        root=tmp_path_factory.mktemp("navigation_before_connect"),
        app_name=f"navigationbeforeconnect_{app_harness_env.__name__.lower()}",
        app_source=NavigationBeforeConnectApp,
    ) as harness:
        yield harness


def test_navigation_before_socket_connect_uses_current_route(
    navigation_before_connect_app: AppHarness, page: Page
):
    """A delayed connect must not run the old page's on_load or redirect."""
    assert navigation_before_connect_app.frontend_url is not None
    frontend_url = navigation_before_connect_app.frontend_url.rstrip("/")
    sockets: list[WebSocketRoute] = []
    page_errors: list[str] = []
    page.on("pageerror", lambda error: page_errors.append(str(error)))

    def hold_socket(socket: WebSocketRoute) -> None:
        sockets.append(socket)

    page.route_web_socket("**/_event/**", hold_socket)

    page.goto(f"{frontend_url}/slow")
    expect(page.get_by_role("link", name="Other")).to_be_visible()
    # A tab without a session cookie opens its socket after the page mounts.
    # A routed socket fires no page event, so poll for the route handler.
    for _ in range(600):
        if sockets:
            break
        page.wait_for_timeout(100)
    assert len(sockets) == 1, page_errors

    page.get_by_role("link", name="Other").click()
    expect(page).to_have_url(f"{frontend_url}/other")

    sockets[0].connect_to_server()

    expect(page.locator("body")).to_contain_text("other")
    expect(page.get_by_text("other", exact=True)).to_have_count(1)
    expect(page).to_have_url(f"{frontend_url}/other")
    expect(page.locator("body")).not_to_contain_text("slow")


@pytest.mark.parametrize("answered_first", [False, True])
@pytest.mark.parametrize(
    ("start", "link", "target", "loaded"),
    [
        ("/slow", "Other", "/other", "other"),
        ("/post/1", "Post 2", "/post/2", "post 2"),
        ("/post/1", "Post 1", "/post/1", "post 1"),
    ],
)
def test_socket_opening_before_navigation_renders_loads_new_route(
    navigation_before_connect_app: AppHarness,
    page: Page,
    start: str,
    link: str,
    target: str,
    loaded: str,
    answered_first: bool,
):
    """A socket that opens before React renders a navigation loads its route once."""
    assert navigation_before_connect_app.frontend_url is not None
    frontend_url = navigation_before_connect_app.frontend_url.rstrip("/")
    page.add_init_script(HOLD_EVENT_SOCKETS)
    page.add_init_script(RUN_AFTER_PUSH)
    page.add_init_script(HOLD_RENDER)

    page.goto(f"{frontend_url}{start}")
    expect(page.get_by_role("link", name=link)).to_be_visible()
    # A tab without a session cookie opens its socket after the page mounts.
    # Once the handshake is held, the release sends the CONNECT packet at once.
    page.wait_for_function("window.__heldEventMessages() > 0", timeout=60000)
    page.evaluate(RELEASE_AFTER_NEXT_PUSH, answered_first)
    page.get_by_role("link", name=link).click()
    page.wait_for_function("window.__released !== undefined")
    assert page.evaluate("window.__released") == 1

    loads = page.locator("#loads > p")
    expect(loads).to_have_text([loaded])
    if answered_first:
        # Shown by the old page: the new one has yet to render.
        page.evaluate("window.__resumeRender()")
    if start == "/slow":
        # The unmount event carries /slow, and runs after the new page's hydrate.
        expect(page.locator("#left-slow")).to_have_text("yes")
    expect(page.locator("#backend-path")).to_have_text(target)
    # A client's events run in order, so a second on_load would come first.
    page.get_by_role("button", name="Done").click()
    expect(loads).to_have_text([loaded, "done"])
    expect(page).to_have_url(f"{frontend_url}{target}")


def test_on_load_queued_before_connect_runs_once_during_next_navigation(
    navigation_before_connect_app: AppHarness, page: Page
):
    """A queued on_load sent while the next page renders is not repeated for it."""
    assert navigation_before_connect_app.frontend_url is not None
    frontend_url = navigation_before_connect_app.frontend_url.rstrip("/")
    page.add_init_script("window.__passHandshake = true")
    page.add_init_script(HOLD_EVENT_SOCKETS)
    page.add_init_script(RUN_AFTER_PUSH)

    page.goto(f"{frontend_url}/post/1")
    # The CONNECT packet hydrated /post/1, and its acknowledgement is held.
    page.wait_for_function("window.__heldEventMessages() > 0", timeout=60000)
    page.get_by_role("link", name="Other").click()
    expect(page.locator("#other-page")).to_be_visible()
    page.evaluate(RELEASE_AFTER_NEXT_PUSH, False)
    page.get_by_role("link", name="Post 2").click()
    page.wait_for_function("window.__released !== undefined")
    assert page.evaluate("window.__released") == 1

    loads = page.locator("#loads > p")
    expect(loads).to_have_text(["post 1", "post 2"])
    page.get_by_role("button", name="Done").click()
    expect(loads).to_have_text(["post 1", "post 2", "done"])
    expect(page.locator("#backend-path")).to_have_text("/post/2")


def test_clearing_storage_before_navigation_renders_loads_new_route(
    navigation_before_connect_app: AppHarness, page: Page
):
    """A storage clear during a navigation rehydrates the new page, once."""
    assert navigation_before_connect_app.frontend_url is not None
    frontend_url = navigation_before_connect_app.frontend_url.rstrip("/")
    page.add_init_script(RUN_AFTER_PUSH)

    page.goto(f"{frontend_url}/post/1")
    loads = page.locator("#loads > p")
    expect(loads).to_have_text(["post 1"])
    page.evaluate(
        "() => { window.__afterPush = () => document.getElementById('clear').click(); }"
    )
    page.get_by_role("link", name="Other").click()

    expect(page.locator("#backend-path")).to_have_text("/other")
    expect(loads).to_have_text(["post 1", "other"])
    page.get_by_role("button", name="Done").click()
    expect(loads).to_have_text(["post 1", "other", "done"])
