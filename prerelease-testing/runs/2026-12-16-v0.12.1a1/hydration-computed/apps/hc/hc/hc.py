"""#8011 probe: frontend computed vars that raise during hydration."""

import os
import time

import reflex as rx

assert f"/envs/{os.environ.get('EXPECT_VENV', 'new')}/" in rx.__file__, rx.__file__

# Names of vars that currently raise. Module-level (like an external auth backend),
# so flipping it does not mark any computed var dirty.
BROKEN: set[str] = set(filter(None, os.environ.get("HC_BROKEN", "").split(",")))
HANDLER_CALLS: list[str] = []


def handler(exception: Exception) -> rx.event.EventSpec:
    exc = exception
    HANDLER_CALLS.append(f"{type(exc).__name__}: {exc}")
    print(f"HCHANDLER #{len(HANDLER_CALLS)} {type(exc).__name__}: {exc}", flush=True)
    return rx.toast.error(
        f"handled #{len(HANDLER_CALLS)} {type(exc).__name__}: {exc}",
        id=f"hc-toast-{len(HANDLER_CALLS)}",
    )


BROKEN_FILE = os.environ.get("HC_BROKEN_FILE")


def _load():
    if BROKEN_FILE:
        BROKEN.clear()
        if os.path.exists(BROKEN_FILE):
            BROKEN.update(filter(None, open(BROKEN_FILE).read().split(",")))


def _save():
    if BROKEN_FILE:
        with open(BROKEN_FILE, "w") as f:
            f.write(",".join(sorted(BROKEN)))


def _check(name: str):
    _load()
    if name in BROKEN:
        raise KeyError(f"{name}-broken")


class Trace(rx.State):
    """Order of on_load / hydration observations."""

    log: list[str] = []

    @rx.event
    def add(self, item: str):
        self.log.append(item)

    @rx.event
    def clear(self):
        self.log = []


class Auth(rx.State):
    user: str = "alice"
    _data: dict[str, str] = {"user": "alice"}
    loads_a: int = 0

    @rx.var
    def profile(self) -> str:
        _check("sync")
        return f"profile:{self.user}"

    @rx.var
    def greeting(self) -> str:
        # dependent var reading a (possibly) raising var
        return f"hi {self.profile}"

    @rx.var
    async def aprofile(self) -> str:
        _check("async")
        return f"aprofile:{self.user}"

    @rx.var(cache=False)
    def unc(self) -> str:
        _check("unc")
        return f"unc:{self.user}"

    @rx.var
    def hyd(self) -> str:
        if self.is_hydrated:
            _check("hyd")
        return f"hyd:{self.is_hydrated}"

    @rx.var
    def issue_style(self) -> str:
        # the #8002 shape: KeyError on a backend dict after "logout"
        return self._data["user"]

    @rx.event
    async def on_load_a(self):
        self.loads_a += 1
        tr = await self.get_state(Trace)
        tr.log.append(f"on_load_a#{self.loads_a} hydrated={self.is_hydrated}")

    @rx.event
    def logout(self):
        # backend var change: marks issue_style dirty -> recompute in this event
        self._data = {}

    @rx.event
    def login(self):
        self._data = {"user": self.user}

    @rx.event
    def rename(self, name: str):
        self.user = name


class Other(rx.State):
    loads_b: int = 0

    @rx.var
    def other_cv(self) -> str:
        _check("other")
        return f"other:{self.loads_b}"

    @rx.event
    async def on_load_b(self):
        self.loads_b += 1
        tr = await self.get_state(Trace)
        tr.log.append(f"on_load_b#{self.loads_b}")

    @rx.event
    async def on_load_b2(self):
        tr = await self.get_state(Trace)
        tr.log.append(f"on_load_b2#{self.loads_b}")


class Item(rx.State):
    @rx.var
    def item_name(self) -> str:
        if self.iid == "bad":
            raise ValueError("bad item id")
        return f"item:{self.iid}"

    @rx.event
    async def on_load_item(self):
        tr = await self.get_state(Trace)
        tr.log.append(f"on_load_item:{self.iid}")


