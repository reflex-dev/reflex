

# --- verifier addition: minimal #7870 repro page (appended by the streams verifier) ---
class Mini(rx.State):
    out: str = "none"

    @rx.event
    def set_out(self, value: str):
        self.out = str(value)


MINI = {
    "env": "String(env.EVENT)",
    "cookies": "String(new Cookies().get('x'))",
    "io": "String(typeof io + ':' + io.name)",
    "useeffect": "String(useEffect.name)",
    "event_name": "String(event && event.name)",
    "event_what": "String(event) + '|' + (event && event.constructor && event.constructor.name)",
    "token": "String(typeof token)",
}


def mini() -> rx.Component:
    return rx.vstack(
        rx.text(Mini.out, id="mini_out"),
        *[
            rx.button(k, id="mini_" + k, on_click=rx.call_script(js, callback=Mini.set_out))
            for k, js in MINI.items()
        ],
        # exact minimal repro from the report: no callback
        rx.button("env_nocb", id="mini_env_nocb", on_click=rx.call_script("env.EVENT")),
        rx.button("cookies_nocb", id="mini_cookies_nocb", on_click=rx.call_script("new Cookies().get('x')")),
    )


app.add_page(mini, route="/mini")
