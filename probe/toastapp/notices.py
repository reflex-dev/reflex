import functools
import reflex as rx

SAVED = rx.toast.success("Saved")
BY_KIND = {"ok": rx.toast.success, "bad": rx.toast.error}
warn = functools.partial(rx.toast.warning, duration=3000)


class Notifier:
    def __init__(self):
        self.send = rx.toast.info
