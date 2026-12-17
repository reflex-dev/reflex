"""Minimal repro: reflex-enterprise AuthPlugin (OIDC, HTTPCookie) + one page with a dynamic route arg."""
import reflex as rx
import reflex_enterprise as rxe


class PostState(rx.State):
    @rx.var
    def title(self) -> str:
        return f"post {self.pid}"


def index():
    return rx.vstack(rx.text("home"), rx.link("post 7", href="/post/7", id="lnk"))


def post():
    return rx.text(PostState.title, id="title")


app = rxe.App()
_pub = {"auth": False} if __import__("os").environ.get("DYN_AUTH", "1") == "1" else {}
app.add_page(index, route="/", **_pub)
app.add_page(post, route="/post/[pid]", **_pub)
