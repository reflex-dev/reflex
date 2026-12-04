"""bgstate cluster app: background-task state model (#7313), in-place ops (#7713), awaiting handlers (#7907/#7964),
mixins (#7381), SharedState/ComponentState bg, #7769 raise, and the #7583 stale-UI page (/render)."""

import asyncio
import dataclasses
import os

import reflex as rx

EXPECT = os.environ.get("EXPECT_VENV")
if EXPECT:
    assert f"/envs/{EXPECT}/" in rx.__file__, rx.__file__


@dataclasses.dataclass
class Item:
    name: str = ""
    n: int = 0


def _exc(e: BaseException) -> str:
    return f"{type(e).__name__}: {str(e)[:220]}"


class Other(rx.State):
    value: int = 0


class BgState(rx.State):
    progress: int = 0
    progress2: int = 0
    counter: int = 0
    items: list[str] = []
    data: dict[str, int] = {}
    obj: Item = Item()
    log: list[str] = []

    async def _rec(self, *msgs: str):
        async with self:
            self.log.extend(msgs)

    @rx.event
    def clear_log(self):
        self.log = []

    @rx.event
    def fg_inc(self):
        self.counter += 1

    @rx.event
    def fg_raise(self):
        raise ValueError("fg boom")

    @rx.event(background=True)
    async def progress_loop(self):
        for _ in range(5):
            async with self:
                self.progress += 1
            await asyncio.sleep(0.2)

    @rx.event(background=True)
    async def long_task(self):
        for i in range(24):
            async with self:
                self.progress2 += 1
            await asyncio.sleep(0.25)
        print(f"QA long_task finished progress2={self.progress2}", flush=True)

    @rx.event(background=True)
    async def probe_outside(self):
        out = [f"read counter outside: {self.counter}"]

        def attempt(label, fn):
            try:
                fn()
                out.append(f"{label}: NO ERROR")
            except Exception as e:  # noqa: BLE001
                out.append(f"{label}: {_exc(e)}")

        def setc():
            self.counter = 1

        def iaddc():
            self.counter += 1

        def iadd_items():
            self.items += ["y"]

        def alias_iadd():
            alias = self.items
            alias += ["z"]

        def setobj():
            self.obj.name = "x"

        def setdata():
            self.data["k"] = 1

        attempt("assign counter", setc)
        attempt("counter += 1", iaddc)
        attempt("items.append", lambda: self.items.append("x"))
        attempt("data[k]=1", setdata)
        attempt("data.update", lambda: self.data.update({"u": 1}))
        attempt("obj.name=", setobj)
        attempt("items += [y]", iadd_items)
        attempt("alias += [z]", alias_iadd)
        attempt("self.fg_inc()", lambda: self.fg_inc())
        try:
            other = await self.get_state(Other)
            out.append(f"get_state(Other) outside ok value={other.value} type={type(other).__name__}")

            def setother():
                other.value = 5

            attempt("other.value = 5 outside", setother)
        except Exception as e:  # noqa: BLE001
            out.append(f"get_state(Other) outside: {_exc(e)}")
        async with self:
            out.append(f"after: counter={self.counter} items={list(self.items)} data={dict(self.data)} obj={self.obj}")
            self.log.extend(out)

    @rx.event(background=True)
    async def uncaught_write(self):
        self.counter = 42  # outside async with: should raise ImmutableStateError, uncaught

    @rx.event(background=True)
    async def uncaught_append(self):
        self.items.append("leak")

    @rx.event(background=True)
    async def get_state_flow(self):
        out = []
        other = await self.get_state(Other)
        v0 = other.value
        try:
            async with self:
                other.value += 10  # doc: entering self makes earlier get_state results writable
                out.append(f"pre-fetched other += 10 inside self: ok -> {other.value}")
        except Exception as e:  # noqa: BLE001
            out.append(f"pre-fetched other += 10 inside self: {_exc(e)}")
        try:
            async with self:
                o2 = await self.get_state(Other)
                o2.value += 100
                out.append(f"get_state inside + write: ok -> {o2.value} same_obj={o2 is other}")
        except Exception as e:  # noqa: BLE001
            out.append(f"get_state inside + write: {_exc(e)}")
        try:
            async with other:
                other.value += 1000
                out.append(f"async with other (no self): ok -> {other.value}")
        except Exception as e:  # noqa: BLE001
            out.append(f"async with other: {_exc(e)}")
        try:
            tok = self.router.session.client_token
            s = await rx.get_state(tok, Other)
            out.append(f"rx.get_state(token, Other) type={type(s).__name__} value={s.value}")
            try:
                s.value = -1
                out.append("rx.get_state result write outside: NO ERROR")
            except Exception as e:  # noqa: BLE001
                out.append(f"rx.get_state result write outside: {_exc(e)}")
            async with s:
                s.value += 1
                out.append(f"async with rx.get_state result: ok -> {s.value}")
        except Exception as e:  # noqa: BLE001
            out.append(f"rx.get_state: {_exc(e)}")
        try:
            async with self:
                async with self:
                    self.counter += 1
                out.append("nested async with self: ok")
        except Exception as e:  # noqa: BLE001
            out.append(f"nested async with self: {_exc(e)}")
        async with self:
            o = await self.get_state(Other)
            out.append(f"Other.value {v0} -> {o.value}")
            self.log.extend(out)

    peer_token: str = ""

    @rx.event
    def set_peer(self, v: str):
        self.peer_token = v

    @rx.event(background=True)
    async def verify_hint(self):
        """VERIFIER: does following the ImmutableStateError hint (`async with self`) actually work?"""
        out = []
        tok = self.router.session.client_token
        s = await rx.get_state(tok, Other)
        try:
            o = await self.get_state(Other)
        except Exception as e:  # noqa: BLE001
            o = None
            out.append(f"V0 self.get_state outside: {_exc(e)}")
        out.append(f"V0 same token: rx.get_state is self.get_state -> {s is o} type(s)={type(s).__name__}")
        try:
            s.value = -1
            out.append("VA rx.get_state(own token) write outside: NO ERROR")
        except Exception as e:  # noqa: BLE001
            out.append(f"VA rx.get_state(own token) write outside: {_exc(e)}")
        try:
            async with self:
                s.value += 1
                out.append(f"VA hint `async with self` then write rx.get_state(own token) result: ok -> {s.value}")
        except Exception as e:  # noqa: BLE001
            out.append(f"VA hint `async with self` then write rx.get_state(own token) result: {_exc(e)}")
        try:
            async with s:
                s.value += 1
                out.append(f"VA `async with s`: ok -> {s.value}")
        except Exception as e:  # noqa: BLE001
            out.append(f"VA `async with s`: {_exc(e)}")
        try:
            o.value = -2
            out.append("VB self.get_state write outside: NO ERROR")
        except Exception as e:  # noqa: BLE001
            out.append(f"VB self.get_state write outside: {_exc(e)}")
        try:
            async with self:
                o.value += 1
                out.append(f"VB hint `async with self` then write self.get_state result: ok -> {o.value}")
        except Exception as e:  # noqa: BLE001
            out.append(f"VB hint `async with self` then write self.get_state result: {_exc(e)}")
        for label, ftok in (("peer tab token", self.peer_token), ("fabricated token", "verify-foreign-token")):
            if not ftok:
                out.append(f"VC {label}: skipped (empty)")
                continue
            try:
                s2 = await rx.get_state(ftok, Other)
            except Exception as e:  # noqa: BLE001
                out.append(f"VC {label} rx.get_state: {_exc(e)}")
                continue
            try:
                s2.value = 5
                out.append(f"VC {label} write outside: NO ERROR")
            except Exception as e:  # noqa: BLE001
                out.append(f"VC {label} write outside: {_exc(e)}")
            try:
                async with self:
                    s2.value = 5
                    out.append(f"VC {label} hint `async with self` then write: ok -> {s2.value}")
            except Exception as e:  # noqa: BLE001
                out.append(f"VC {label} hint `async with self` then write: {_exc(e)}")
            try:
                async with s2:
                    s2.value = 6
                    out.append(f"VC {label} `async with s2`: ok -> {s2.value}")
            except Exception as e:  # noqa: BLE001
                out.append(f"VC {label} `async with s2`: {_exc(e)}")
        try:
            self.counter = 99
            out.append("VD self write outside: NO ERROR")
        except Exception as e:  # noqa: BLE001
            out.append(f"VD self write outside: {_exc(e)}")
        async with self:
            self.log.extend(out)

    @rx.event(background=True)
    async def await_fg(self):
        out = []
        c0 = self.counter
        try:
            r = await BgState.fg_inc()
            out.append(f"await BgState.fg_inc() outside: ok r={r!r}")
        except Exception as e:  # noqa: BLE001
            out.append(f"await fg outside: {_exc(e)}")
        try:
            async with self:
                r = await BgState.fg_inc()
                out.append(f"await BgState.fg_inc() inside: ok r={r!r} counter={self.counter}")
        except Exception as e:  # noqa: BLE001
            out.append(f"await fg inside: {_exc(e)}")
        try:
            await BgState.fg_raise()
            out.append("await fg_raise: NO ERROR")
        except ValueError as e:
            out.append(f"await fg_raise: caught ValueError({e})")
        except Exception as e:  # noqa: BLE001
            out.append(f"await fg_raise: other {_exc(e)}")
        try:
            async with self:
                await BgState.progress_loop()
            out.append("await bg handler inside async with: NO ERROR")
        except Exception as e:  # noqa: BLE001
            out.append(f"await bg handler inside async with: {_exc(e)}")
        try:
            async with self:
                self.fg_inc()
                out.append(f"self.fg_inc() inside: ok counter={self.counter}")
        except Exception as e:  # noqa: BLE001
            out.append(f"self.fg_inc() inside: {_exc(e)}")
        async with self:
            out.append(f"counter {c0} -> {self.counter}")
            self.log.extend(out)

    @rx.event(background=True)
    async def yield_events(self):
        yield rx.toast("toast from bg")
        yield BgState.fg_inc
        async with self:
            self.log.append("yield_events done")
        yield

    @rx.event(background=True)
    async def bump_bg(self):
        for _ in range(20):
            async with self:
                self.counter += 1
            await asyncio.sleep(0.01)

    @rx.event
    def spawn_many(self):
        return [BgState.bump_bg for _ in range(5)]

    @rx.event
    def reset_counter(self):
        self.counter = 0


