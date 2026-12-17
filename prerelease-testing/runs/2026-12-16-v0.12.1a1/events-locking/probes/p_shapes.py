"""#8271 / #8078: which handler shapes are accepted on pointer triggers, and what payload they compile to.

Run: EXPECT_VENV=new $SB/envs/new/bin/python p_shapes.py > out/shapes-new.txt ; same with prev ; diff.
One line per shape: <name>: OK <compiled trigger>   or   <name>: ERR <ExcType>: <message>
"""
import os, re, sys, warnings
from typing import Any, TypedDict

os.environ.setdefault("REFLEX_TELEMETRY_ENABLED", "false")
import reflex as rx

assert f"/envs/{os.environ.get('EXPECT_VENV', 'new')}/" in rx.__file__, rx.__file__
ev = rx.event


class OldPtr(TypedDict):
    """A user's own copy of the 0.12.0 pointer event fields (no `detail`)."""

    client_x: int
    client_y: int
    alt_key: bool


class St(rx.State):
    count: int = 0
    last: str = ""

    @rx.event
    def noarg(self): ...
    @rx.event
    def onearg(self, e: dict): ...
    @rx.event
    def onearg_any(self, e: dict[str, Any]): ...
    @rx.event
    def onearg_int(self, e: dict[str, int]): ...
    @rx.event
    def typed(self, e: rx.event.PointerEventInfo): ...
    @rx.event
    def typed_mouse(self, e: rx.event.MouseEventInfo): ...
    @rx.event
    def typed_old(self, e: OldPtr): ...
    @rx.event
    def untyped(self, e): ...
    @rx.event
    def with_val(self, v: int): ...
    @rx.event
    def with_str(self, v: str): ...
    @rx.event
    def two(self, a: str, e: dict): ...
    @rx.event
    def two_typed(self, a: str, e: rx.event.PointerEventInfo): ...
    @rx.event
    def kw(self, a: str, b: int = 3): ...
    @rx.event
    def defaults(self, x: int = 0, y: int = 0): ...
    @rx.event
    def flag(self, on: bool = False): ...
    @rx.event
    def three(self, a: int, b: int, c: int): ...
    @rx.event
    def recv(self, value: str): ...
    @rx.event
    def relay(self, cb: rx.event.EventCallback[str]): ...
    @rx.event
    def relay_untyped(self, cb): ...
    @rx.event
    def relay_dict(self, cb: dict): ...
    @rx.event
    def relay_any(self, cb: Any): ...
    @rx.event
    def relay_spec(self, cb: rx.event.EventSpec): ...
    @rx.event(background=True)
    async def bg(self): ...
    @rx.event(background=True)
    async def bg_arg(self, e: dict): ...


def norm(s):
    if not isinstance(s, (str, Exception)):
        try:
            s = rx.vars.LiteralVar.create(s)
        except Exception as e:
            s = f"<unrenderable {type(e).__name__}> {s}"
    return re.sub(r" at 0x[0-9a-f]+", "", re.sub(r"\s+", " ", str(s)))


