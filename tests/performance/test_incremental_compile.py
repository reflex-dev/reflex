"""Measure compiler work without network, frontend installation or process startup."""

import json
from pathlib import Path
from statistics import median
from time import perf_counter_ns

import pytest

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


@pytest.mark.performance
def test_incremental_compilation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    performance_output: Path,
    performance_scale: str,
):
    """Time cold builds and warm edits, checking actual page evaluations.

    Args:
        tmp_path: Isolated project.
        monkeypatch: Compile settings.
        performance_output: JSON output directory.
        performance_scale: Smoke or release workload.
    """
    count, rounds = (20, 5) if performance_scale == "smoke" else (100, 20)
    build = compiler_project(tmp_path, monkeypatch)
    source = tmp_path / "differential.py"
    source.write_text(_source(count, 0, 0, 1))
    build(tmp_path / "warmup", cache=True)
    timings: dict[str, list[float]] = {}
    evaluations: dict[str, int] = {}
    for i in range(rounds):
        web = tmp_path / f"web-{i}"
        scenarios = [
            ("clean", 0, 0, 1, count),
            ("cold", 0, 0, 1, count),
            ("unchanged", 0, 0, 1, 0),
            ("single", 1, 0, 1, 1),
            ("shared", 1, 1, 1, count // 2),
            ("backend", 1, 1, 2, 0),
        ]
        for name, single, shared, backend, expected in scenarios:
            if name != "unchanged":
                source.write_text(_source(count, single, shared, backend))
            if name not in {"clean", "cold"}:
                disk_cache.set_changed_hint(set() if name == "unchanged" else {source})
            try:
                start = perf_counter_ns()
                calls = build(
                    tmp_path / f"clean-{i}" if name == "clean" else web,
                    cache=name != "clean",
                )
                elapsed = (perf_counter_ns() - start) / 1e6
            finally:
                disk_cache.set_changed_hint(None)
            timings.setdefault(name, []).append(elapsed)
            evaluations[name] = len(calls)
            assert len(calls) == expected, (name, calls)
    medians = {name: median(values) for name, values in timings.items()}
    report = {
        "pages": count,
        "samples_ms": timings,
        "median_ms": medians,
        "evaluated_pages": evaluations,
        "cold_overhead_percent": 100 * (medians["cold"] / medians["clean"] - 1),
    }
    (performance_output / "incremental.json").write_text(json.dumps(report, indent=2))