class InplaceState(rx.State):
    n: int = 3
    tags: set[str] = {"a"}
    items: list[str] = ["a"]
    nested: dict[str, list[int]] = {"l": [1]}
    bits: int = 5
    text: str = "x"
    bg_items: list[str] = []

    @rx.event
    def run_fg(self):
        self.n += 5  # 8
        self.n *= 2  # 16
        self.n -= 1  # 15
        self.tags |= {"b", "c"}  # a,b,c
        self.tags &= {"a", "b"}  # a,b
        self.tags -= {"a"}  # b
        self.tags ^= {"z"}  # b,z
        items = self.items
        items += ["b"]  # alias
        self.nested["l"] += [2]
        self.bits ^= 3  # 6
        self.text *= 3  # xxx

    @rx.event
    def alias_only(self):
        items = self.items
        items += ["alias"]

    @rx.event(background=True)
    async def run_bg(self):
        async with self:
            alias = self.bg_items
            alias += ["bg1"]
            self.bg_items += ["bg2"]
        try:
            self.bg_items += ["outside"]
            res = "NO ERROR"
        except Exception as e:  # noqa: BLE001
            res = _exc(e)
        async with self:
            self.bg_items.append(f"outside+=: {res[:60]}")


class RaiseState(rx.State):
    r: int = 0
    note: str = ""

    @rx.event
    def change_then_raise(self):
        self.r += 1
        self.note = f"set {self.r}"
        raise RuntimeError("raised after change")

    @rx.event
    async def change_then_slow(self):
        self.r += 100
        await asyncio.sleep(30)


