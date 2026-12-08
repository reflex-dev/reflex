"""Probe app for the 0.12 bug-fix sweep: one page per area."""

import asyncio
import dataclasses
import datetime
import decimal
import enum
import gc
import time

import reflex as rx
from qa_pkg.handlers import PkgState

from .tdmod import TDState


class Color(enum.Enum):
    RED = "red"
    BLUE = "blue"


@dataclasses.dataclass
class Pt:
    x: int
    y: int


class DeltaState(rx.State):
    li: list[int] = [1, 2]
    di: dict[str, int] = {"a": 1}
    st: set[int] = {1}
    tu: tuple[int, ...] = (1,)
    nested: dict[str, list[int]] = {"k": [1]}
    dt: datetime.datetime = datetime.datetime(2020, 1, 1)
    dec: decimal.Decimal = decimal.Decimal("1.5")
    color: Color = Color.RED
    pt: Pt = Pt(1, 2)
    pts: list[Pt] = [Pt(0, 0)]
    opt: int | None = None
    flag: bool = False
    obj: dict[str, int] = {"z": 9}

    @rx.event
    def mutate(self):
        self.li.append(3)
        self.di["b"] = 2
        self.st.add(2)
        self.tu = (*self.tu, 2)
        self.nested["k"].append(2)
        self.dt = datetime.datetime(2021, 2, 3, 4, 5, 6)
        self.dec = decimal.Decimal("2.25")
        self.color = Color.BLUE
        self.pt = Pt(3, 4)
        self.pts.append(Pt(5, 6))
        self.opt = 7
        self.flag = True
        self.obj = {"z": 10}

    @rx.event
    def mutate2(self):
        del self.li[0]
        self.di.pop("a")
        self.st.discard(1)
        self.nested["k"][0] = 100
        self.nested["new"] = []
        self.pts[0] = Pt(9, 9)
        self.opt = None

    @rx.event
    def bad_assign(self):
        self.li = [1, "x"]  # type: ignore[list-item]

    @rx.var
    def summary(self) -> str:
        return f"{len(self.li)}-{len(self.di)}-{len(self.st)}-{len(self.tu)}"


class UnState(rx.State):
    d = {}
    t = ()

    @rx.event
    def assign(self):
        self.d = {"k": 1}
        self.t = (1, 2)


class SetState(rx.State):
    got: str = ""
    tags: set[str] = {"c", "d"}

    @rx.event
    def take(self, s: set[tuple[int, int]], fs: frozenset[str], tp: tuple[int, str]):
        self.got = (
            f"{type(s).__name__}:{sorted(s)}|{type(fs).__name__}:{sorted(fs)}|"
            f"{type(tp).__name__}:{tp}"
        )

    @rx.event
    def take_bad(self, s: set[int]):
        self.got = f"{type(s).__name__}:{s!r}"

    @rx.event
    def reorder(self):
        self.tags = {"d", "c"}

    @rx.event
    def other(self):
        self.tags = {"x"}


class RangeState(rx.State):
    step: int = 2

    @rx.event
    def set_step_to(self, v: int):
        self.step = v


class EmojiState(rx.State):
    s: str = "a😀b🎉"


class FState(rx.State):
    items: list[str] = ["a", "b", "c"]

    @classmethod
    def row(cls, item: rx.Var[str], index: rx.Var[int]):
        return rx.text(item, "-", index, class_name="frow")


class Renderer:
    def __init__(self, prefix: str):
        self.prefix = prefix

    def render(self, item, index):
        return rx.text(self.prefix, item, "-", index, class_name="irow")


