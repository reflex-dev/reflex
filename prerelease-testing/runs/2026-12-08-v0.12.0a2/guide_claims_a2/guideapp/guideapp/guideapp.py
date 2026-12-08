"""guide_claims_a2: the 0.12 upgrade guide's behavior claims built into one app (runs on 0.11.0 and 0.12)."""

import os
from typing import Any, ClassVar

from typing_extensions import TypedDict

import reflex as rx

from .cases import LIST_INT, LIST_NESTED, LIST_STR, MOD_FLOAT, MOD_INT, OPT_VALUES, STRS

BAD = os.environ.get("GC_BAD", "")
FormData = getattr(rx.form, "FormData", None)


def out(id_: str, child) -> rx.Component:
    return rx.el.div(child, id=id_)


def b2s(v) -> rx.Var:
    return rx.cond(v, "true", "false")


class VarOps(rx.State):
    mi_x: int = 0
    mi_y: int = 1
    mf_x: float = 0.0
    mf_y: float = 1.0
    li_a: list[int] = []
    li_b: list[int] = []
    ln_a: list[list[int]] = []
    ln_b: list[list[int]] = []
    ls_a: list[str] = []
    ls_b: list[str] = []
    s: str = ""
    opt: str | None = None
    applied: str = "none"

    @rx.event
    def set_case(self, kind: str, i: int):
        if kind == "mi":
            self.mi_x, self.mi_y = MOD_INT[i]
        elif kind == "mf":
            self.mf_x, self.mf_y = MOD_FLOAT[i]
        elif kind == "li":
            self.li_a, self.li_b = LIST_INT[i]
        elif kind == "ln":
            self.ln_a, self.ln_b = LIST_NESTED[i]
        elif kind == "ls":
            self.ls_a, self.ls_b = LIST_STR[i]
        elif kind == "s":
            self.s = STRS[i]
        elif kind == "opt":
            self.opt = OPT_VALUES[i]
        self.applied = f"{kind}{i}"


def cmp4(prefix: str, a, b) -> rx.Component:
    return rx.el.div(
        out(f"{prefix}-lt", b2s(a < b)),
        out(f"{prefix}-le", b2s(a <= b)),
        out(f"{prefix}-gt", b2s(a > b)),
        out(f"{prefix}-ge", b2s(a >= b)),
    )


def case_buttons(kind: str, n: int) -> rx.Component:
    return rx.hstack(
        *[
            rx.button(f"{kind}{i}", id=f"btn-{kind}-{i}", on_click=VarOps.set_case(kind, i))
            for i in range(n)
        ]
    )


def varops() -> rx.Component:
    lits = []
    for i, (x, y) in enumerate(MOD_INT):
        lits.append(out(f"lit-mi-{i}", (rx.Var.create(x) % y).to_string()))
    for i, (x, y) in enumerate(MOD_FLOAT):
        lits.append(out(f"lit-mf-{i}", (rx.Var.create(x) % y).to_string()))
    for kind, table in (("li", LIST_INT), ("ln", LIST_NESTED), ("ls", LIST_STR)):
        for i, (a, b) in enumerate(table):
            lits.append(cmp4(f"lit-{kind}-{i}", rx.Var.create(a), rx.Var.create(b)))
    for i, s in enumerate(STRS):
        lits.append(out(f"lit-title-{i}", rx.Var.create(s).title()))
        lits.append(out(f"lit-cap-{i}", rx.Var.create(s).capitalize()))
    return rx.vstack(
        rx.heading("var ops"),
        out("applied", VarOps.applied),
        case_buttons("mi", len(MOD_INT)),
        case_buttons("mf", len(MOD_FLOAT)),
        case_buttons("li", len(LIST_INT)),
        case_buttons("ln", len(LIST_NESTED)),
        case_buttons("ls", len(LIST_STR)),
        case_buttons("s", len(STRS)),
        out("st-mi", (VarOps.mi_x % VarOps.mi_y).to_string()),
        out("st-mf", (VarOps.mf_x % VarOps.mf_y).to_string()),
        cmp4("st-li", VarOps.li_a, VarOps.li_b),
        cmp4("st-ln", VarOps.ln_a, VarOps.ln_b),
        cmp4("st-ls", VarOps.ls_a, VarOps.ls_b),
        out("st-title", VarOps.s.title()),
        out("st-cap", VarOps.s.capitalize()),
        out("st-s", VarOps.s),
        rx.el.div(*lits),
        rx.box(
            "attrs",
            id="dattr",
            custom_attrs={"data-url_code": "en", "aria-my_label": "lbl", "data-plain": "p"},
        ),
        rx.el.span("css-hook", id="dattr-css", class_name="dhook", custom_attrs={"data-url_code": "en"}),
    )