class WorkMixin(rx.State, mixin=True):
    mix_count: int = 0

    @rx.event(background=True)
    async def work(self):
        async with self:
            self.mix_count += 1


class MixUser(WorkMixin, rx.State):
    @rx.event(background=True)
    async def work(self):
        try:
            await super().work()
        except Exception as e:  # noqa: BLE001
            async with self:
                self.mix_err = _exc(e)
        async with self:
            self.mix_count += 10

    mix_err: str = ""


class ParentBg(rx.State):
    p: int = 0

    @rx.event(background=True)
    async def go(self):
        async with self:
            self.p += 1


class ChildBg(ParentBg):
    c_err: str = ""

    @rx.event(background=True)
    async def go(self):
        try:
            await super().go()
        except Exception as e:  # noqa: BLE001
            async with self:
                self.c_err = _exc(e)
        async with self:
            self.p += 10


class Room(rx.SharedState):
    shared_n: int = 0

    @rx.event
    async def join(self):
        await self._link_to("qa-room")

    @rx.event(background=True)
    async def shared_bg(self):
        for _ in range(3):
            async with self:
                self.shared_n += 1
            await asyncio.sleep(0.1)


class CounterCS(rx.ComponentState):
    n: int = 0

    @rx.event(background=True)
    async def bg_inc(self):
        for _ in range(3):
            async with self:
                self.n += 1
            await asyncio.sleep(0.05)

    @classmethod
    def get_component(cls, *children, **props):
        tag = props.pop("tag")
        return rx.hstack(
            rx.text(cls.n, id=f"cs-{tag}"),
            rx.button(f"cs-{tag}", on_click=cls.bg_inc, id=f"btn-cs-{tag}"),
        )