def vars_page():
    return rx.vstack(
        rx.heading("vars", id="vars-heading"),
        rx.text(EmojiState.s.split().join("|"), id="split-default"),
        rx.text(EmojiState.s.split("").join("|"), id="split-empty"),
        rx.text(EmojiState.s.split("b").join("|"), id="split-b"),
        rx.text(EmojiState.s.length().to_string(), id="emoji-len"),
        rx.text(EmojiState.s.split().reverse().join(""), id="emoji-rev"),
        rx.text(rx.Var.range(0, 10, RangeState.step).to_string(), id="range-up"),
        rx.text(rx.Var.range(10, 0, RangeState.step).to_string(), id="range-down"),
        rx.text(rx.Var.range(RangeState.step).to_string(), id="range-stop"),
        rx.hstack(
            *[
                rx.button(f"step{v}", id=f"step{v}", on_click=RangeState.set_step_to(v))
                for v in (0, 3, -3, 1)
            ]
        ),
        rx.text(TDState.p["a"], id="td-pa"),
        rx.text(TDState.ps["a"], " ", TDState.ps["b"], id="td-ps"),
        rx.text(TDState.opt.to_string(), id="td-opt"),
        rx.button("td-assign", id="td-assign", on_click=TDState.assign),
        rx.text(UnState.d.to_string(), id="un-d"),
        rx.text(UnState.t.to_string(), id="un-t"),
        rx.button("un-assign", id="un-assign", on_click=UnState.assign),
        rx.text(SetState.got, id="set-got"),
        rx.button(
            "set-take",
            id="set-take",
            on_click=SetState.take(
                rx.Var("[[1,2],[3,4],[1,2]]"), rx.Var('["a","b","a"]'), rx.Var('[1,"z"]')
            ),
        ),
        rx.button("set-take-bad", id="set-take-bad", on_click=SetState.take_bad(rx.Var("[[1],[2]]"))),
        rx.text(
            rx.match(
                SetState.tags,
                ({"c", "d"}, "match-cd"),
                ({"x"}, "match-x"),
                "match-none",
            ),
            id="match-set",
        ),
        rx.button("reorder", id="reorder", on_click=SetState.reorder),
        rx.button("other", id="other", on_click=SetState.other),
        rx.text(DeltaState.flag, id="bool-child"),
        rx.text(DeltaState.obj, id="obj-child"),
        rx.el.img(
            src="data:image/gif;base64,R0lGODlhAQABAAAAACw=", fetch_priority="high", id="fp-img"
        ),
        rx.box(rx.foreach(FState.items, FState.row), id="foreach-cls"),
        rx.box(rx.foreach(FState.items, Renderer("P:").render), id="foreach-inst"),
        rx.text(DeltaState.li.to_string(), id="d-li"),
        rx.text(DeltaState.di.to_string(), id="d-di"),
        rx.text(DeltaState.st.to_string(), id="d-st"),
        rx.text(DeltaState.tu.to_string(), id="d-tu"),
        rx.text(DeltaState.nested.to_string(), id="d-nested"),
        rx.text(DeltaState.dt.to_string(), id="d-dt"),
        rx.text(DeltaState.dec.to_string(), id="d-dec"),
        rx.text(DeltaState.color.to_string(), id="d-color"),
        rx.text(DeltaState.pt.to_string(), id="d-pt"),
        rx.text(DeltaState.pts.to_string(), id="d-pts"),
        rx.text(DeltaState.opt.to_string(), id="d-opt"),
        rx.text(DeltaState.summary, id="d-summary"),
        rx.button("mutate", id="mutate", on_click=DeltaState.mutate),
        rx.button("mutate2", id="mutate2", on_click=DeltaState.mutate2),
        rx.button("bad-assign", id="bad-assign", on_click=DeltaState.bad_assign),
    )


shared = rx.client_state("initial", name="shared")
echoed = rx.client_state("", name="echoed")
condcs = rx.client_state(0, name="condcs")
key_mode = rx.client_state("cs-a", name="key_mode")


class EvState(rx.State):
    n: int = 0
    retrieved: str = ""
    flag: bool = False
    rows: list[str] = ["r1", "r2", "r3"]
    target_id: str = "row-r2"
    mode: str = "m1"
    keys: list[str] = []

    @rx.event
    def bump(self):
        self.n += 1

    @rx.event
    def toggle(self):
        self.flag = not self.flag

    @rx.event
    def script_set_shared(self):
        return rx.call_script(shared.global_set.call("from-script-global-set"))

    @rx.event
    def script_read_shared(self):
        return rx.call_script(shared.global_value, callback=EvState.got_value)

    @rx.event
    def got_value(self, value: str):
        self.retrieved = value

    @rx.event
    def push_echo(self):
        return echoed.push(shared.global_value.to(str) + "!")

    @rx.event
    def set_mode(self, m: str):
        self.mode = m

    @rx.event
    def record(self, key: str, mode: str, csmode: str):
        self.keys.append(f"{key}:{mode}:{csmode}")


