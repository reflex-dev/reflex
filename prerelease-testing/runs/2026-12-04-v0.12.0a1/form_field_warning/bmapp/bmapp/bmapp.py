import reflex as rx


class BookmarkState(rx.State):
    current_bookmark_title: str = "Initial title"
    submitted: str = ""

    @rx.event
    def save(self, form_data: dict):
        self.submitted = repr(sorted(form_data.items()))


def index():
    return rx.box(
        rx.form.root(
            rx.form.field(
                rx.form.label(
                    "Title",
                    size="3",
                    weight="medium",
                    text_align="left",
                ),
                rx.form.control(
                    rx.input(
                        default_value=BookmarkState.current_bookmark_title,
                        placeholder="Enter the title for this bookmark",
                        size="3",
                        id="BookmarkEditorTitle",
                        on_mount=rx.set_focus("BookmarkEditorTitle"),
                    ),
                    as_child=True,
                ),
                name="BookmarkTitle",
                width="100%",
            ),
            rx.form.submit(rx.button("Save", id="save")),
            on_submit=BookmarkState.save,
        ),
        rx.text(BookmarkState.submitted, id="submitted"),
    )


app = rx.App()
app.add_page(index)