SHAPES = {
    "noarg": lambda: St.noarg,
    "onearg_dict": lambda: St.onearg,
    "onearg_dict_any": lambda: St.onearg_any,
    "onearg_dict_int": lambda: St.onearg_int,
    "typed_pointer": lambda: St.typed,
    "typed_mouse": lambda: St.typed_mouse,
    "typed_user_typeddict_without_detail": lambda: St.typed_old,
    "untyped": lambda: St.untyped,
    "with_val_call": lambda: St.with_val(5),
    "with_val_uncalled(int gets event)": lambda: St.with_val,
    "with_str_uncalled": lambda: St.with_str,
    "lambda0": lambda: (lambda: St.with_val(5)),
    "lambda1_forward": lambda: (lambda e: St.onearg(e)),
    "lambda1_field": lambda: (lambda e: St.with_val(e.client_x)),
    "lambda1_item": lambda: (lambda e: St.with_val(e["client_x"])),
    "lambda1_detail": lambda: (lambda e: St.with_val(e["detail"])),
    "lambda2": lambda: (lambda e, x: St.with_val(5)),
    "lambda_star": lambda: (lambda *a: St.with_val(5)),
    "chain_list": lambda: [St.noarg, St.with_val(2)],
    "partial_pos": lambda: St.two("x"),
    "partial_pos_typed": lambda: St.two_typed("x"),
    "partial_kw_first": lambda: St.kw(a="x"),
    "partial_kw_second": lambda: St.kw(b=7),
    "partial_kw_both": lambda: St.kw(a="x", b=7),
    "defaults_uncalled": lambda: St.defaults,
    "defaults_kw_y": lambda: St.defaults(y=2),
    "defaults_kw_x": lambda: St.defaults(x=2),
    "defaults_call_empty": lambda: St.defaults(),
    "flag_uncalled": lambda: St.flag,
    "three_kw_middle": lambda: St.three(b=2),
    "three_kw_last_two": lambda: St.three(b=2, c=3),
    "three_pos_then_kw": lambda: St.three(1, c=3),
    "stop_propagation": lambda: St.noarg.stop_propagation,
    "prevent_default_onearg": lambda: St.onearg.prevent_default,
    "throttle": lambda: St.noarg.throttle(500),
    "debounce": lambda: St.onearg.debounce(100),
    "call_script_cb": lambda: rx.call_script("1+1", callback=St.with_val),
    "call_script_cb_recv": lambda: rx.call_script("'a'", callback=St.recv),
    "console_log": lambda: rx.console_log("hi"),
    "redirect": lambda: rx.redirect("/x"),
    "toast": lambda: rx.toast("hi"),
    "set_clipboard": lambda: rx.set_clipboard("hi"),
    "setvar": lambda: St.setvar("count", 3),
    "background": lambda: St.bg,
    "background_arg": lambda: St.bg_arg,
    # 8078
    "relay_called_handler": lambda: St.relay(St.recv),
    "relay_called_partial": lambda: St.relay(St.two("x")),
    "relay_untyped_handler": lambda: St.relay_untyped(St.recv),
    "relay_dict_handler": lambda: St.relay_dict(St.recv),
    "relay_any_handler": lambda: St.relay_any(St.recv),
    "relay_spec_handler": lambda: St.relay_spec(St.recv),
    "relay_called_spec": lambda: St.relay(St.recv("fixed")),
    "relay_uncalled(event as cb?)": lambda: St.relay,
    "relay_lambda": lambda: St.relay(lambda v: St.recv(v)),
    "relay_bg": lambda: St.relay(St.bg),
    "relay_client_event": lambda: St.relay(rx.console_log("x")),
    "relay_handler_wrong_arity": lambda: St.relay(St.three),
}

TRIGGERS = ["on_click", "on_double_click", "on_context_menu", "on_mouse_down", "on_mouse_enter", "on_pointer_down"]


def try_shape(trigger, name, mk):
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        try:
            comp = rx.el.div("x", **{trigger: mk()})
            out = "OK " + norm(comp.event_triggers[trigger])
        except Exception as e:
            out = f"ERR {type(e).__name__}: {norm(e)[:400]}"
    ws = "".join(f" [warn {x.category.__name__}: {norm(x.message)[:160]}]" for x in w)
    print(f"{trigger}/{name}: {out}{ws}")


for name, mk in SHAPES.items():
    try_shape("on_click", name, mk)
for trig in TRIGGERS[1:]:
    for name in ["noarg", "onearg_dict", "typed_pointer", "with_val_call", "lambda1_forward", "partial_pos"]:
        try_shape(trig, name, SHAPES[name])