cs_counter = CounterCS.create


def btn(label, handler):
    return rx.button(label, on_click=handler, id=f"btn-{label}")


def index():
    return rx.vstack(
        rx.heading("bg"),
        rx.hstack(
            rx.text("progress=", rx.text.span(BgState.progress, id="progress")),
            rx.text("progress2=", rx.text.span(BgState.progress2, id="progress2")),
            rx.text("counter=", rx.text.span(BgState.counter, id="counter")),
            rx.text("other=", rx.text.span(Other.value, id="other")),
        ),
        rx.hstack(
            btn("progress_loop", BgState.progress_loop),
            btn("long_task", BgState.long_task),
            btn("probe_outside", BgState.probe_outside),
            btn("uncaught_write", BgState.uncaught_write),
            btn("uncaught_append", BgState.uncaught_append),
            btn("get_state_flow", BgState.get_state_flow),
            btn("verify_hint", BgState.verify_hint),
            rx.text.span(BgState.router.session.client_token, id="mytok"),
            rx.input(id="peer", on_blur=BgState.set_peer),
            btn("await_fg", BgState.await_fg),
            btn("yield_events", BgState.yield_events),
            btn("spawn_many", BgState.spawn_many),
            btn("fg_inc", BgState.fg_inc),
            btn("reset_counter", BgState.reset_counter),
            btn("clear_log", BgState.clear_log),
            wrap="wrap",
        ),
        rx.text("items=", rx.text.span(BgState.items.to_string(), id="items")),
        rx.box(rx.foreach(BgState.log, lambda m: rx.text(m)), id="log"),
        rx.heading("inplace"),
        rx.text(
            rx.text.span(InplaceState.n.to_string(), id="ip-n"),
            " | ",
            rx.text.span(InplaceState.tags.to_string(), id="ip-tags"),
            " | ",
            rx.text.span(InplaceState.items.to_string(), id="ip-items"),
            " | ",
            rx.text.span(InplaceState.nested.to_string(), id="ip-nested"),
            " | ",
            rx.text.span(InplaceState.bits.to_string(), id="ip-bits"),
            " | ",
            rx.text.span(InplaceState.text, id="ip-text"),
            " | ",
            rx.text.span(InplaceState.bg_items.to_string(), id="ip-bg"),
        ),
        rx.hstack(
            btn("ip_fg", InplaceState.run_fg),
            btn("ip_alias", InplaceState.alias_only),
            btn("ip_bg", InplaceState.run_bg),
        ),
        rx.heading("raise"),
        rx.text(rx.text.span(RaiseState.r, id="r"), " ", rx.text.span(RaiseState.note, id="note")),
        rx.hstack(btn("change_then_raise", RaiseState.change_then_raise), btn("change_then_slow", RaiseState.change_then_slow)),
        rx.heading("mixins / parent override"),
        rx.text(
            rx.text.span(MixUser.mix_count, id="mix"),
            " err=",
            rx.text.span(MixUser.mix_err, id="mix-err"),
            " p=",
            rx.text.span(ParentBg.p, id="p"),
            " cerr=",
            rx.text.span(ChildBg.c_err, id="c-err"),
        ),
        rx.hstack(btn("mix_work", MixUser.work), btn("child_go", ChildBg.go)),
        rx.heading("shared / component state"),
        rx.text("shared=", rx.text.span(Room.shared_n, id="shared")),
        rx.hstack(btn("join", Room.join), btn("shared_bg", Room.shared_bg)),
        cs_counter(tag="one"),
        cs_counter(tag="two"),
        spacing="2",
    )