class Ctl(rx.State):
    broken: str = ""
    handler_calls: int = 0

    @rx.event
    def toggle(self, name: str):
        _load()
        if name in BROKEN:
            BROKEN.discard(name)
        else:
            BROKEN.add(name)
        _save()
        self.broken = ",".join(sorted(BROKEN))
        self.handler_calls = len(HANDLER_CALLS)

    @rx.event
    def refresh(self):
        _load()
        self.broken = ",".join(sorted(BROKEN))
        self.handler_calls = len(HANDLER_CALLS)


def nav():
    return rx.hstack(
        rx.link("a", href="/", id="nav-a"),
        rx.link("b", href="/b", id="nav-b"),
        rx.link("item1", href="/item/1", id="nav-item1"),
        rx.link("itembad", href="/item/bad", id="nav-itembad"),
        rx.link("ctl", href="/ctl", id="nav-ctl"),
        rx.text(rx.State.is_hydrated.to_string(), id="hydrated"),
        rx.text(Trace.log.join(" | "), id="trace"),
    )


def index():
    return rx.vstack(
        nav(),
        rx.text(Auth.profile, id="profile"),
        rx.text(Auth.greeting, id="greeting"),
        rx.text(Auth.aprofile, id="aprofile"),
        rx.text(Auth.hyd, id="hyd"),
        rx.text(Auth.issue_style, id="issue_style"),
        rx.text(Auth.loads_a, id="loads_a"),
        rx.button("logout", on_click=Auth.logout, id="logout"),
        rx.button("login", on_click=Auth.login, id="login"),
        rx.button("rename bob", on_click=Auth.rename("bob"), id="rename"),
    )


def unc_page():
    return rx.vstack(nav(), rx.text(Auth.unc, id="unc"))


def page_b():
    return rx.vstack(nav(), rx.text(Other.loads_b, id="loads_b"))


def page_other():
    return rx.vstack(nav(), rx.text(Other.other_cv, id="other_cv"))


def item():
    return rx.vstack(nav(), rx.text(Item.item_name, id="item_name"))


def ctl():
    return rx.vstack(
        nav(),
        *[
            rx.button(f"toggle {n}", on_click=Ctl.toggle(n), id=f"t-{n}")
            for n in ("sync", "async", "unc", "hyd", "other")
        ],
        rx.button("refresh", on_click=Ctl.refresh, id="refresh"),
        rx.button("clear trace", on_click=Trace.clear, id="clear"),
        rx.text(Ctl.broken, id="broken"),
        rx.text(Ctl.handler_calls, id="handler_calls"),
    )


if os.environ.get("HC_DEFAULT_HANDLER"):
    _orig = rx.app.default_backend_exception_handler

    def handler(exception: Exception) -> rx.event.EventSpec:  # noqa: F811
        print(f"HCHANDLER #{len(HANDLER_CALLS) + 1} {type(exception).__name__}: {exception}", flush=True)
        HANDLER_CALLS.append(repr(exception))
        return _orig(exception)


if os.environ.get("HC_REDIRECT"):

    def handler(exception: Exception) -> rx.event.EventSpec:  # noqa: F811
        HANDLER_CALLS.append(repr(exception))
        print(f"HCHANDLER #{len(HANDLER_CALLS)} {type(exception).__name__}: {exception}", flush=True)
        return rx.redirect("/b")


app = rx.App(backend_exception_handler=handler)
app.add_page(index, route="/", on_load=Auth.on_load_a)
app.add_page(page_b, route="/b", on_load=[Other.on_load_b, Other.on_load_b2])
app.add_page(unc_page, route="/unc")
app.add_page(page_other, route="/other")
app.add_page(item, route="/item/[iid]", on_load=Item.on_load_item)
app.add_page(ctl, route="/ctl")
