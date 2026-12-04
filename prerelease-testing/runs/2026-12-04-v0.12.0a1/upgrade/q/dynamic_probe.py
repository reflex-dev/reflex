"""@rx.dynamic deprecation text (#8079). Usage: <venv>/bin/python -I dynamic_probe.py <venv-name>"""
import sys
import warnings

import reflex as rx

assert f"/envs/{sys.argv[1]}/" in rx.__file__, rx.__file__
warnings.simplefilter("always")


class St(rx.State):
    n: int = 1


@rx.dynamic
def dyn(state: St):
    return rx.text(f"n={state.n}")


print("defined ok:", callable(dyn))