# ---------------- /render : #7583 stale-UI hunt ----------------
class RState(rx.State):
    a: int = 0
    b: int = 0
    c: str = "x"
    rows: list[dict[str, str | int]] = [{"name": "r0", "n": 0}, {"name": "r1", "n": 0}]
    nested: dict[str, list[int]] = {"k": [1]}
    loading: bool = False
    obj: Item = Item(name="o", n=0)

    @rx.var
    def ab(self) -> int:
        return self.a + self.b

    @rx.var
    def ab2(self) -> int:
        return self.ab * 2

    @rx.var
    def rows_total(self) -> int:
        return sum(int(r["n"]) for r in self.rows)

    @rx.event
    def inc_a(self):
        self.a += 1

    @rx.event
    def inc_b(self):
        self.b += 1

    @rx.event
    def cycle_c(self):
        self.c = {"x": "y", "y": "z", "z": "x"}[self.c]

    @rx.event
    def bump_row0(self):
        self.rows[0]["n"] = int(self.rows[0]["n"]) + 1

    @rx.event
    def add_row(self):
        self.rows.append({"name": f"r{len(self.rows)}", "n": 5})

    @rx.event
    def nested_append(self):
        self.nested["k"].append(len(self.nested["k"]) + 1)

    @rx.event
    def obj_bump(self):
        self.obj.n += 1

    @rx.event
    async def slow_work(self):
        await asyncio.sleep(1.0)
        self.loading = False

    @rx.event
    def set_a_to(self, v: int):
        self.a = v

    @rx.event(background=True)
    async def bg_bump_all(self):
        async with self:
            self.a += 1
            self.rows[1]["n"] = int(self.rows[1]["n"]) + 2
            self.obj.n += 1
        async with self:
            ch = await self.get_state(RChild)
            ch.d += 1


class RChild(RState):
    d: int = 0

    @rx.var
    def a_plus_d(self) -> int:
        return self.a + self.d

    @rx.event
    def inc_d(self):
        self.d += 1


class ROther(rx.State):
    e: int = 0

    @rx.var
    async def e_plus_a(self) -> int:
        r = await self.get_state(RState)
        return r.a + self.e

    @rx.event
    def inc_e(self):
        self.e += 1


@rx.memo
def memo_val(label: str, value: int) -> rx.Component:
    return rx.text(label, ":", value)


@rx.memo
def memo_rows(rows: list[dict[str, str | int]]) -> rx.Component:
    return rx.text(rx.foreach(rows, lambda r: rx.text.span(r["name"], "=", r["n"], ";")))


