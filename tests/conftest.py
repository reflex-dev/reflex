"""Setup shared by every test suite."""

import os
import urllib.parse

# A pytest-xdist worker gets a redis database of its own (redis has 16 by
# default), so workers neither see each other's keys nor their keyspace events.
if (redis_url := os.environ.get("REFLEX_REDIS_URL")) and (
    worker := os.environ.get("PYTEST_XDIST_WORKER")
):
    os.environ["REFLEX_REDIS_URL"] = (
        urllib.parse
        .urlsplit(redis_url)
        ._replace(path=f"/{worker.removeprefix('gw')}")
        .geturl()
    )
