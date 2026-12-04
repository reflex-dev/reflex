"""Baseline: a computed var whose getter raises at compile, no initial_value (0.11 error shape)."""
import reflex as rx


class Feed(rx.State):
    posts: list[str] = []

    @rx.var
    def first_post(self) -> str:
        return self.posts[0]


def index():
    return rx.text(Feed.first_post)


app = rx.App()
app.add_page(index)