def opt_page() -> rx.Component:
    o = VarOps.opt
    return rx.vstack(
        rx.heading("optional str"),
        out("applied", VarOps.applied),
        case_buttons("opt", len(OPT_VALUES)),
        out("opt-lower", o.lower()),
        out("opt-upper", o.upper()),
        out("opt-strip", o.strip()),
        out("opt-title", o.title()),
        out("opt-split-sp", o.split(" ").join("|")),
        out("opt-split-def", o.split().join("|")),
        out("opt-contains", b2s(o.contains("o"))),
        out("opt-startswith", b2s(o.startswith("He"))),
        out("opt-replace", o.replace("l", "L")),
        out("opt-plus", o + "!"),
        out("opt-fstr", f"[{o}]"),
    )


def opt_len() -> rx.Component:
    return rx.vstack(
        out("applied", VarOps.applied),
        case_buttons("opt", len(OPT_VALUES)),
        out("opt-len", VarOps.opt.length().to_string()),
    )


def opt_rev() -> rx.Component:
    return rx.vstack(
        out("applied", VarOps.applied),
        case_buttons("opt", len(OPT_VALUES)),
        out("opt-rev", VarOps.opt.reversed()),
    )


def opt_idx() -> rx.Component:
    return rx.vstack(
        out("applied", VarOps.applied),
        case_buttons("opt", len(OPT_VALUES)),
        out("opt-idx", VarOps.opt[0]),
    )


# --- backend vars (#7908) ---------------------------------------------------
class BackState(rx.State):
    _secret: str = "x"
    secret: str = "x"
    SHARED: ClassVar[str] = "shared-const"
    got: str = ""

    @rx.event
    def take(self, v: str):
        self.got = v

    @rx.event
    def load(self):
        self.got = "loaded"


class CountMixin(rx.State, mixin=True):
    mcount: int = 5


class UsesMixin(CountMixin, rx.State):
    pass


def backend_fixes() -> rx.Component:
    return rx.vstack(
        out("fix-regular", rx.cond(BackState.secret == "x", rx.text("Match"), rx.text("No match"))),
        out("fix-default", rx.text(BackState._secret.default_value())),
        out("fix-default-cond", rx.cond(BackState._secret.default_value() == "x", "Match", "No match")),
        out("fix-classvar", rx.text(BackState.SHARED)),
        out("fix-mixin", rx.text(UsesMixin.mcount.to_string())),
        rx.button("take", id="take", on_click=BackState.take(BackState.secret)),
        out("got", BackState.got),
    )


def bad_page(BAD: str = BAD) -> rx.Component:
    if BAD == "pytruth":
        return rx.text("Truthy") if BackState._secret else rx.text("Falsy")
    if BAD == "compare":
        return rx.cond(BackState._secret == "x", rx.text("Match"), rx.text("No match"))
    if BAD == "truth":
        return rx.cond(BackState._secret, rx.text("Truthy"), rx.text("Falsy"))
    if BAD == "child":
        return rx.text(BackState._secret)
    if BAD == "href":
        return rx.link("lnk", href=BackState._secret)
    if BAD == "arg":
        return rx.button("b", on_click=BackState.take(BackState._secret))
    if BAD == "mixin":
        return rx.text(CountMixin.mcount)
    if BAD == "kwonly":
        return rx.input(on_key_down=lambda key, *, info: BackState.take(key))
    return rx.text("ok")


# --- events (#7961, #7890) and forms (#7540) ---------------------------------
class FormBool(TypedDict):
    agree: bool
    sw: bool


class Ev(rx.State):
    log: list[str] = []
    tag_set: set[str] = set()

    def _rec(self, label: str, v: Any):
        self.log = [*self.log, f"{label}: {type(v).__name__} {sorted(v, key=repr) if isinstance(v, (set, frozenset)) else v!r}"]

    @rx.event
    def rec_all(self, key: str, info: dict):
        self.log = [*self.log, f"rec_all: key={key!r} info_keys={sorted(info)}"]

    @rx.event
    def rec_key(self, key: str):
        self.log = [*self.log, f"rec_key: {key!r}"]

    @rx.event
    def got_set(self, v: set[str]):
        self._rec("set", v)

    @rx.event
    def got_fset(self, v: frozenset[int]):
        self._rec("frozenset", v)

    @rx.event
    def got_tuple(self, v: tuple[int, ...]):
        self._rec("tuple", v)

    @rx.event
    def got_tuple2(self, v: tuple[str, int]):
        self._rec("tuple2", v)

    @rx.event
    def set_tags(self):
        self.tag_set = {"b", "a"}

    @rx.event
    def set_tags3(self):
        self.tag_set = {"c", "a", "b"}

    @rx.event
    def sub_dict(self, form_data: dict):
        self.log = [*self.log, f"sub_dict: {dict(sorted(form_data.items()))!r}"]

    @rx.event
    def sub_untyped(self, form_data):
        self.log = [*self.log, f"sub_untyped: {dict(sorted(form_data.items()))!r}"]

    @rx.event
    def sub_typed(self, form_data: FormBool):
        self.log = [*self.log, f"sub_typed: {dict(sorted(form_data.items()))!r}"]

    if FormData is not None:

        @rx.event
        def sub_fd(self, form_data: FormData):  # type: ignore[valid-type]
            self.log = [
                *self.log,
                f"sub_fd: type={type(form_data).__name__} last={form_data['range[]']!r} all={form_data.getlist('range[]')!r} agree={form_data.get('agree')!r}",
            ]

    @rx.event
    def clear(self):
        self.log = []


