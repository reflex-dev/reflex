"""Shared setup for the workflow tests.

reflex-workflow is built on SQLAlchemy, and CI also runs the unit tests with the
database libraries uninstalled to check that reflex works without them, so these
are skipped wholesale where it is missing.
"""

import importlib.util
import os
import urllib.parse

import pytest

collect_ignore_glob = [] if importlib.util.find_spec("sqlalchemy") else ["*"]


def _worker_database(url: str, worker: str) -> str:
    """Return the URL of a database of this pytest-xdist worker's own, creating it.

    Workers sharing one database would create and drop the same tables at once.
    The role in the URL needs the CREATEDB privilege the first time.

    Args:
        url: The postgresql:// URL of the database the tests were given.
        worker: The pytest-xdist worker id, such as ``gw0``.

    Returns:
        The URL with the worker id appended to the database name.
    """
    import psycopg
    from psycopg import sql

    parts = urllib.parse.urlsplit(url)
    name = f"{urllib.parse.unquote(parts.path.lstrip('/'))}_{worker}"
    with psycopg.connect(url, autocommit=True) as connection:
        if (
            connection.execute(
                "SELECT 1 FROM pg_database WHERE datname = %s", (name,)
            ).fetchone()
            is None
        ):
            connection.execute(
                sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name))
            )
    return parts._replace(path=f"/{urllib.parse.quote(name)}").geturl()


# The test modules read this when pytest imports them, after this conftest.
if (url := os.environ.get("REFLEX_TEST_POSTGRES")) and (
    worker := os.environ.get("PYTEST_XDIST_WORKER")
):
    os.environ["REFLEX_TEST_POSTGRES"] = _worker_database(url, worker)


@pytest.fixture(scope="module", autouse=True)
def _forget_the_tables_a_module_declares(request):
    """Leave the workflow registry without this module's own tables in it.

    A workflow class stays registered for the life of the process, and a worker
    told no workflows runs every workflow in the registry, against a database
    that may never have had those tables. This clears away the ones a module
    declared while its own tests ran, such as inside a test function.

    It cannot help with the ones declared at module level: pytest imports every
    test module while it collects, so those are all registered before the first
    test runs. A worker in a test is given the workflows it is meant to run.

    Only the classes declared by the module being torn down are removed, so a
    module keeps the ones it declared itself, and workflows shared between
    modules -- the examples -- stay registered for all of them.

    Args:
        request: The fixture's context, which names the module.

    Yields:
        Nothing; the registry is cleaned up afterwards.
    """
    yield
    from reflex_workflow.model import REGISTRY

    name = request.module.__name__
    for table, cls in list(REGISTRY.items()):
        if cls.__module__ == name:
            del REGISTRY[table]
