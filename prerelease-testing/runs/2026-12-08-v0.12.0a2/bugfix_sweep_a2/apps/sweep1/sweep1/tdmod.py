from __future__ import annotations

from typing import Generic, NotRequired, TypedDict, TypeVar

import reflex as rx

T = TypeVar("T")


class P(TypedDict, Generic[T]):
    a: T
    b: str


class Opt(TypedDict):
    req: int
    extra: NotRequired[str]


class TDState(rx.State):
    p: P[int] = {"a": 1, "b": "x"}
    ps: P[str] = {"a": "s", "b": "y"}
    opt: Opt = {"req": 1}

    @rx.event
    def assign(self):
        self.ps = {"a": "new", "b": "z"}
        self.p = {"a": 42, "b": "q"}
        self.opt = {"req": 2}