def form_controls():
    return [
        rx.checkbox(name="agree", id="cb-agree"),
        rx.switch(name="sw", id="sw"),
        rx.slider(name="range", default_value=[20, 80], id="slider2"),
        rx.input(id="email", default_value="a@b.c"),  # id, no name
        rx.input(name="nm", default_value="n"),
    ]


def events_page() -> rx.Component:
    forms = [
        rx.form(*form_controls(), rx.button("submit dict", type="submit", id="f-dict"), on_submit=Ev.sub_dict, reset_on_submit=False),
        rx.form(*form_controls(), rx.button("submit untyped", type="submit", id="f-untyped"), on_submit=Ev.sub_untyped, reset_on_submit=False),
        rx.form(
            rx.checkbox(name="agree", id="cb-agree-t"),
            rx.switch(name="sw", id="sw-t"),
            rx.button("submit typed", type="submit", id="f-typed"),
            on_submit=Ev.sub_typed,
            reset_on_submit=False,
        ),
    ]
    if FormData is not None:
        forms.append(
            rx.form(
                rx.checkbox(name="agree", id="cb-agree-fd", default_checked=True),
                rx.slider(name="range", default_value=[20, 80]),
                rx.button("submit fd", type="submit", id="f-fd"),
                on_submit=Ev.sub_fd,
                reset_on_submit=False,
            )
        )
    return rx.vstack(
        *(
            [rx.input(id="in-args", placeholder="args", on_key_down=lambda *args: Ev.rec_all(*args))]
            if os.environ.get("GC_ARGS", "1") == "1"
            else []
        ),
        *(
            [rx.input(id="in-kw", placeholder="kw", on_key_down=lambda key, **kwargs: Ev.rec_key(key))]
            if os.environ.get("GC_KW", "1") == "1"
            else []
        ),
        rx.button("set", id="b-set", on_click=Ev.got_set(["b", "a", "b"])),
        rx.button("fset", id="b-fset", on_click=Ev.got_fset([3, 1, 3])),
        rx.button("tuple", id="b-tuple", on_click=Ev.got_tuple([1, 2, 2])),
        rx.button("tuple2", id="b-tuple2", on_click=Ev.got_tuple2(["x", 7])),
        rx.button("tags", id="b-tags", on_click=Ev.set_tags),
        rx.button("tags3", id="b-tags3", on_click=Ev.set_tags3),
        rx.button("clear", id="b-clear", on_click=Ev.clear),
        out(
            "match-set",
            rx.match(
                Ev.tag_set,
                ({"a", "b"}, rx.text("ab-match")),
                ({"a", "b", "c"}, rx.text("abc-match")),
                rx.text("no-match"),
            ),
        ),
        *forms,
        rx.foreach(Ev.log, lambda line: rx.el.div(line, class_name="logline")),
    )


# --- background tasks (#7313 / #7713) ----------------------------------------
class State(rx.State):
    items: list[str] = []

    @rx.event(background=True)
    async def work(self):
        items = self.items
        items += ["b"]  # 0.11: silent change. 0.12: ImmutableStateError.
        async with self:
            self.items += ["b"]  # Correct on both.


class Bg(rx.State):
    items2: list[str] = []
    seen: str = ""
    err: str = ""
    other_note: str = ""

    @rx.event(background=True)
    async def plus_eq_outside(self):
        try:
            self.items2 += ["c"]
        except Exception as e:
            async with self:
                self.err = f"{type(e).__name__}: {e}"

    @rx.event
    def peek(self):
        self.seen = f"State.items={self.__dict__.get('items2')!r}"

    @rx.event
    async def peek_items(self):
        st = await self.get_state(State)
        self.seen = f"State.items={st.items!r}"

    @rx.event(background=True)
    async def via_rx_get_state(self):
        tok = self.router.session.client_token
        o = await rx.get_state(tok, Other)
        msgs = [f"type={type(o).__name__}"]
        try:
            o.val = "outside"
            msgs.append("outside-write: ok")
        except Exception as e:
            msgs.append(f"outside-write: {type(e).__name__}: {e}")
        try:
            async with o:
                o.val = "inside"
            msgs.append("inside-write: ok")
        except Exception as e:
            msgs.append(f"inside-write: {type(e).__name__}: {e}")
        async with self:
            self.other_note = " | ".join(msgs)


