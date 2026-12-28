"""Tests for reflex_bench.report.pages."""

from __future__ import annotations

from reflex_bench.registry import Metric
from reflex_bench.report import pages
from reflex_bench.schema import BenchmarkDoc

from tests.units.reflex_bench.factories import make_doc, make_entry

EXACT_B = Metric(unit="B", direction="lower", assume="exact")
EXACT_1 = Metric(unit="1", direction="lower", assume="exact")
SECONDS = Metric(unit="s", direction="lower")
SCORE = Metric(unit="1", direction="higher")


def _size(app: str, js: int, status: str = "ok") -> BenchmarkDoc:
    return make_entry(
        "size.export",
        {
            "js_gzip": (EXACT_B, [js]),
            "css_gzip": (EXACT_B, [7712]),
            "js_files": (EXACT_1, [8]),
            "emotion_files": (EXACT_1, [0]),
            "build_time": (SECONDS, [4.107]),
        },
        params={"app": app},
        status=status,
        error=None if status == "ok" else "RuntimeError: export failed",
    )


def _audit(app: str) -> BenchmarkDoc:
    metrics = {}
    for throttling, lcp in (
        ("simulate", [0.75, 0.76, 0.8]),
        ("devtools", [1.3, 1.2, 1.29]),
    ):
        metrics[f"{throttling}_score"] = (SCORE, [1.0, 0.99, 1.0])
        metrics[f"{throttling}_lcp"] = (SECONDS, lcp)
        metrics[f"{throttling}_tbt"] = (SECONDS, [0.0, 0.0, 0.01])
        metrics[f"{throttling}_cls"] = (EXACT_1, [0.0, 0.0, 0.0])
    return make_entry("lighthouse.mobile", metrics, params={"app": app})


def test_a_row_per_app_with_the_medians():
    doc = make_doc([
        _audit("ui_button"),
        _size("ui_button", 146699),
        _size("blank", 163900, status="failed"),
    ])
    assert pages.render(doc) == (
        "| app | JS gzip (B) | CSS gzip (B) | JS files | Emotion files | build"
        " | simulated score | simulated LCP | simulated TBT | simulated CLS"
        " | real score | real LCP | real TBT | real CLS |\n"
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"
        " ---: | ---: | ---: | ---: |\n"
        "| ui_button | 146,699 | 7,712 | 8 | 0 | 4.11 s | 100 | 0.76 s | 0.00 s"
        " | 0.000 | 100 | 1.29 s | 0.00 s | 0.000 |\n"
        "| blank | failed | failed | failed | failed | failed | - | - | - | -"
        " | - | - | - | - |\n"
    )