def render_page():
    cs = rx._x.client_state(default=0, var_name="qa_cs")
    has_dispatch = hasattr(RState.loading, "dispatch_value")
    return rx.vstack(
        rx.heading("render"),
        cs,
        rx.text(rx.text.span(RState.a, id="a"), "/", rx.text.span(RState.b, id="b"), "/", rx.text.span(RState.c, id="c")),
        rx.text(f"fstr a={RState.a};b={RState.b}", id="fstr"),
        rx.text(RState.a.to_string(), id="tostr"),
        rx.text(rx.text.span(RState.ab, id="ab"), "/", rx.text.span(RState.ab2, id="ab2"), "/", rx.text.span(RState.rows_total, id="rows-total")),
        rx.box(rx.cond(RState.a > 2, rx.text("big"), rx.text("small")), id="cond"),
        rx.box(rx.match(RState.c, ("x", rx.text("X")), ("y", rx.text("Y")), rx.text("other")), id="match"),
        rx.box(rx.foreach(RState.rows, lambda r: rx.text.span(r["name"], "=", r["n"], ";")), id="rows"),
        rx.box(memo_rows(rows=RState.rows), id="memo-rows"),
        rx.text(RState.nested.to_string(), id="nested"),
        rx.text(RState.obj.to_string(), id="obj"),
        rx.box(memo_val(label="memo-a", value=RState.a), id="memo"),
        rx.text(rx.text.span(RChild.d, id="d"), "/", rx.text.span(RChild.a_plus_d, id="apd")),
        rx.text(rx.text.span(ROther.e, id="e"), "/", rx.text.span(ROther.e_plus_a, id="epa")),
        rx.text("client_state=", rx.text.span(cs.value, id="cs")),
        rx.box(rx.cond(RState.loading, rx.text("LOADING"), rx.text("idle")), id="loading"),
        rx.hstack(
            btn("inc_a", RState.inc_a),
            btn("inc_b", RState.inc_b),
            btn("cycle_c", RState.cycle_c),
            btn("bump_row0", RState.bump_row0),
            btn("add_row", RState.add_row),
            btn("nested_append", RState.nested_append),
            btn("obj_bump", RState.obj_bump),
            btn("inc_d", RChild.inc_d),
            btn("inc_e", ROther.inc_e),
            btn("bg_bump_all", RState.bg_bump_all),
            rx.button("cs_set", on_click=cs.set_value(7), id="btn-cs_set"),
            rx.button(
                "dispatch_loading",
                on_click=[RState.loading.dispatch_value(True), RState.slow_work] if has_dispatch else RState.slow_work,
                id="btn-dispatch_loading",
            ),
            rx.button(
                "dispatch_a",
                on_click=[RState.a.dispatch_value(100), RState.set_a_to(5)] if has_dispatch else RState.set_a_to(5),
                id="btn-dispatch_a",
            ),
            wrap="wrap",
        ),
    )


# ---------------- /render2 : riskier read patterns for #7583 ----------------
class R2(rx.State):
    x: int = 0
    y: int = 0
    _secret: int = 0
    lst: list[dict[str, int]] = [{"n": 0}]
    obj: Item = Item(name="o2", n=0)

    @rx.var
    def secret_plus(self) -> int:
        return self._secret + 1

    @rx.var(deps=["x"], auto_deps=False)
    def explicit_dep(self) -> int:
        return self.x * 100 + self.y

    @rx.var(cache=False)
    def uncached(self) -> int:
        return self.x * 10 + self.y

    @rx.event
    def inc_x(self):
        self.x += 1

    @rx.event
    def inc_y(self):
        self.y += 1

    @rx.event
    def bump_secret(self):
        self._secret += 1

    @rx.event
    def lst_add(self):
        self.lst.append({"n": len(self.lst)})

    @rx.event
    def lst0_inc(self):
        self.lst[0]["n"] += 1

    @rx.event
    def obj_inc(self):
        self.obj.n += 1


class R2Child(R2):
    z: int = 0

    @rx.var
    def xz(self) -> int:
        return self.x + self.z

    @rx.event
    def inc_z(self):
        self.z += 1


@rx.memo
def memo_xz(value: int) -> rx.Component:
    return rx.text.span(value)


