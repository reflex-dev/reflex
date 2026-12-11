"""Setup shared by every test suite."""

import os
import urllib.parse

import pytest

# A pytest-xdist worker gets a redis database of its own, so workers neither see
# each other's keys nor their keyspace events. The db query argument works for
# redis:// and unix:// URLs alike and overrides a database in the path.
if (redis_url := os.environ.get("REFLEX_REDIS_URL")) and (
    worker := os.environ.get("PYTEST_XDIST_WORKER")
):
    db = int(worker.removeprefix("gw"))
    if db >= 16:
        msg = (
            f"{worker} has no redis database of its own: redis has 16 by default, "
            "so run the redis tests with --numprocesses 16 or fewer."
        )
        raise pytest.UsageError(msg)
    # Only the query is rebuilt: urlunsplit would turn unix:///path into unix:/path.
    base, _, query = redis_url.partition("?")
    query = urllib.parse.urlencode(dict(urllib.parse.parse_qsl(query), db=db))
    os.environ["REFLEX_REDIS_URL"] = f"{base}?{query}"