# other components' click triggers
for cname, mk in {
    "rx.button": lambda h: rx.button("b", on_click=h),
    "rx.box": lambda h: rx.box("b", on_click=h),
    "rx.link": lambda h: rx.link("b", href="#", on_click=h),
    "rx.icon_button": lambda h: rx.icon_button("plus", on_click=h),
    "rx.checkbox": lambda h: rx.checkbox("b", on_click=h),
    "rx.badge": lambda h: rx.badge("b", on_click=h),
    "rx.image": lambda h: rx.image(src="/x.png", on_click=h),
    "rx.el.tr": lambda h: rx.el.tr(rx.el.td("x"), on_click=h),
    "rx.table.row": lambda h: rx.table.row(rx.table.cell("x"), on_click=h),
    "rx.card": lambda h: rx.card("x", on_click=h),
    "rx.dropdown_menu.item": lambda h: rx.dropdown_menu.item("x", on_click=h),
    "rx.menu.item_select": lambda h: rx.dropdown_menu.item("x", on_select=h),
    "rx.tabs.trigger": lambda h: rx.tabs.trigger("x", value="a", on_click=h),
    "rx.dialog.close>button": lambda h: rx.dialog.close(rx.button("x", on_click=h)),
}.items():
    for hname in ["noarg", "onearg_dict", "typed_pointer", "lambda1_forward", "partial_pos"]:
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            try:
                comp = mk(SHAPES[hname]())
                trig = "on_select" if "select" in cname else "on_click"
                # find the component carrying the trigger
                stack = [comp]
                found = None
                while stack:
                    c = stack.pop()
                    if trig in getattr(c, "event_triggers", {}):
                        found = c
                        break
                    stack.extend(getattr(c, "children", []))
                out = "OK " + (norm(found.event_triggers[trig]) if found else "<no trigger found>")
            except Exception as e:
                out = f"ERR {type(e).__name__}: {norm(e)[:300]}"
        print(f"{cname}/{hname}: {out}")


# rx.memo with event handler props
def memo_case(name, fn):
    try:
        print(f"memo/{name}: OK {norm(fn())[:600]}")
    except Exception as e:
        print(f"memo/{name}: ERR {type(e).__name__}: {norm(e)[:400]}")


@rx.memo
def btn_noargs(label: rx.Var[str], on_press: rx.EventHandler[rx.event.no_args_event_spec]) -> rx.Component:
    return rx.button(label, on_click=on_press)


@rx.memo
def btn_passthrough(label: rx.Var[str], on_press: rx.EventHandler[rx.event.passthrough_event_spec(str)]) -> rx.Component:
    return rx.button(label, on_click=on_press(label))


def mk_btn_pointer():
    @rx.memo
    def btn_pointer(label: rx.Var[str], on_press: rx.EventHandler[rx.event.pointer_event_spec]) -> rx.Component:
        return rx.button(label, on_click=on_press)

    return btn_pointer


memo_case("noargs<-noarg", lambda: btn_noargs(label="a", on_press=St.noarg).render())
memo_case("noargs<-with_val_call", lambda: btn_noargs(label="a", on_press=St.with_val(1)).render())
memo_case("noargs<-onearg", lambda: btn_noargs(label="a", on_press=St.onearg).render())
memo_case("passthrough<-recv", lambda: btn_passthrough(label="a", on_press=St.recv).render())
memo_case("pointer<-onearg", lambda: mk_btn_pointer()(label="a", on_press=St.onearg).render())
memo_case("pointer<-typed", lambda: mk_btn_pointer()(label="a", on_press=St.typed).render())
memo_case("pointer<-noarg", lambda: mk_btn_pointer()(label="a", on_press=St.noarg).render())


# a custom component overriding on_click's spec
class MyDiv(rx.el.Div):
    on_click: rx.EventHandler[rx.event.no_args_event_spec]


class MyDiv2(rx.el.Div):
    on_click: rx.EventHandler[rx.event.passthrough_event_spec(dict)]


for nm, cls in [("MyDiv(no_args)", MyDiv), ("MyDiv2(passthrough dict)", MyDiv2)]:
    for hname in ["noarg", "onearg_dict", "typed_pointer"]:
        try:
            c = cls.create("x", on_click=SHAPES[hname]())
            print(f"custom/{nm}/{hname}: OK {norm(c.event_triggers['on_click'])}")
        except Exception as e:
            print(f"custom/{nm}/{hname}: ERR {type(e).__name__}: {norm(e)[:300]}")

# the public names of the event types
for n in ["PointerEventInfo", "MouseEventInfo", "JavascriptPointerEvent", "JavascriptMouseEvent", "pointer_event_spec", "EventCallback", "KeyInputInfo"]:
    o = getattr(rx.event, n, None)
    print(f"name/rx.event.{n}: {'present' if o is not None else 'MISSING'} {getattr(o, '__annotations__', '')}")
print("name/rx.get_token_manager:", hasattr(rx, "get_token_manager"))