def render2_page():
    return rx.vstack(
        rx.heading("render2"),
        rx.text(rx.text.span(R2Child.x, id="child-x")),
        rx.text(rx.text.span(R2.obj.n, id="obj-n"), "/", rx.text.span(R2.obj.name, id="obj-name")),
        rx.text(rx.text.span(R2.lst[0]["n"], id="lst0"), "/", rx.text.span(R2.lst.length(), id="lst-len")),
        rx.text(rx.text.span(R2.x + R2.y, id="x-plus-y")),
        rx.text(rx.text.span(R2.secret_plus, id="secret")),
        rx.text(rx.text.span(R2.explicit_dep, id="explicit")),
        rx.text(rx.text.span(R2.uncached, id="uncached")),
        rx.box(rx.cond(R2.lst.length() > 2, rx.text("many"), rx.text("few")), id="cond-len"),
        rx.box(rx.foreach(R2.lst, lambda r, i: rx.text.span(i, ":", r["n"], ";")), id="foreach-idx"),
        rx.box("attr", id="attr", custom_attrs={"data-x": R2.x}),
        rx.box(memo_xz(value=R2Child.xz), id="memo-xz"),
        rx.hstack(
            btn("inc_x", R2.inc_x),
            btn("inc_y", R2.inc_y),
            btn("bump_secret", R2.bump_secret),
            btn("lst_add", R2.lst_add),
            btn("lst0_inc", R2.lst0_inc),
            btn("obj_inc", R2.obj_inc),
            btn("inc_z", R2Child.inc_z),
        ),
    )


class Extra(rx.State):
    n: int = 0
    log: list[str] = []
    loops: int = 0

    @rx.event(background=True)
    async def yield_inside_lock(self):
        try:
            async with self:
                self.n += 1
                yield
                self.n += 1
            res = "ok"
        except Exception as e:  # noqa: BLE001
            res = _exc(e)
        async with self:
            self.log.append(f"yield inside lock: {res} n={self.n}")

    @rx.event(background=True)
    async def raise_inside_lock(self):
        try:
            async with self:
                self.n += 7
                raise ValueError("inside lock")
        except ValueError:
            pass
        async with self:
            self.log.append(f"after raise inside lock n={self.n}")

    @rx.event(background=True)
    async def doc_loop(self):
        # the "Terminating Background Tasks on Page Close" recipe from docs/events/background_events.md
        tok = self.router.session.client_token
        print(f"QA doc_loop start token={tok!r} in_map={tok in app.event_namespace.token_to_sid} keys={list(app.event_namespace.token_to_sid)[:3]}", flush=True)
        for i in range(40):
            if self.router.session.client_token not in app.event_namespace.token_to_sid:
                print(f"QA doc_loop stopped after {i} iterations", flush=True)
                return
            async with self:
                self.loops += 1
            await asyncio.sleep(0.5)
        print("QA doc_loop ran to the end (never saw the disconnect)", flush=True)

    @rx.event(background=True)
    async def bump_shared_from_private(self):
        room = await self.get_state(Room)
        async with self:
            room.shared_n += 100
            self.log.append(f"private bg bumped room -> {room.shared_n}")


def extra_page():
    return rx.vstack(
        rx.heading("extra"),
        rx.text(rx.text.span(Extra.n, id="x-n"), " loops=", rx.text.span(Extra.loops, id="x-loops"), " shared=", rx.text.span(Room.shared_n, id="shared")),
        rx.hstack(
            btn("yield_inside_lock", Extra.yield_inside_lock),
            btn("raise_inside_lock", Extra.raise_inside_lock),
            btn("doc_loop", Extra.doc_loop),
            btn("bump_shared_from_private", Extra.bump_shared_from_private),
            btn("join", Room.join),
        ),
        rx.box(rx.foreach(Extra.log, lambda m: rx.text(m)), id="x-log"),
    )


app = rx.App()
app.add_page(index, route="/")
app.add_page(render_page, route="/render")
app.add_page(render2_page, route="/render2")
app.add_page(extra_page, route="/extra")
