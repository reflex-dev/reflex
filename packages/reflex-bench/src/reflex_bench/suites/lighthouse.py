"""Lighthouse benchmarks: the mobile performance audit of a page app's first page.

``lighthouse.mobile`` builds and starts one of the apps of ``examples/pages``
in production (``reflex run --env prod``) in ``setup``, and each sample audits
``/`` twice, with Lighthouse's simulated throttling (its model of a slow 4G
phone, the number PageSpeed Insights shows) and with the same throttling
applied to the browser (``devtools``, "real" throttling). Lighthouse varies by
some points from run to run, so the benchmark takes five runs, and the median
is what counts. Its budgets are reported, never enforced: on a shared runner
the median of five still moves by more than the changes a budget should catch.
"""

from __future__ import annotations

from reflex_bench.context import Context
from reflex_bench.drivers import lighthouse
from reflex_bench.drivers.app_process import AppProcess, cache_env
from reflex_bench.registry import Metric, SampleResult, benchmark
from reflex_bench.suites.size import PAGE_APPS, stage_app

APP_TIMEOUT_S = 600.0
THROTTLINGS: tuple[lighthouse.Throttling, ...] = ("simulate", "devtools")


def _metrics() -> dict[str, Metric]:
    """Declare the numbers of each throttling.

    Returns:
        ``<throttling>_<number>``: the score (higher is better), LCP, TBT and
        FCP in seconds and CLS.
    """
    metrics = {}
    for throttling in THROTTLINGS:
        metrics[f"{throttling}_score"] = Metric(
            unit="1", direction="higher", description=f"performance score, {throttling}"
        )
        for name, audit in lighthouse.AUDITS.items():
            metrics[f"{throttling}_{name}"] = Metric(
                unit="1" if name == "cls" else "s",
                direction="lower",
                description=f"{audit}, {throttling}",
            )
    return metrics


@benchmark(
    id="lighthouse.mobile",
    suites=("pages",),
    kind="latency",
    params={"app": list(PAGE_APPS)},
    metrics=_metrics(),
    runs=5,
    timeout=2 * lighthouse.RUN_TIMEOUT_S,
    setup_timeout=APP_TIMEOUT_S + lighthouse.PREPARE_TIMEOUT_S + 60,
    estimate=25,
)
class MobileAudit:
    """Audit / of a page app in production with Lighthouse mobile, simulated and real throttling."""

    app: AppProcess | None = None
    prefix: list[str]
    chrome: str

    def setup(self, ctx: Context) -> None:
        """Ready Lighthouse, then build and start the app in production.

        One server serves every sample: a prod start includes the build, and an
        audit loads the page with an empty cache.

        Args:
            ctx: The benchmark context; ``app`` names the app.
        """
        self.prefix = lighthouse.command()
        lighthouse.prepare(self.prefix, ctx.env)
        self.chrome = lighthouse.chrome_path()
        name, path = ctx.params["app"], ctx.workdir / "app"
        content_hash, env = stage_app(name, path)
        ctx.fixture = {"name": name, "content_hash": content_hash, "params": {}}
        app = self.app = AppProcess(
            ctx.subject.python,
            path,
            mode="prod",
            reflex_version=ctx.subject.reflex_version,
            env={**ctx.env, **env, **cache_env(reflex_dir=ctx.cache_dir / "reflex")},
            start_timeout=APP_TIMEOUT_S,
        )
        app.start()
        app.wait_http_ready()

    def sample(self, ctx: Context) -> SampleResult:
        """Audit / with each throttling.

        Args:
            ctx: The benchmark context.

        Returns:
            Every metric.
        """
        assert self.app is not None
        assert self.app.frontend_url is not None
        values: dict[str, float] = {}
        for throttling in THROTTLINGS:
            audit = lighthouse.run(
                self.prefix,
                self.app.frontend_url + "/",
                throttling=throttling,
                chrome=self.chrome,
                out=ctx.workdir / f"lighthouse-{throttling}.json",
                env=ctx.env,
            )
            values.update({f"{throttling}_{k}": v for k, v in audit.items()})
        return SampleResult(values)

    def cleanup(self, ctx: Context) -> None:
        """Stop the app.

        Args:
            ctx: The benchmark context.
        """
        if self.app is not None:
            self.app.stop()
