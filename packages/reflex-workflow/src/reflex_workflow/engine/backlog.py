"""Counting a workflow table's unfinished runs by state, for the run count gauge."""

from __future__ import annotations

import asyncio
import datetime
import logging
from collections.abc import Iterable
from typing import TYPE_CHECKING

from sqlalchemy import and_, false, func, not_, or_, select

from reflex_workflow import otel
from reflex_workflow.engine.claim import claimable
from reflex_workflow.engine.runtime import Runtime
from reflex_workflow.model import Workflow

if TYPE_CHECKING:
    from sqlalchemy import Select

logger = logging.getLogger(__name__)

# Tables whose last count failed, so a table that keeps failing warns once.
_failing: set[str] = set()

# The share of what is left of the budget the server may spend on the count, so
# its own timeout ends the statement before the asyncio one cancels it.
_SERVER_SHARE = 0.8


def counting(cls: type[Workflow]) -> Select:
    """Select how many of a table's unfinished runs are in each state.

    The states partition the unfinished runs, each counted in the first that
    fits: ``running`` (leased), ``due`` (claimable now), ``waiting`` (on an
    event, possibly until a deadline), ``scheduled`` (waking later) and
    ``parked`` (no wake time: waiting for its children). A run with neither a
    next step nor a wait is finished, and is not counted.

    Args:
        cls: The workflow class.

    Returns:
        A select of one row, with a count per state in ``otel.RUN_STATES`` order.
    """
    ready, free = claimable(cls)
    # Null where a run has no wake time and holds no answer, which is not ready.
    ready = func.coalesce(ready, false())
    idle = and_(free, not_(ready))
    return select(
        func.count().filter(not_(free)),
        func.count().filter(free, ready),
        func.count().filter(idle, cls.waiting_for.is_not(None)),
        func.count().filter(idle, cls.waiting_for.is_(None), cls.wake_at.is_not(None)),
        func.count().filter(idle, cls.waiting_for.is_(None), cls.wake_at.is_(None)),
    ).where(or_(cls.next_step.is_not(None), cls.waiting_for.is_not(None)))


async def count_runs(
    runtime: Runtime, cls: type[Workflow], deadline: float | None = None
) -> dict[str, int]:
    """Count a table's unfinished runs by state.

    Args:
        runtime: The running engine.
        cls: The workflow class.
        deadline: When the count must be over, on the event loop's clock. The
            server stops the statement a little before it, so the connection
            goes back to the pool whole rather than being thrown away by a
            cancellation in the middle of the statement.

    Returns:
        The count of each state.
    """
    async with runtime.store.reading() as tx:
        if deadline is not None:
            left = deadline - asyncio.get_running_loop().time()
            millis = max(1, int(left * 1000 * _SERVER_SHARE))
            await tx.execute(
                select(func.set_config("statement_timeout", f"{millis}ms", True))
            )
        # An aggregate without a GROUP BY: always exactly one row.
        (counts,) = (await tx.execute(counting(cls))).all()
    return dict(zip(otel.RUN_STATES, counts, strict=True))


async def sample_runs(
    runtime: Runtime,
    workflows: Iterable[type[Workflow]],
    budget: datetime.timedelta,
) -> None:
    """Count each table's runs by state and hand the counts to the gauge.

    A table that cannot be counted, or is not counted within the budget, drops
    out of the gauge rather than keep reporting a count that may be long out of
    date, and does not stop the others from being counted. A failed count is
    logged as a warning the first time, and again only after the table has
    been counted since.

    Args:
        runtime: The running engine.
        workflows: The tables to count.
        budget: The longest to spend counting all of them.
    """
    loop = asyncio.get_running_loop()
    deadline = loop.time() + budget.total_seconds()
    for cls in workflows:
        if loop.time() >= deadline:
            otel.forget_run_counts(cls.__tablename__)
            continue
        table = cls.__tablename__
        try:
            async with asyncio.timeout_at(deadline):
                counts = await count_runs(runtime, cls, deadline)
        except Exception:
            # Nothing else says so: a count can fail, on its statement timeout
            # say, where the claims, which use the indexes, go on succeeding.
            logger.log(
                logging.DEBUG if table in _failing else logging.WARNING,
                "reflex_workflow could not count the runs of %s, which is left "
                "out of the run count gauge until it can be counted",
                cls.__qualname__,
                exc_info=True,
            )
            _failing.add(table)
            otel.forget_run_counts(table)
            continue
        _failing.discard(table)
        otel.set_run_counts(table, counts)
