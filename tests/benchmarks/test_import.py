import importlib
import sys

from pytest_codspeed import BenchmarkFixture


def _is_wiped(name: str) -> bool:
    top = name.partition(".")[0]
    return top.startswith("reflex") or top == "rich"


def _wipe_reflex_modules():
    # Drop every reflex workspace module (and rich, which must stay lazy) so
    # each round measures a cold `import reflex`.
    for name in list(sys.modules):
        if _is_wiped(name):
            del sys.modules[name]


def test_import_reflex(benchmark: BenchmarkFixture):
    # Put back only the wiped modules. Another module the cold import loaded may
    # already be bound into an older one (a lazy import), and importing it again
    # would create a second copy, with its own classes.
    saved = {name: module for name, module in sys.modules.items() if _is_wiped(name)}
    try:

        def cold_import():
            _wipe_reflex_modules()
            importlib.import_module("reflex")

        benchmark(cold_import)
    finally:
        _wipe_reflex_modules()
        sys.modules.update(saved)
