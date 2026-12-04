"""Counting a workflow table's unfinished runs by state, for the rows gauge."""

from __future__ import annotations

import asyncio
import datetime
import logging
from collections.abc import Iterable

from sqlalchemy import Select, func, or_, select

from reflex_workflow import otel
from reflex_workflow.engine.claim import claimable
from reflex_workflow.engine.runtime import Runtime
from reflex_workflow.model import Workflow

logger = logging.getLogger(__name__)


def counting(cls: type[Workflow]) -> Select:
    """Select how many of a table's unfinished runs are in each state.

    Only unfinished runs are read: a run with neither a next step nor a wait is
    finished, and the indexes on those two columns find the rest without
    reading the finished runs, which are most of a table that has been running
    for a while. The states overlap.

    Args:
        cls: The workflow class.

    Returns:
        A select of one row, with a count per state in ``otel.ROW_STATES`` order.
    """
    now = func.now()
    return select(
        func.count().filter(*claimable(cls)),
        func.count().filter(cls.wake_at > now),
        func.count().filter(cls.waiting_for.is_not(None)),
        func.count().filter(cls.pending_event.is_not(None)),
        func.count().filter(cls.claimed_until > now),
    ).where(or_(cls.next_step.is_not(None), cls.waiting_for.is_not(None)))


async def count_rows(runtime: Runtime, cls: type[Workflow]) -> dict[str, int]:
    """Count a table's unfinished runs by state.

    Args:
        runtime: The running engine.
        cls: The workflow class.

    Returns:
        The count of each state.
    """
    async with runtime.store.reading() as tx:
        # An aggregate without a GROUP BY: always exactly one row.
        (counts,) = (await tx.execute(counting(cls))).all()
    return dict(zip(otel.ROW_STATES, counts, strict=True))


async def sample_rows(
    runtime: Runtime,
    workflows: Iterable[type[Workflow]],
    budget: datetime.timedelta,
) -> None:
    """Count each table's runs by state and hand the counts to the rows gauge.

    A table that cannot be counted, or is not counted within the budget, drops
    out of the gauge rather than keep reporting a count that may be long out of
    date, and does not stop the others from being counted.

    Args:
        runtime: The running engine.
        workflows: The tables to count.
        budget: The longest to spend counting all of them.
    """
    loop = asyncio.get_running_loop()
    deadline = loop.time() + budget.total_seconds()
    for cls in workflows:
        if loop.time() >= deadline:
            otel.forget_row_counts(cls.__tablename__)
            continue
        try:
            async with asyncio.timeout_at(deadline):
                counts = await count_rows(runtime, cls)
        except Exception:
            # The claim says so on every pass already, louder.
            logger.debug(
                "reflex_workflow could not count the rows of %s",
                cls.__qualname__,
                exc_info=True,
            )
            otel.forget_row_counts(cls.__tablename__)
            continue
        otel.set_row_counts(cls.__tablename__, counts)