class Other(rx.State):
    val: str = "init"


class BgMixin(rx.State, mixin=True):
    n: int = 0

    @rx.event(background=True)
    async def bump(self):
        async with self:
            self.n += 1


class BgChild(BgMixin, rx.State):
    err2: str = ""

    @rx.event(background=True)
    async def bump(self):
        try:
            await super().bump()
        except Exception as e:
            async with self:
                self.err2 = f"{type(e).__name__}: {e}"
        async with self:
            self.n += 10


class BgParent(rx.State):
    p: int = 0

    @rx.event(background=True)
    async def pbump(self):
        async with self:
            self.p += 1


class BgSub(BgParent):
    err3: str = ""

    @rx.event(background=True)
    async def pbump(self):
        try:
            await super().pbump()
        except Exception as e:
            async with self:
                self.err3 = f"{type(e).__name__}: {e}"
        async with self:
            self.p += 10


def bg_page() -> rx.Component:
    return rx.vstack(
        rx.button("work", id="b-work", on_click=State.work),
        out("items", State.items.join(",")),
        rx.button("plus_eq_outside", id="b-pe", on_click=Bg.plus_eq_outside),
        rx.button("peek", id="b-peek", on_click=Bg.peek),
        out("items2", Bg.items2.join(",")),
        out("seen", Bg.seen),
        out("err", Bg.err),
        rx.button("rx.get_state", id="b-gs", on_click=Bg.via_rx_get_state),
        out("other-note", Bg.other_note),
        out("other-val", Other.val),
        rx.button("mixin super", id="b-ms", on_click=BgChild.bump),
        out("mixin-n", BgChild.n.to_string()),
        out("mixin-err", BgChild.err2),
        rx.button("parent super", id="b-ps", on_click=BgSub.pbump),
        out("parent-p", BgSub.p.to_string()),
        out("parent-err", BgSub.err3),
    )


# --- data_table (#8098) ------------------------------------------------------
ROWS = [["Lionel", "Messi", "Argentina"], ["Cristiano", "Ronaldo", "Portugal"], ["Kylian", "Mbappe", "France"]]
COLS = ["First", "Last", "Country"]


def table_page() -> rx.Component:
    return rx.vstack(
        rx.data_table(data=ROWS, columns=COLS, id="t-plain"),
        rx.data_table(
            data=ROWS,
            columns=COLS,
            id="t-styled",
            class_name="my-table",
            height="180px",
            style={"border": "3px solid rgb(1, 2, 3)"},
        ),
        rx.data_table(data=ROWS, columns=COLS, id="t-more", class_name="my-table2"),
        rx.data_table(
            data=ROWS,
            columns=COLS,
            id="t-styleprop",
            style={"& td.gridjs-td": {"background_color": "rgb(0, 0, 255)"}},
        ),
        rx.theme(rx.data_table(data=ROWS, columns=COLS, id="t-dark"), appearance="dark", has_background=True),
        width="100%",
    )


# --- og:image (#8006) and @rx.dynamic (#8079) --------------------------------
def index() -> rx.Component:
    return rx.vstack(
        rx.heading("guide claims"),
        rx.link("varops", href="/varops"),
        rx.text("index page, no image="),
    )


def og_abs() -> rx.Component:
    return rx.text("page with absolute image")


if os.environ.get("GC_DYNAMIC"):

    @rx.dynamic
    def dyn(state: Other):
        return rx.text(state.val)


app = rx.App(stylesheets=["/gc.css"])
app.add_page(index)
app.add_page(og_abs, route="/og-abs", image="https://example.com/og.png", title="og abs")
app.add_page(varops, route="/varops")
app.add_page(opt_page, route="/opt")
app.add_page(opt_len, route="/opt-len")
app.add_page(opt_rev, route="/opt-rev")
app.add_page(opt_idx, route="/opt-idx")
app.add_page(backend_fixes, route="/backend-fixes")
app.add_page(events_page, route="/events")
app.add_page(bg_page, route="/bg")
app.add_page(table_page, route="/table")
for _bad in filter(None, BAD.split(",")):
    _route = "/bad" if "," not in BAD else f"/bad-{_bad}"
    if _bad == "onload":
        app.add_page(lambda: rx.el.div("onload page", id="bad"), route=_route, on_load=BackState._secret)
    elif _bad == "meta":
        app.add_page(lambda: rx.text("meta"), route=_route, meta=[{"name": "x", "content": BackState._secret}])
    else:
        app.add_page(lambda _b=_bad: rx.el.div(bad_page(_b), id="bad"), route=_route)
