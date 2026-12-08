import reflex as rx

from .handlers import backend_handler, frontend_handler

SHARED_LOGO = rx.asset("icons/logo.svg", shared=True)


class State(rx.State):
    n: int = 0

    @rx.event
    def boom(self):
        raise ValueError("boom-from-handler")


def index():
    return rx.vstack(
        rx.heading("cliapp index", id="heading"),
        rx.text(State.n, id="n"),
        rx.text(State.router.session.client_ip, id="ip"),
        rx.button("boom", id="boom", on_click=State.boom),
        rx.image(src=SHARED_LOGO, id="logo", width="32px"),
        rx.box("styled", id="styled", class_name="qa-styled"),
    )


def about():
    return rx.text("about page v3", id="about")


app = rx.App(
    stylesheets=[rx.asset("styles/main.css")],
    backend_exception_handler=backend_handler,
    frontend_exception_handler=frontend_handler,
)
app.add_page(index)
app.add_page(about, route="/about")

from reflex_base.utils import console as _qa_console  # noqa: E402
import os as _qa_os  # noqa: E402

_qa_console.info(f"QA-APP-INFO-LINE REFLEX_LOGLEVEL={_qa_os.environ.get('REFLEX_LOGLEVEL')}")
_qa_console.warn("QA-APP-WARN-LINE")