def events_page():
    return rx.vstack(
        rx.heading("events", id="events-heading"),
        rx.window_event_listener(
            on_key_down=lambda key, mods: EvState.record(key, EvState.mode, key_mode.value)
        ),
        rx.text(EvState.n, id="ev-n"),
        rx.input(id="star-input", on_change=lambda *args: EvState.bump()),
        rx.input(id="kw-input", on_change=lambda value, **kwargs: EvState.bump()),
        rx.foreach(
            EvState.rows,
            lambda item: rx.hstack(
                rx.el.input(id=f"row-{item}", default_value=item),
                rx.button("clr", id=f"clr-{item}", on_click=rx.set_value(f"row-{item}", "")),
                rx.button("focus", id=f"focus-{item}", on_click=rx.set_focus(f"row-{item}")),
                rx.button("blur", id=f"blur-{item}", on_click=rx.event.blur_focus(f"row-{item}")),
            ),
        ),
        rx.button("focus-var", id="focus-var", on_click=rx.set_focus(EvState.target_id)),
        rx.text(shared.value, id="shared"),
        rx.text(echoed.value, id="echoed"),
        rx.text(EvState.retrieved, id="retrieved"),
        rx.button("script-set", id="script-set", on_click=EvState.script_set_shared),
        rx.button("script-read", id="script-read", on_click=EvState.script_read_shared),
        rx.button("push-echo", id="push-echo", on_click=EvState.push_echo),
        rx.text(condcs.value, id="condcs"),
        rx.text(EvState.flag, id="ev-flag"),
        rx.button("toggle", id="toggle", on_click=EvState.toggle),
        rx.button("cond-set", id="cond-set", on_click=rx.cond(EvState.flag, condcs.set(5), None)),
        rx.text(EvState.mode, id="mode"),
        rx.button("mode-m2", id="mode-m2", on_click=EvState.set_mode("m2")),
        rx.button("csmode-b", id="csmode-b", on_click=key_mode.set("cs-b")),
        rx.text(EvState.keys.to_string(), id="keys"),
    )


class MemoState(rx.State):
    show: bool = False
    items: list[str] = ["x", "y", "z"]
    mode: str = "a"
    log: list[str] = []

    @rx.event
    def mounted(self, what: str):
        self.log.append(what)

    @rx.event
    def toggle(self):
        self.show = not self.show

    @rx.event
    def set_mode(self, m: str):
        self.mode = m

    @rx.event
    def add_item(self):
        self.items.append("w")


@rx.memo
def lifecycle_memo(show: rx.Var[bool], items: rx.Var[list[str]], mode: rx.Var[str]) -> rx.Component:
    return rx.vstack(
        rx.cond(
            show,
            rx.box(
                "shown",
                id="cond-box",
                on_mount=MemoState.mounted("cond-mount"),
                on_unmount=MemoState.mounted("cond-unmount"),
            ),
        ),
        rx.foreach(items, lambda it: rx.box(it, on_mount=MemoState.mounted("item-" + it))),
        rx.match(
            mode,
            ("a", rx.box("A", on_mount=MemoState.mounted("match-a"))),
            ("b", rx.box("B", on_mount=MemoState.mounted("match-b"))),
            rx.box("other"),
        ),
    )


def memo_page():
    return rx.vstack(
        rx.heading("memo", id="memo-heading"),
        lifecycle_memo(show=MemoState.show, items=MemoState.items, mode=MemoState.mode),
        rx.text(MemoState.log.to_string(), id="memo-log"),
        rx.button("toggle", id="memo-toggle", on_click=MemoState.toggle),
        rx.button("mode-b", id="memo-mode-b", on_click=MemoState.set_mode("b")),
        rx.button("add", id="memo-add", on_click=MemoState.add_item),
    )


class GridState(rx.State):
    cols: list[dict] = [
        {"title": "name", "type": "str"},
        {"title": "num", "type": "int"},
        {"title": "weird", "type": "mystery"},
    ]
    data: list[list] = [["alpha", 1, "fallback-1"], ["beta", 2, "fallback-2"]]
    deleted: str = ""

    edits: list[str] = []

    @rx.event
    def on_del(self, selection: dict):
        self.deleted = str(selection)[:300]

    @rx.event
    def on_edit(self, pos: tuple[int, int], cell: dict):
        col, row = pos
        self.edits.append(f"{col},{row}={cell.get('data')!r}")
        self.data[row][col] = cell.get("data")


def grid_page():
    return rx.vstack(
        rx.heading("grid", id="grid-heading"),
        rx.data_editor(
            columns=GridState.cols,
            data=GridState.data,
            on_delete=GridState.on_del,
            on_cell_edited=GridState.on_edit,
            width="500px",
            height="200px",
            id="grid",
        ),
        rx.text(GridState.deleted, id="grid-deleted"),
        rx.text(GridState.edits.to_string(), id="grid-edits"),
    )


