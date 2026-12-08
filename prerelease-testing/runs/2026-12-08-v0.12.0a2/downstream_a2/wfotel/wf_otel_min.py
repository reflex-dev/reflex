"""downstream_a2 gap 5: minimal reflex-workflow 0.2.0 run on Postgres with reflex-otel 0.2.1 instrumented (console exporters).
Usage: <venv>/bin/python -I wf_otel_min.py   (env: WF_DB=postgresql+asyncpg://postgres@127.0.0.1:8635/wf, OTEL_* for exporters)"""
import asyncio
import datetime
import os

import reflex

assert "/a2/envs/downstream_a2-wfotel-" in reflex.__file__, reflex.__file__
from reflex_otel import ReflexInstrumentor  # noqa: E402

ReflexInstrumentor().instrument()

import logging  # noqa: E402

from sqlalchemy import String  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column  # noqa: E402

from reflex_workflow import Workflow, run_workflows, step, wake_in  # noqa: E402


class Base(DeclarativeBase):
    pass


class Expense(Base, Workflow):
    __tablename__ = "expense_qa"

    id: Mapped[int] = mapped_column(primary_key=True)
    amount: Mapped[int]
    status: Mapped[str] = mapped_column(String, default="new")

    @step
    async def submit(self):
        logging.getLogger("reflex").info("submit step for %s", self.amount)
        self.status = "submitted"
        return wake_in(Expense.approve, datetime.timedelta(seconds=1))

    @step(retries=1, backoff=datetime.timedelta(seconds=1))
    async def approve(self):
        self.status = f"approved:{self.amount}"


async def main():
    engine = create_async_engine(os.environ["WF_DB"])
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)
    async with run_workflows(Session, workflows=[Expense], poll_interval=datetime.timedelta(milliseconds=200)):
        async with Session() as s:
            row = Expense(amount=42)
            s.add(row)
        started = await Expense(amount=42).start(Expense.submit)
        print("started:", started, flush=True)
        for _ in range(40):
            await asyncio.sleep(0.25)
            async with Session() as s:
                from sqlalchemy import select
                r = (await s.execute(select(Expense.status, Expense.next_step, Expense.attempts, Expense.last_error))).all()
            if r and r[0][0].startswith("approved"):
                break
        print("ROWS:", r, flush=True)
    await engine.dispose()
    from reflex_base import otel
    otel.flush()


asyncio.run(main())
