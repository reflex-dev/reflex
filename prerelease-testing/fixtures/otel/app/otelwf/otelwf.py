"""reflex-otel + reflex-workflow QA app."""

import contextlib
import datetime
import logging
import os

import reflex as rx
from reflex.model import get_async_engine
from reflex_otel import ReflexInstrumentor
from reflex_workflow import Workflow, child, fan_out, run_workflows, step, wait_for
from sqlalchemy import String
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

EXPECT = os.environ.get("EXPECT_VENV", "")  # <venv name>; unset: any venv
assert f"/envs/{EXPECT}/".replace("//", "/") in rx.__file__, rx.__file__

_kw = {}
if os.environ.get("QA_WF_IDS_KWARG"):
    _kw["workflow_identifiers"] = os.environ["QA_WF_IDS_KWARG"] == "1"
if os.environ.get("QA_LOG_LEVEL_KWARG"):
    _kw["log_level"] = os.environ["QA_LOG_LEVEL_KWARG"]
import atexit  # noqa: E402

# registered BEFORE instrument(): runs after the bridge detaches and the SDK shuts down
atexit.register(lambda: logging.getLogger("reflex.qa").warning("atexit-before-instrument pid=%s", os.getpid()))
QA_MODE = os.environ.get("QA_MODE", "env")
if QA_MODE in ("providers", "providers+logger"):
    # explicit providers with their own service.name, so their output is distinguishable
    from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    res = Resource.create({"service.name": "otelwf-explicit"})
    tp = TracerProvider(resource=res)
    tp.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    mp = MeterProvider(resource=res, metric_readers=[PeriodicExportingMetricReader(OTLPMetricExporter(), export_interval_millis=2000)])
    _kw.update(tracer_provider=tp, meter_provider=mp)
    if QA_MODE == "providers+logger":
        from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
        from opentelemetry.sdk._logs import LoggerProvider
        from opentelemetry.sdk._logs.export import BatchLogRecordProcessor

        lp = LoggerProvider(resource=res)
        lp.add_log_record_processor(BatchLogRecordProcessor(OTLPLogExporter()))
        _kw["logger_provider"] = lp
elif QA_MODE == "global-tracer":
    # the app sets up only a global tracer provider itself, then calls instrument() with no arguments
    from opentelemetry import trace as _trace
    from opentelemetry.sdk.trace import TracerProvider

    _trace.set_tracer_provider(TracerProvider())
ReflexInstrumentor().instrument(**_kw)
# registered AFTER instrument(): runs while the bridge is still attached
atexit.register(lambda: logging.getLogger("reflex.qa").warning("atexit-after-instrument pid=%s", os.getpid()))

qa_log = logging.getLogger("reflex.qa")  # child of the reflex logger
app_log = logging.getLogger("qaapp")  # the app's own logger (not bridged by design)

FAILS: dict[int, int] = {}


class Base(DeclarativeBase):
    pass


class Job(Base, Workflow):
    __tablename__ = "qa_job"

    id: Mapped[int] = mapped_column(primary_key=True)
    label: Mapped[str] = mapped_column(String, unique=True)
    status: Mapped[str] = mapped_column(String, default="new")
    parent_label: Mapped[str | None] = mapped_column(String, default=None)

    @step
    async def begin(self):
        qa_log.info("job %s begin", self.label)
        self.status = "begun"
        return Job.work

    @step(retries=2, backoff=datetime.timedelta(milliseconds=300))
    async def work(self):
        n = FAILS.get(self.id, 0)
        FAILS[self.id] = n + 1
        if n == 0:
            raise RuntimeError(f"transient failure for {self.label}")
        self.status = "worked"
        return wait_for(
            Job.approve, timeout=datetime.timedelta(minutes=10), on_timeout=Job.expire
        )

    @step
    async def approve(self, by: str):
        self.status = f"approved by {by}"

    @step
    async def expire(self):
        self.status = "expired"

    @step
    async def split(self):
        self.status = "split"
        return fan_out(
            [
                child(Job(label=f"{self.label}-c{i}", parent_label=self.label), Job.leaf)
                for i in range(2)
            ],
            then=Job.joined,
        )

    @step
    async def leaf(self):
        self.status = "leaf done"

    @step
    async def joined(self):
        self.status = "joined"

    @step
    async def doomed(self):
        raise ValueError("always fails")


Session = async_sessionmaker(get_async_engine(None), expire_on_commit=False)


class State(rx.State):
    count: int = 0
    last: str = ""
    seq: int = 0

    @rx.event
    def ping(self):
        self.count += 1
        qa_log.info("ping %s", self.count)
        qa_log.debug("ping debug %s", self.count)
        app_log.warning("app logger warning %s", self.count)

    @rx.event
    def warn_twice(self):
        for _ in range(3):
            qa_log.warning("deduped warning", extra={"dedupe": True})
        qa_log.warning("plain warning", extra={"otel.event.name": "qa.custom_event"})

    @rx.event
    def boom(self):
        raise ValueError("handler boom")

    @rx.event
    async def start_job(self):
        self.seq += 1
        label = f"job{self.seq}-{os.getpid()}-{datetime.datetime.now().timestamp():.0f}"
        started = await Job(label=label).start(Job.begin)
        self.last = f"started {label}: {started}"

    @rx.event
    async def deliver(self):
        n = await Job.by(Job.status == "worked").deliver(
            Job.approve(by="qa"), key=f"evt-{self.seq}-{os.getpid()}"
        )
        self.last = f"delivered to {n}"

    @rx.event
    async def start_split(self):
        self.seq += 1
        label = f"split{self.seq}-{os.getpid()}-{datetime.datetime.now().timestamp():.0f}"
        await Job(label=label).start(Job.split)
        self.last = f"split {label}"

    @rx.event
    async def start_doomed(self):
        self.seq += 1
        label = f"doomed{self.seq}-{os.getpid()}-{datetime.datetime.now().timestamp():.0f}"
        await Job(label=label).start(Job.doomed)
        self.last = f"doomed {label}"

    @rx.event
    def big(self, data: str):
        self.last = f"got {len(data)}"

    @rx.event
    def small(self, data: str):
        self.last = f"small {len(data)}"


def index():
    return rx.vstack(
        rx.heading("otel workflow"),
        rx.text("count: ", State.count, id="count"),
        rx.text(State.last, id="last"),
        rx.button("ping", on_click=State.ping, id="ping"),
        rx.button("warn", on_click=State.warn_twice, id="warn"),
        rx.button("boom", on_click=State.boom, id="boom"),
        rx.button("start job", on_click=State.start_job, id="start_job"),
        rx.button("deliver", on_click=State.deliver, id="deliver"),
        rx.button("split", on_click=State.start_split, id="split"),
        rx.button("doomed", on_click=State.start_doomed, id="doomed"),
        rx.button(
            "big", on_click=State.big(rx.Var("'x'.repeat(1100000)")), id="big"
        ),
        rx.button(
            "small", on_click=State.small(rx.Var("'x'.repeat(1000)")), id="small"
        ),
    )


app = rx.App()
app.add_page(index)


@app.register_lifespan_task
@contextlib.asynccontextmanager
async def workflows():
    try:
        async with get_async_engine(None).begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    except Exception:  # concurrent prod workers race on CREATE TABLE
        pass
    qa_log.warning("lifespan startup pid=%s", os.getpid())
    async with run_workflows(Session, max_concurrency=4):
        yield
    qa_log.warning("lifespan teardown pid=%s", os.getpid())
