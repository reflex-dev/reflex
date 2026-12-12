"""A stateful app of plain elements that sends no toast."""

import reflex as rx

import elements


class SignupState(rx.State):
    """A sign-up form and the count of sign-ups."""

    email: str = ""
    signups: int = 0

    @rx.event
    def set_email(self, value: str):
        """Keep what was typed.

        Args:
            value: The email address.
        """
        self.email = value

    @rx.event
    def sign_up(self):
        """Count a sign-up and clear the field."""
        self.signups += 1
        self.email = ""


def index() -> rx.Component:
    """The landing page with a sign-up form.

    Returns:
        The page.
    """
    return elements.landing(
        rx.el.input(
            value=SignupState.email,
            on_change=SignupState.set_email,
            placeholder="you@example.com",
            type="email",
        ),
        rx.el.button("Sign up", on_click=SignupState.sign_up),
        rx.el.p(SignupState.signups, " people signed up"),
    )


app = rx.App()
app.add_page(index, route="/", title="Acme")
