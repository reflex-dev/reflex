import reflex as rx


def load_user_from_db():
    raise RuntimeError("no db at compile time")


class ProfileState(rx.State):
    @rx.var(initial_value="")
    def display_name(self) -> str:
        return load_user_from_db().name

    @rx.var
    def greeting(self) -> str:
        return self.display_name.upper()  # Fails to compile: None has no upper().


def index():
    return rx.text(ProfileState.greeting)


app = rx.App()
app.add_page(index)


@rx.dynamic
def dyn(state: ProfileState):
    return rx.text(state.greeting)