_GC_JUNK: list = []


class BlockState(rx.State):
    msg: str = ""

    @rx.event
    def slow_app(self):
        time.sleep(0.5)
        self.msg = "slow_app done"

    @rx.event
    def import_slow(self):
        from . import slowmod

        self.msg = slowmod.VALUE

    @rx.event
    def gc_heavy(self):
        if not _GC_JUNK:
            _GC_JUNK.extend([[i] for i in range(3_000_000)])
        t0 = time.perf_counter()
        gc.collect()
        self.msg = f"gc took {time.perf_counter() - t0:.3f}s"

    @rx.event
    def gc_plus_sleep(self):
        t0 = time.perf_counter()
        gc.collect()
        g = time.perf_counter() - t0
        time.sleep(0.15)
        self.msg = f"gc {g:.3f}s + sleep 0.15s"


def block_page():
    return rx.vstack(
        rx.heading("block", id="block-heading"),
        rx.text(BlockState.msg, id="block-msg"),
        rx.text(PkgState.pkg_calls, id="pkg-calls"),
        rx.button("slow-app", id="slow-app", on_click=BlockState.slow_app),
        rx.button("import-slow", id="import-slow", on_click=BlockState.import_slow),
        rx.button("pkg", id="pkg", on_click=PkgState.pkg_block),
        rx.button("gc", id="gc", on_click=BlockState.gc_heavy),
        rx.button("gc-sleep", id="gc-sleep", on_click=BlockState.gc_plus_sleep),
    )


class QState(rx.State):
    ticks: int = 0
    poked: int = 0
    n: int = 0
    armed: bool = False

    @rx.event
    def arm(self):
        self.armed = True

    @rx.event
    def maybe_backlog(self):
        if not self.armed:
            return None
        self.armed = False
        return [QState.tick for _ in range(1500)]

    @rx.event
    async def tick(self):
        await asyncio.sleep(0.02)
        self.ticks += 1

    @rx.event
    def bump(self):
        self.n += 1


def queue_page():
    return rx.vstack(
        rx.heading("queue", id="queue-heading"),
        rx.text(QState.ticks, id="q-ticks"),
        rx.text(QState.n, id="q-n"),
        rx.text(QState.poked, id="q-poked"),
        rx.text(QState.armed, id="q-armed"),
        rx.button("arm", id="q-arm", on_click=QState.arm),
        rx.button("bump", id="q-bump", on_click=QState.bump),
    )


def index():
    return rx.vstack(
        rx.heading("sweep1", id="index-heading"),
        *[rx.link(p, href=f"/{p}") for p in ("vars", "events", "memo", "grid", "block", "queue")],
    )


import os  # noqa: E402

try:
    from reflex_base.session import SessionToken  # noqa: E402

    _SYS = {"session_token": SessionToken.SYSTEM}
except ImportError:  # reflex 0.11.0 has no sessions
    _SYS = {}
from starlette.applications import Starlette  # noqa: E402
from starlette.requests import Request  # noqa: E402
from starlette.responses import JSONResponse  # noqa: E402
from starlette.routing import Route  # noqa: E402


async def qa_poke(request: Request):
    token = request.query_params["token"]
    async with app.modify_state(
        rx.BaseStateToken(ident=token, cls=QState), **_SYS
    ) as root:
        st = await root.get_state(QState)
        st.poked += 1
        val = st.poked
    return JSONResponse({"pid": os.getpid(), "poked": val})


async def qa_info(request: Request):
    sm = app.state_manager
    return JSONResponse({
        "pid": os.getpid(),
        "freeze_count": gc.get_freeze_count(),
        "sm": type(sm).__name__,
        "cached_locks": len(getattr(sm, "_cached_states_locks", {}) or {}),
        "leases": len(getattr(sm, "_local_leases", {}) or {}),
    })


qa_api = Starlette(routes=[Route("/qa/poke", qa_poke), Route("/qa/info", qa_info)])
app = rx.App(api_transformer=qa_api)
app.add_page(index)
app.add_page(vars_page, route="/vars")
app.add_page(events_page, route="/events")
app.add_page(memo_page, route="/memo")
app.add_page(grid_page, route="/grid")
app.add_page(block_page, route="/block")
app.add_page(queue_page, route="/queue", on_load=QState.maybe_backlog)
