"""Routing / prerender probe: static pages, dynamic route, splat route, 404, on_load."""

import reflex as rx


class RS(rx.State):
    loads: list[str] = []

    @rx.var
    def loads_str(self) -> str:
        return ",".join(self.loads)

    @rx.var
    def params_str(self) -> str:
        return repr(sorted(self.router.page.params.items()))

    @rx.event
    def load_index(self):
        self.loads.append("index")

    @rx.event
    def load_post(self):
        self.loads.append(f"post:{self.router.page.params.get('pid')}")

    @rx.event
    def load_files(self):
        self.loads.append(f"files:{self.router.page.params.get('splat')}")

    @rx.event
    def clear(self):
        self.loads = []


def layout(*children) -> rx.Component:
    return rx.vstack(
        rx.hstack(
            rx.link("Home", href="/", id="nav-home"),
            rx.link("About", href="/about", id="nav-about"),
            rx.link("Post 1", href="/post/1", id="nav-p1"),
            rx.link("Post abc", href="/post/abc", id="nav-pabc"),
            rx.link("Files", href="/files/a/b/c", id="nav-files"),
            rx.link("Missing", href="/missing/page", id="nav-missing"),
        ),
        rx.text("loads=", RS.loads_str, id="loads"),
        rx.text("params=", RS.params_str, id="params"),
        rx.button("clear", on_click=RS.clear, id="clear"),
        *children,
    )


def index() -> rx.Component:
    return layout(rx.heading("Index page", id="title"))


def about() -> rx.Component:
    return layout(rx.heading("About page", id="title"))


def post() -> rx.Component:
    return layout(
        rx.heading("Post page", id="title"),
        rx.text("pid=", rx.State.pid, id="pid"),  # type: ignore[attr-defined]
    )


def files() -> rx.Component:
    return layout(rx.heading("Files page", id="title"))


app = rx.App()
app.add_page(index, on_load=RS.load_index)
app.add_page(about)
app.add_page(post, route="/post/[pid]", on_load=RS.load_post)
app.add_page(files, route="/files/[[...splat]]", on_load=RS.load_files)
