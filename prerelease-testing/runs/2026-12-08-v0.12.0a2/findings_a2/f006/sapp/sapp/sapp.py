"""QA app for the streams cluster: result streams (#7761), awaited browser scripts (#7955), script scope (#7870), #7794."""

import asyncio
import dataclasses
import datetime
import decimal
import enum
import json
import time
from typing import Any

import pydantic

import reflex as rx
from reflex.utils import imports

try:  # 0.12 only
    from reflex.utils.exceptions import (  # noqa: F401
        BrowserDisconnectedError,
        BrowserScriptError,
        EventHandlerTypeError,
    )
except ImportError:  # 0.11.0
    pass


def qa_log(*parts: Any) -> None:
    print("QA|", *parts, flush=True)


@dataclasses.dataclass
class Row:
    id: int
    name: str


class Model(pydantic.BaseModel):
    x: int
    tags: list[str]


class Color(enum.Enum):
    RED = "red"


VALUES = {
    "none": lambda: None,
    "true": lambda: True,
    "int": lambda: 42,
    "bigint": lambda: 2**60 + 1,
    "float": lambda: 3.25,
    "nan": lambda: float("nan"),
    "inf": lambda: float("inf"),
    "str": lambda: "héllo ✓ \"q\" </script>",
    "list": lambda: [1, "a", None],
    "dict": lambda: {"a": 1, "b": [1, 2]},
    "intkeys": lambda: {1: "one", 2: "two"},
    "nested": lambda: {"a": {"b": {"c": [{"d": 1}]}}},
    "dataclass": lambda: Row(1, "r"),
    "pydantic": lambda: Model(x=1, tags=["t"]),
    "datetime": lambda: datetime.datetime(2026, 12, 4, 12, 0, 0),
    "date": lambda: datetime.date(2026, 12, 4),
    "tuple": lambda: (1, 2),
    "set": lambda: {1, 2},
    "bytes": lambda: b"ab",
    "decimal": lambda: decimal.Decimal("1.50"),
    "enum": lambda: Color.RED,
    "object": lambda: object(),
    "empty_list": lambda: [],
    "empty_dict": lambda: {},
    "zero": lambda: 0,
    "false": lambda: False,
    "empty_str": lambda: "",
    "big": lambda: list(range(200_000)),
    "huge": lambda: "x" * 5_000_000,
}

OPTIONS = [
    {"value": "fr", "label": "France"},
    {"value": "de", "label": "Germany"},
    {"value": "fi", "label": "Finland"},
    {"value": "jp", "label": "Japan"},
]


class S(rx.State):
    counter: int = 0
    clicks: int = 0
    raise_clicks: int = 0
    log: list[str] = []

    @rx.event
    def ret(self, kind: str):
        return VALUES[kind]()

    @rx.event
    def yield_kind(self, kind: str):
        yield VALUES[kind]()

    @rx.event
    def gen_values(self):
        for i in range(3):
            self.counter += 1
            yield i
        return "done"

    @rx.event
    async def agen_values(self):
        for i in range(3):
            await asyncio.sleep(0.1)
            yield {"i": i}

    @rx.event
    def mixed_list(self):
        yield [S.noop, 1]

    @rx.event
    def mixed_return_list(self):
        return [1, S.noop]

    @rx.event
    def value_then_event(self):
        yield 1
        yield S.noop
        yield 2

    @rx.event
    def events_list(self):
        return [S.noop, S.noop]

    @rx.event
    def frontend_event(self):
        yield "v1"
        yield rx.console_log("frontend-event-from-handler")
        yield "v2"

    @rx.event
    async def unawaited(self):
        return asyncio.sleep(0.1)

    @rx.event
    async def unawaited_yield(self):
        yield asyncio.sleep(0.1)

    @rx.event
    def noop(self):
        self.log.append("noop")

    @rx.event
    def raises(self):
        self.raise_clicks += 1
        raise ValueError("boom from handler")

    @rx.event
    def raises_arg(self, value: Any):
        self.raise_clicks += 1
        raise ValueError(f"boom from handler arg={value!r}")

    @rx.event
    def yield_then_raise(self):
        yield 1
        raise ValueError("boom after yield")

    @rx.event(background=True)
    async def bg_values(self):
        yield 1
        await asyncio.sleep(0.3)
        async with self:
            self.counter += 1
        yield 2

    @rx.event(background=True)
    async def bg_return(self):
        await asyncio.sleep(0.2)
        return {"bg": True}

    @rx.event(background=True)
    async def bg_raise(self):
        await asyncio.sleep(0.1)
        raise RuntimeError("bg boom")

    @rx.event
    def chain(self):
        yield "before"
        yield S.chained_target
        yield "after"

    @rx.event
    def chained_target(self):
        self.log.append("chained ran")
        return "from-chained"

    @rx.event(supersedes=True)
    async def superseding(self, n: int):
        for i in range(5):
            yield f"{n}:{i}"
            await asyncio.sleep(0.3)
        yield f"{n}:end"

    @rx.event
    async def slow(self, secs: float):
        yield "start"
        await asyncio.sleep(secs)
        yield "end"

    @rx.event
    def count_click(self, *args):
        self.clicks += 1
        return self.clicks

    @rx.event
    def increment(self):
        self.counter += 1

    @rx.event
    def load_options(self, query: str) -> list[dict[str, str]]:
        qa_log("load_options", repr(query))
        return [o for o in OPTIONS if query.lower() in o["label"].lower()]

    @rx.event
    def load_options_raise(self, query: str):
        raise ValueError("options failed")

    @rx.event
    def reset_log(self):
        self.log = []
        self.counter = 0
        self.clicks = 0
        self.raise_clicks = 0


