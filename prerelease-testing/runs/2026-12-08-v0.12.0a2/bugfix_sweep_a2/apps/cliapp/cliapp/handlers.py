from __future__ import annotations

import functools

import reflex as rx


class AppError(Exception):
    """An application-defined exception."""


def logged(fn):
    @functools.wraps(fn)
    def inner(*args, **kwargs):
        print("HANDLER-WRAPPER-CALLED", fn.__name__, flush=True)
        return fn(*args, **kwargs)

    return inner


@logged
def backend_handler(exception: AppError) -> rx.event.EventSpec | None:
    print(f"BACKEND-HANDLER {type(exception).__name__}: {exception}", flush=True)
    return rx.toast.error(f"handled: {exception}")


def frontend_handler(exception: AppError) -> None:
    print(f"FRONTEND-HANDLER {exception}", flush=True)
