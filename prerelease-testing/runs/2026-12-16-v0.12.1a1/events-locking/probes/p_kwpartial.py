"""#8078 "An event partially applied by keyword now receives trigger arguments in its unbound parameters":
existing 0.12.0 usages whose meaning changes. Prints the compiled on_change payload per shape, or the compile error."""
import os, re
import reflex as rx

assert f"/envs/{os.environ.get('EXPECT_VENV', 'new')}/" in rx.__file__, rx.__file__


class K(rx.State):
    @rx.event
    def h(self, idx: int = 0, value: str = "", flag: bool = False): ...
    @rx.event
    def h2(self, value: str = "", flag: bool = False): ...
    @rx.event
    def h3(self, prefix: str = "p", value: str = "", suffix: str = "s"): ...
    @rx.event
    def set_field(self, name: str, value: str): ...
    @rx.event
    def row(self, row_id: int, value: str, extra: str = ""): ...


def show(name, mk):
    try:
        c = rx.input(on_change=mk())
        js = re.sub(r"\s+", " ", str(rx.vars.LiteralVar.create(c.event_triggers["on_change"])))
        m = re.search(r'ReflexEvent\("[^"]+", (\(\{.*?\}\)), \(\{', js)
        print(f"{name:42} OK  payload={m.group(1) if m else js[:200]}")
    except Exception as e:
        print(f"{name:42} ERR {type(e).__name__}: {str(e)[:170]}")


show("h(flag=True)  [idx:int, value:str, flag]", lambda: K.h(flag=True))
show("h(idx=3)", lambda: K.h(idx=3))
show("h(value='v')", lambda: K.h(value="v"))
show("h2(flag=True)", lambda: K.h2(flag=True))
show("h3(suffix='!') [prefix, value, suffix]", lambda: K.h3(suffix="!"))
show("h3(prefix='>')", lambda: K.h3(prefix=">"))
show("h3(prefix='>', suffix='!')", lambda: K.h3(prefix=">", suffix="!"))
show("set_field(name='email')", lambda: K.set_field(name="email"))
show("set_field('email')", lambda: K.set_field("email"))
show("row(extra='x')", lambda: K.row(extra="x"))
show("row(1, extra='x')", lambda: K.row(1, extra="x"))
show("row(row_id=1, extra='x')", lambda: K.row(row_id=1, extra="x"))
