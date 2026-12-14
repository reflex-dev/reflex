"""Measure compiler work without network, frontend installation or process startup."""

import json
import multiprocessing
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import median
from time import perf_counter_ns

import pytest
from reflex_base.plugins import compiler as base_compiler

from reflex.compiler import disk_cache
from tests.compiler_project import compiler_project


def _source(count: int, single: int, shared: int, backend: int) -> str:
    """Generate an app with a shared component on half the routes.

    Args:
        count: Total user pages.
        single: First page version.
        shared: Shared component version.
        backend: Event handler version.

    Returns:
        Executable application source.
    """
    source = f"""import reflex as rx
calls = []
class Counter(rx.State):
    value: int = 0
    @rx.event
    def increment(self):
        self.value += {backend}

def banner():
    return rx.el.span("shared-{shared}")

app = rx.App()
"""
    for i in range(count):
        event = ", on_click=Counter.increment" if i == 0 else ""
        extra = "banner()" if i % 2 == 0 else '"plain"'
        source += f"""
def page_{i}():
    calls.append("{i}")
    return rx.el.div("page-{i}-{single if i == 0 else 0}", {extra}{event})

app.add_page(page_{i}, route="/p{i}")
"""
    return source


def _measure(
    root: Path, count: int, rounds: int, cache: bool
) -> tuple[dict[str, list[float]], dict[str, int]]:
    """Run one warm interpreter with a fixed tracking mode.

    Args:
        root: Isolated application directory.
        count: Number of user pages.
        rounds: Samples per scenario.
        cache: Whether to measure incremental compilation.

    Returns:
        Elapsed milliseconds and page evaluation counts per scenario.
    """
    root.mkdir()
    all_pages = list(map(str, range(count)))
    scenarios = (
        [
            ("cold", 0, 0, 1, all_pages),
            ("unchanged", 0, 0, 1, []),
            ("single", 1, 0, 1, ["0"]),
            ("shared", 1, 1, 1, all_pages[::2]),
            ("backend", 1, 1, 2, []),
        ]
        if cache
        else [("clean", 0, 0, 1, all_pages)]
    )
    timings: dict[str, list[float]] = {}
    evaluations: dict[str, int] = {}
    with pytest.MonkeyPatch.context() as patch:
        build = compiler_project(root, patch)
        source = root / "differential.py"
        source.write_text(_source(count, 0, 0, 1))
        build(root / "warmup", cache=cache)
        assert (base_compiler.page_source_recorder is not None) == cache
        for i in range(rounds):
            web = root / f"web-{i}"
            for name, single, shared, backend, expected in scenarios:
                if name != "unchanged":
                    source.write_text(_source(count, single, shared, backend))
                if name not in {"clean", "cold"}:
                    disk_cache.set_changed_hint(
                        set() if name == "unchanged" else {source}
                    )
                try:
                    start = perf_counter_ns()
                    calls = build(web, cache=cache)
                    elapsed = (perf_counter_ns() - start) / 1e6
                finally:
                    disk_cache.set_changed_hint(None)
                assert calls == expected, (name, calls)
                timings.setdefault(name, []).append(elapsed)
                evaluations[name] = len(calls)
    return timings, evaluations


@pytest.mark.performance
def test_incremental_compilation(
    tmp_path: Path,
    performance_output: Path,
    performance_scale: str,
):
    """Time cold builds and warm edits, checking actual page evaluations.

    Args:
        tmp_path: Isolated project.
        performance_output: JSON output directory.
        performance_scale: Smoke or release workload.
    """
    count, rounds = (20, 5) if performance_scale == "smoke" else (100, 20)
    timings: dict[str, list[float]] = {}
    evaluations: dict[str, int] = {}
    # The recorder patches Python I/O for the life of the process. Spawn fresh
    # workers sequentially so neither mode inherits hooks or competes for CPU.
    for cache in (False, True):
        root = tmp_path / ("cached" if cache else "clean")
        with ProcessPoolExecutor(
            max_workers=1, mp_context=multiprocessing.get_context("spawn")
        ) as pool:
            samples, calls = pool.submit(_measure, root, count, rounds, cache).result()
        timings.update(samples)
        evaluations.update(calls)
    medians = {name: median(values) for name, values in timings.items()}
    report = {
        "pages": count,
        "samples_ms": timings,
        "median_ms": medians,
        "evaluated_pages": evaluations,
        "cold_overhead_percent": 100 * (medians["cold"] / medians["clean"] - 1),
    }
    (performance_output / "incremental.json").write_text(json.dumps(report, indent=2))
