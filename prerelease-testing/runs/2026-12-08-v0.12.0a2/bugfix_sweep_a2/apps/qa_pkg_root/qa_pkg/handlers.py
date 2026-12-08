"""Simulates an installed package's state: lives outside the app root (on PYTHONPATH)."""

import time

import reflex as rx


class PkgState(rx.State):
    pkg_calls: int = 0

    @rx.event
    def pkg_block(self):
        time.sleep(0.5)
        self.pkg_calls += 1
