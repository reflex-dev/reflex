import reflex as rx
from reflex_base.vars.base import Var, LiteralVar

class S(rx.State):
    h: str = ""
    items: list[str] = []
    d: dict[str, str] = {}
    flag: bool = False
    @rx.var
    def comp(self) -> rx.Component:
        return rx.html(self.h)
    @rx.var
    def mdcomp(self) -> rx.Component:
        return rx.markdown(self.h)

def san(c):
    r = str(c.render() if hasattr(c,'render') else c)
    return ("DOMPurify" in r) or ("rehypeSanitize" in r)

cases = {
 "state": lambda: rx.html(S.h),
 "fstring": lambda: rx.html(f"<b>{S.h}</b>"),
 "concat": lambda: rx.html("<b>" + S.h),
 "cond": lambda: rx.html(rx.cond(S.flag, "<b>a</b>", S.h)),
 "cond-literal-only": lambda: rx.html(rx.cond(S.flag, "<b>a</b>", "<i>b</i>")),
 "match": lambda: rx.html(rx.match(S.flag, (True, S.h), "x")),
 "literal": lambda: rx.html("<b>x</b>"),
 "Var(js_expr)": lambda: rx.html(Var("window.location.hash", _var_type=str)),
 "LiteralVar.create(str w/ state)": lambda: rx.html(LiteralVar.create(f"a{S.h}")),
 "literal array join": lambda: rx.html(Var.create([S.h, "x"]).join("")),
 "dict item": lambda: rx.html(S.d["k"]),
 "to(str)": lambda: rx.html(S.h.to(str)),
 "localstorage": None,
 "md state": lambda: rx.markdown(S.h),
 "md fstring": lambda: rx.markdown(f"# {S.h}"),
 "md literal": lambda: rx.markdown("# x"),
 "md use_raw var": lambda: rx.markdown(S.h, use_raw=S.flag),
 "md use_raw False": lambda: rx.markdown(S.h, use_raw=False),
 "md cond": lambda: rx.markdown(rx.cond(S.flag, S.h, "x")),
 "foreach html": lambda: rx.foreach(S.items, lambda i: rx.html(i)),
 "foreach md": lambda: rx.foreach(S.items, lambda i: rx.markdown(i)),
}
for k, f in cases.items():
    if not f: continue
    try:
        c = f()
        print(f"{k:35s} sanitized={san(c)}")
    except Exception as e:
        print(k, "ERR", type(e).__name__, e)

print(str(rx.html(f"<b>{S.h}</b>").render())[:400])
print(str(rx.markdown(S.h).render())[:1500])
# dynamic component
s = S(); s.h = "<img src=x onerror=alert(1)>"
v = s.comp
from reflex_base.utils import format
import json
d = s.dict()
print(json.dumps({k:v for k,v in d.items()}, default=str)[:3000])