class B(rx.State):
    """Awaited browser scripts (#7955)."""

    result: str = ""
    results: list[str] = []

    async def _record(self, label: str, out: str) -> None:
        qa_log("B", label, "->", out)
        async with self:
            self.result = out
            self.results.append(f"{label} -> {out}")

    @rx.event(background=True)
    async def await_script(self, code: str, t: str = "default", kind: str = "call_script"):
        t0 = time.monotonic()
        kwargs: dict[str, Any] = {}
        if t == "none":
            kwargs["timeout"] = None
        elif t != "default":
            kwargs["timeout"] = float(t)
        try:
            if kind == "call_script":
                spec = rx.call_script(code, **kwargs)
            elif kind == "call_function":
                spec = rx.call_function(code, **kwargs)
            else:
                spec = rx.run_script(rx.Var(code), **kwargs)
            val = await spec
            try:
                dumped = json.dumps(val)
            except Exception as e:  # noqa: BLE001
                dumped = f"<not json: {e}>"
            out = f"OK {type(val).__name__} {dumped[:300]}"
        except BaseException as e:  # noqa: BLE001
            out = f"ERR {type(e).__module__}.{type(e).__name__}: {e}"
            if isinstance(e, asyncio.CancelledError):
                raise
        out += f" [{time.monotonic() - t0:.1f}s]"
        await self._record(f"{kind}({code[:50]!r}, t={t})", out)

    @rx.event(background=True)
    async def await_inside_lock(self):
        try:
            async with self:
                await rx.call_script("1+1")
            out = "OK no error"
        except Exception as e:  # noqa: BLE001
            out = f"ERR {type(e).__module__}.{type(e).__name__}: {e}"
        await self._record("await_inside_lock", out)

    @rx.event(background=True)
    async def await_with_callback(self):
        try:
            await rx.call_script("1+1", callback=B.cb)
            out = "OK no error"
        except Exception as e:  # noqa: BLE001
            out = f"ERR {type(e).__module__}.{type(e).__name__}: {e}"
        await self._record("await_with_callback", out)

    @rx.event
    async def await_in_regular(self):
        try:
            v = await rx.call_script("1+1")
            out = f"OK {v!r}"
        except Exception as e:  # noqa: BLE001
            out = f"ERR {type(e).__module__}.{type(e).__name__}: {e}"
        qa_log("B await_in_regular ->", out)
        self.result = out
        self.results.append(f"await_in_regular -> {out}")

    @rx.event
    def bad_timeout(self):
        try:
            rx.call_script("1", timeout=0)
            out = "OK no error"
        except Exception as e:  # noqa: BLE001
            out = f"ERR {type(e).__module__}.{type(e).__name__}: {e}"
        self.result = out
        self.results.append(f"bad_timeout -> {out}")

    @rx.event
    def cb_style(self):
        return rx.call_script("({a: 1, w: window.innerWidth})", callback=B.cb)

    @rx.event
    def cb(self, value: Any):
        self.result = "CB " + json.dumps(value)
        self.results.append(self.result)

    @rx.event(background=True)
    async def await_many(self, n: int):
        t0 = time.monotonic()
        vals = await asyncio.gather(*[rx.call_script(f"{i}*2") for i in range(n)], return_exceptions=True)
        out = f"gather n={n} ok={sum(1 for v in vals if not isinstance(v, BaseException))} sum={sum(v for v in vals if isinstance(v, int))} [{time.monotonic() - t0:.1f}s]"
        await self._record("await_many", out)

    @rx.event
    def clear(self):
        self.result = ""
        self.results = []


