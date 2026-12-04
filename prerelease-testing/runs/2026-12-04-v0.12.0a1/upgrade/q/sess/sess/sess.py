"""STATE-20/21 probe: a counter + a list + a substate, saved by 0.11.0, read after the in-place upgrade."""

import reflex as rx


class S(rx.State):
    count: int = 0
    items: list[str] = []

    @rx.event
    def inc(self):
        self.count += 1
        self.items.append(f"i{self.count}")


class Sub(S):
    note: str = ""

    @rx.event
    def set_note_qa(self, v: str):
        self.note = v


def index():
    return rx.vstack(
        rx.heading("sess probe"),
        rx.text(S.count, id="count"),
        rx.text(S.items.join(","), id="items"),
        rx.text(Sub.note, id="note"),
        rx.text(S.router.session.client_token, id="tok"),
        rx.button("inc", id="inc", on_click=S.inc),
        rx.input(id="note-in", on_blur=Sub.set_note_qa),
    )


app = rx.App()
app.add_page(index)
