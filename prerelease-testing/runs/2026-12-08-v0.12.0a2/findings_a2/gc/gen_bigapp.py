"""Generate a large Reflex app for the #8030 compile-GC check.

usage: python3 -I gen_bigapp.py <app_dir> <n_pages> [--bad]
Each page has its own State (vars, computed var, list for rx.foreach, bool for rx.cond),
an @rx.memo component, a ComponentState instance and nested foreach/cond trees; every 10th page
is a dynamic route. --bad appends a page whose component raises at compile time.
"""

import pathlib
import sys

app_dir = pathlib.Path(sys.argv[1])
n = int(sys.argv[2])
bad = "--bad" in sys.argv
pkg = app_dir / "bigapp"
pkg.mkdir(parents=True, exist_ok=True)
(pkg / "__init__.py").write_text("")
(app_dir / "rxconfig.py").write_text(
    'import reflex as rx\n\nconfig = rx.Config(app_name="bigapp", disable_plugins=[rx.plugins.SitemapPlugin], '
    'plugins=[rx.plugins.RadixThemesPlugin()])\n'
)
out = [
    '"""Generated large app (#8030 check)."""',
    "import os",
    "import reflex as rx",
    "",
    'EXPECT = os.environ.get("EXPECT_VENV")',
    "if EXPECT:",
    '    assert f"/envs/{EXPECT}/" in rx.__file__, rx.__file__',
    "",
    "",
    "class Counter(rx.ComponentState):",
    "    count: int = 0",
    "",
    "    @rx.event",
    "    def inc(self):",
    "        self.count += 1",
    "",
    "    @classmethod",
    "    def get_component(cls, *children, **props):",
    "        return rx.hstack(rx.text(cls.count), rx.button('+', on_click=cls.inc), *children, **props)",
    "",
    "",
    "@rx.memo",
    "def badge_row(label: rx.Var[str], value: rx.Var[int]) -> rx.Component:",
    "    return rx.hstack(rx.badge(label), rx.text(value), rx.cond(value > 2, rx.text('big'), rx.text('small')))",
    "",
    "",
    "class Base(rx.State):",
    "    flag: bool = True",
    "",
    "    @rx.event",
    "    def toggle(self):",
    "        self.flag = not self.flag",
    "",
]
for i in range(n):
    dyn = i % 10 == 0
    out += [
        "",
        f"class P{i}(Base):",
        f"    name: str = 'page {i}'",
        f"    items: list[str] = [{', '.join(repr(f'it{i}-{k}') for k in range(5))}]",
        f"    rows: list[dict[str, int]] = [{{'a': {i}, 'b': 1}}, {{'a': 2, 'b': {i}}}]",
        "    show: bool = False",
        "    n: int = 0",
        "",
        "    @rx.var",
        "    def upper(self) -> str:",
        "        return self.name.upper()",
        "",
        "    @rx.event",
        "    def add(self):",
        "        self.items.append(f'new{len(self.items)}')",
        "        self.n += 1",
        "",
        "",
        f"def page{i}() -> rx.Component:",
        "    return rx.vstack(",
        f"        rx.heading(P{i}.upper, id='h'),",
        (f"        rx.text('param: ', P{i}.pid, id='pid')," if dyn else f"        rx.text('static {i}'),"),
        f"        rx.foreach(P{i}.items, lambda it, idx: rx.hstack(rx.text(idx), rx.text(it), rx.cond(idx % 2 == 0, rx.badge('even'), rx.badge('odd')))),",
        f"        rx.foreach(P{i}.rows, lambda r: badge_row(label='a', value=r['a'])),",
        f"        rx.cond(P{i}.show, rx.box(rx.text('shown'), rx.foreach(P{i}.items, rx.text)), rx.text('hidden')),",
        f"        rx.cond(P{i}.flag, Counter.create(rx.text('c{i}')), rx.spacer()),",
        f"        badge_row(label='n', value=P{i}.n),",
        f"        rx.button('add', on_click=P{i}.add, id='add'),",
        f"        rx.button('toggle', on_click=P{i}.toggle),",
        f"        rx.link('next', href='/p{(i + 1) % n}'),",
        "        rx.table.root(rx.table.body(",
        f"            rx.foreach(P{i}.rows, lambda r: rx.table.row(rx.table.cell(r['a']), rx.table.cell(r['b']))),",
        "        )),",
        "    )",
    ]
out += ["", "", "app = rx.App()"]
for i in range(n):
    route = f"/d{i}/[pid]" if i % 10 == 0 else f"/p{i}"
    out.append(f"app.add_page(page{i}, route={route!r}, title='Page {i}')")
out.append("app.add_page(page1, route='/')")
if bad:
    out += [
        "",
        "",
        "def broken() -> rx.Component:",
        "    return rx.vstack(rx.text('x'), rx.foreach(P1.n, rx.text))  # foreach over an int: compile-time error",
        "",
        "",
        "app.add_page(broken, route='/broken')",
    ]
(pkg / "bigapp.py").write_text("\n".join(out) + "\n")
print(f"wrote {pkg / 'bigapp.py'}: {n} pages, bad={bad}")
