import os

import reflex as rx
from reflex.vars.base import Var, VarData

assert f"/envs/{os.environ.get('EXPECT_VENV', 'new')}/" in rx.__file__, rx.__file__
SC = os.environ.get("SCENARIO", "ref")


class S(rx.State):
    key: str = "a"
    show: bool = False
    text: str = "hello"

    @rx.event
    def set_text(self, v: str):
        self.text = v

    @rx.event
    def toggle(self):
        self.show = not self.show


def probe_hook(target_id: str, out_id: str) -> Var:
    """A custom hook that reads rx.vars.ref(target).current on every render and in an interval."""
    r = rx.vars.ref(target_id)
    js = (
        f"useEffect(() => {{ const tick = () => {{ const el = {r}.current; const o = document.getElementById({out_id!r}); "
        f"if (o) o.textContent = el ? (el.tagName + ':' + (el.id || '')) : 'null'; }}; tick(); "
        f"const h = setInterval(tick, 200); return () => clearInterval(h); }}, []);"
    )
    return Var(_js_expr=js, _var_data=VarData.merge(r._get_all_var_data(), VarData(imports={"react": ["useEffect"]})))


class RefProbe(rx.Fragment):
    target: str = ""
    out: str = ""

    @classmethod
    def create(cls, *children, target: str, out: str):
        c = super().create(*children)
        c._probe = (target, out)
        return c

    def add_hooks(self):
        t, o = self._probe
        return [probe_hook(t, o)]


if SC == "ref":
  @rx.memo
  def memo_probe(label: rx.Var[str]) -> rx.Component:
      return RefProbe.create(rx.text(label), target="late-input", out="out-memo")


def ref_page():
    return rx.vstack(
        rx.input(id="my-input", default_value="x"),
        rx.input(id="stateful-input", value=S.text, on_change=S.set_text),
        RefProbe.create(target="my-input", out="out-static"),
        RefProbe.create(target="stateful-input", out="out-stateful"),
        RefProbe.create(target="late-input", out="out-late"),
        RefProbe.create(target="never-there", out="out-never"),
        memo_probe(label="m"),
        rx.text("", id="out-static"),
        rx.text("", id="out-stateful"),
        rx.text("", id="out-late"),
        rx.text("", id="out-never"),
        rx.text("", id="out-memo"),
        rx.button("toggle", id="toggle", on_click=S.toggle),
        rx.cond(S.show, rx.input(id="late-input", default_value="late")),
        rx.text(str(rx.vars.ref("my-input")), id="js-repr"),
    )


def other():
    return rx.link("back", href="/", id="back")


app = rx.App()
if SC == "ref":
    app.add_page(ref_page, route="/")
    app.add_page(other, route="/other")
elif SC == "mapping":
    LABELS = {"a": "Alpha", "b": "Beta"}
    app.add_page(lambda: rx.text(LABELS[S.key]), route="/")
elif SC == "mapping_ok":
    LABELS = {"a": "Alpha", "b": "Beta"}
    app.add_page(lambda: rx.text(rx.Var.create(LABELS)[S.key]), route="/")
elif SC == "list_index":
    ITEMS = ["x", "y"]
    app.add_page(lambda: rx.text(ITEMS[S.key.length()]), route="/")
elif SC == "mapping_in_foreach":
    LABELS = {"a": "Alpha", "b": "Beta"}
    class S2(rx.State):
        keys: list[str] = ["a", "b"]
    app.add_page(lambda: rx.foreach(S2.keys, lambda k: rx.text(LABELS[k])), route="/")

if SC in ("ref", "memokey"):
    LABELS2 = {"a": "Alpha", "b": "Beta"}

    @rx.memo
    def label_of(labels: rx.Var[dict[str, str]], key: rx.Var[str]) -> rx.Component:
        return rx.text(labels[key], id="memo-map")

    @rx.memo
    def label_of2(labels: rx.Var[dict[str, str]], which: rx.Var[str]) -> rx.Component:
        return rx.text(labels[which], id="memo-map2")

    class K(rx.State):
        k: str = "a"

        @rx.event
        def flip(self):
            self.k = "b" if self.k == "a" else "a"

    if SC == "memokey":
        app.add_page(lambda: rx.text("x"), route="/")
    app.add_page(lambda: rx.vstack(label_of(labels=LABELS2, key=K.k), label_of2(labels=LABELS2, which=K.k), rx.button("flip", id="flip", on_click=K.flip)), route="/memo-map")
