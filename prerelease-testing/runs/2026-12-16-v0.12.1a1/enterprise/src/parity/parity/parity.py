"""parity: the same handler driven over the websocket, rxe's REST event API and MCP records what it sees in router."""

import reflex as rx


def _upload_url() -> str:
    try:
        v = rx.get_upload_url("f.txt")
        return str(v._decode()) if hasattr(v, "_decode") else f"<{type(v).__name__}> {v}"
    except Exception as e:  # noqa: BLE001
        return f"<error {type(e).__name__}: {e}>"


class ParityState(rx.State):
    """Records the router view of every probe call."""

    seen: list[dict] = []
    count: int = 0

    @rx.event
    def probe(self, tag: str = "ws"):
        """Record what this event sees in self.router.

        Args:
            tag: Which surface called it.
        """
        s = self.router.session
        h = self.router.headers
        raw = dict(h.raw_headers) if h.raw_headers else {}
        self.count += 1
        self.seen = [
            *self.seen,
            {
                "tag": tag,
                "client_token_len": len(s.client_token),
                "session_id_len": len(s.session_id),
                "client_ip": s.client_ip,
                "backend_url": getattr(s, "backend_url", "<absent on this version>"),
                "url": str(self.router.url),
                "header_keys": sorted(raw),
                "cookie_header": "cookie" in raw,
                "authorization_header": "authorization" in raw,
            },
        ]

    @rx.event
    def dl(self):
        """Return a download of an upload url (resolved by the backend on 0.12.1a1)."""
        return rx.download(url=rx.get_upload_url("f.txt"), filename="f.txt")

    @rx.var
    def doubled(self) -> int:
        """Twice the count."""
        return self.count * 2


def index():
    return rx.vstack(
        rx.heading("parity"),
        rx.text("count: ", rx.text.span(ParityState.count, id="count")),
        rx.button("probe", on_click=ParityState.probe("ws"), id="probe"),
        rx.button("dl", on_click=ParityState.dl, id="dl"),
        rx.el.pre(ParityState.seen.to_string(), id="seen"),
    )


import reflex_enterprise as rxe

app = rxe.App()
app.add_page(index)