class ViewportState(rx.State):
    viewport: str = ""

    @rx.event(background=True)
    async def measure(self):
        size = await rx.call_script("({w: window.innerWidth, h: window.innerHeight})")
        async with self:
            self.viewport = f"{size['w']} x {size['h']}"


class Scope(rx.State):
    """Script scope (#7870), callback style so it runs on 0.11.0 too."""

    result: str = ""

    @rx.event
    def check_names(self, names: list[str]):
        js = "JSON.stringify({" + ",".join(f"{json.dumps(n)}: typeof {n}" for n in names) + "})"
        return rx.call_script(js, callback=Scope.set_result)

    @rx.event
    def run_snippets(self, snippets: list[str]):
        js = (
            "JSON.stringify("
            + json.dumps(snippets)
            + ".map((s) => { try { const v = eval(s); return 'OK ' + String(v).slice(0, 80); }"
            " catch (e) { return 'ERR ' + e.name + ': ' + e.message; } }))"
        )
        return rx.call_script(js, callback=Scope.set_result)

    @rx.event
    def set_result(self, value: str):
        self.result = value


def str_spec(value: rx.Var[str]) -> tuple[rx.Var[str]]:
    return (value,)


class TriggerProbe(rx.Fragment):
    """Exposes rendered event triggers on window.__trig[name] so the driver can await them."""

    on_plain: rx.EventHandler[str_spec]
    on_gen: rx.EventHandler[str_spec]
    on_raise: rx.EventHandler[str_spec]
    on_throttle: rx.EventHandler[str_spec]
    on_debounce: rx.EventHandler[str_spec]
    on_temporal: rx.EventHandler[str_spec]
    on_multi: rx.EventHandler[str_spec]
    on_lambda: rx.EventHandler[str_spec]
    on_script: rx.EventHandler[str_spec]

    def add_imports(self) -> imports.ImportDict:
        return {"react": [imports.ImportVar(tag="useEffect")]}

    def add_hooks(self) -> list[str | rx.Var]:
        parts = [
            f"window.__trig[{json.dumps(name)}] = {rx.Var.create(trigger)!s};"
            for name, trigger in self.event_triggers.items()
            if name.startswith("on_") and name not in ("on_mount", "on_unmount")
        ]
        return ["useEffect(() => { window.__trig = window.__trig || {}; " + " ".join(parts) + " });"]


class AwaitBox(rx.Component):
    """A local component that awaits the value its callback prop returns."""

    tag = "AwaitBox"
    on_fetch: rx.EventHandler[str_spec]
    label: rx.Var[str]

    def add_imports(self) -> imports.ImportDict:
        return {"react": [imports.ImportVar(tag="useState")]}

    def add_custom_code(self) -> list[str]:
        return [
            """
const AwaitBox = ({onFetch, label, ...rest}) => {
  const [text, setText] = useState("idle");
  const run = async () => {
    setText("waiting");
    try {
      const v = await onFetch("fr");
      setText("got " + JSON.stringify(v));
    } catch (e) {
      setText("rejected: " + (e && e.message));
    }
  };
  return <button id={rest.id} onClick={run}>{label}: <span className="await-text">{text}</span></button>;
};
"""
        ]


class AsyncSelect(rx.Component):
    """react-select's AsyncSelect: loadOptions must return a promise of options."""

    library = "react-select/async"
    lib_dependencies: list[str] = ["react-select@5.10.1"]
    tag = "AsyncSelect"
    is_default = True

    load_options: rx.EventHandler[str_spec]
    default_options: rx.Var[bool]
    cache_options: rx.Var[bool]
    instance_id: rx.Var[str]
    input_id: rx.Var[str]
    placeholder: rx.Var[str]


def expose_script() -> str:
    return (
        "window.__addEvents = addEvents; window.__RE = ReflexEvent; window.__sock = socket;"
        f" window.__S = {json.dumps(S.get_full_name())}; window.__B = {json.dumps(B.get_full_name())};"
        f" window.__Scope = {json.dumps(Scope.get_full_name())}; window.__exposed = true; 'exposed'"
    )


