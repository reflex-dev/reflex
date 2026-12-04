"""#7905: a 0.11-style app: a DB-backed computed var with initial_value=None, read by another computed var."""

import reflex as rx


class Profile(rx.State):
    user_id: int = 1

    @rx.var(initial_value=None)
    def display_name(self) -> str:
        # stands in for a DB lookup that must not run at compile time
        return f"user-{self.user_id}"

    @rx.var
    def shout(self) -> str:
        return self.display_name.upper()


class Feed(rx.State):
    @rx.var(initial_value=[])
    def posts(self) -> list[str]:
        return ["a", "b"]

    @rx.var
    def first_post(self) -> str:
        return self.posts[0]


def index():
    return rx.vstack(rx.text(Profile.shout), rx.text(Feed.first_post))


app = rx.App()
app.add_page(index)
