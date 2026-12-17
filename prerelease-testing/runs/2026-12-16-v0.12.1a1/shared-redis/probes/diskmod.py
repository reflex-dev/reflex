import reflex as rx
assert "/envs/" in rx.__file__, rx.__file__


class Big(rx.State):
    gen: int = -1
    blob: list[str] = []


class Small(rx.State):
    gen: int = -1