def index() -> rx.Component:
    return rx.vstack(
        rx.heading("streams QA"),
        rx.text("counter=", S.counter, id="counter"),
        rx.text("clicks=", S.clicks, id="clicks"),
        rx.text("raise_clicks=", S.raise_clicks, id="raise_clicks"),
        rx.text("log=", S.log.to_string(), id="log"),
        rx.text("B.result=", B.result, id="b_result"),
        rx.text("scope=", Scope.result, id="scope_result"),
        rx.hstack(
            rx.button("expose", id="expose", on_click=rx.call_script(expose_script())),
            rx.button("raise", id="btn_raise", on_click=S.raises),
            rx.button("count", id="btn_count", on_click=S.count_click),
            rx.button("throttle", id="btn_throttle", on_click=S.count_click.throttle(300)),
            rx.button("debounce", id="btn_debounce", on_click=S.count_click.debounce(300)),
            rx.button("temporal", id="btn_temporal", on_click=S.count_click.temporal),
            rx.button("reset", id="btn_reset", on_click=[S.reset_log, B.clear]),
        ),
        rx.hstack(
            rx.input(id="inp_raise", on_change=S.raises_arg),
            rx.select(["a", "b"], id="sel_raise", on_change=S.raises_arg),
            rx.checkbox("chk", id="chk_raise", on_change=S.raises_arg),
            rx.form(
                rx.input(name="f1", id="form_in"),
                rx.button("submit", id="form_submit", type="submit"),
                on_submit=S.raises_arg,
            ),
        ),
        rx.hstack(
            rx.button(
                "cs+event (7794)",
                id="btn_7794",
                on_click=[
                    rx.call_script("new Promise((r) => setTimeout(() => r('slow-cb'), 3000))", callback=B.cb),
                    S.increment,
                ],
            ),
            rx.button("cb_style", id="btn_cb_style", on_click=B.cb_style),
            rx.button("Measure Viewport", id="btn_measure", on_click=ViewportState.measure),
            rx.text(ViewportState.viewport, id="viewport"),
        ),
        AwaitBox.create(label="awaitbox", id="awaitbox", on_fetch=S.load_options),
        AwaitBox.create(label="awaitbox_raise", id="awaitbox_raise", on_fetch=S.load_options_raise),
        AwaitBox.create(label="awaitbox_gen", id="awaitbox_gen", on_fetch=lambda q: S.gen_values),
        rx.box(
            AsyncSelect.create(
                load_options=S.load_options,
                default_options=True,
                instance_id="qa-select",
                input_id="qa-select-input",
                placeholder="country...",
            ),
            width="300px",
        ),
        TriggerProbe.create(
            on_plain=S.load_options,
            on_gen=lambda q: S.gen_values,
            on_raise=S.load_options_raise,
            on_throttle=S.load_options.throttle(500),
            on_debounce=S.load_options.debounce(300),
            on_temporal=S.load_options.temporal,
            on_multi=lambda q: [S.load_options(q), S.count_click],
            on_lambda=lambda q: S.ret(q),
            on_script=lambda q: rx.call_script("1+1"),
        ),
        rx.link("to other", href="/other", id="link_other"),
        rx.foreach(B.results, lambda r: rx.text(r, class_name="b_results")),
        on_mount=rx.call_script(expose_script()),
    )


def other() -> rx.Component:
    return rx.vstack(
        rx.heading("other page"),
        rx.text("B.result=", B.result, id="b_result"),
        rx.link("home", href="/", id="link_home"),
        on_mount=rx.call_script(expose_script()),
    )


app = rx.App()
app.add_page(index, route="/")
app.add_page(other, route="/other")


# findings_a2: minimal #7870 repro page, matching streams/verify/v_mini.py (#mini_ready, .mini_out) ---
class Mini(rx.State):
    outs: list[str] = []

    @rx.event
    def set_out(self, value: str):
        self.outs.append(str(value))


MINI = {
    "env": "String(env.EVENT)",
    "cookies": "String(new Cookies().get('x'))",
    "io": "String(typeof io + ':' + io.name)",
    "useeffect": "String(useEffect.name)",
    "event_name": "String(event && event.name)",
    "event_what": "String(event) + '|' + (event && event.constructor && event.constructor.name)",
    "token": "String(typeof token)",
}


def mini() -> rx.Component:
    return rx.vstack(
        rx.text("ready", id="mini_ready"),
        rx.foreach(Mini.outs, lambda o: rx.text(o, class_name="mini_out")),
        *[
            rx.button(k, id="mini_" + k, on_click=rx.call_script(js, callback=Mini.set_out))
            for k, js in MINI.items()
        ],
        rx.button("env_nocb", id="mini_env_nocb", on_click=rx.call_script("env.EVENT")),
        rx.button("cookies_nocb", id="mini_cookies_nocb", on_click=rx.call_script("new Cookies().get('x')")),
    )


app.add_page(mini, route="/mini")
