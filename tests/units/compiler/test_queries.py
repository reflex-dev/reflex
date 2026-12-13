"""Test revision tracking across incremental compiler runs."""

import json

import pytest

from reflex.compiler.queries import QueryGraph


def test_revalidation_backdates_unchanged_results():
    """A changed source need not invalidate the consumer of its projection."""
    graph = QueryGraph()
    graph.record("state:a", "initial")
    graph.record("state:b", "second")
    assert graph.needs_run("contexts", ["state:a", "state:b"])
    graph.record("contexts", "out")
    data = json.loads(json.dumps(graph.dump()))
    next_run = QueryGraph(data)
    next_run.record("state:a", "initial")
    assert not next_run.needs_run("contexts", ["state:a", "state:b"])
    assert next_run.dump()["nodes"]["state:a"]["changed_at"] == 1
    assert next_run.dump()["nodes"]["state:a"]["verified_at"] == 2
    assert next_run.dump()["nodes"]["state:b"]["verified_at"] == 1
    later = QueryGraph(next_run.dump())
    later.record("state:b", "different")
    assert later.needs_run("contexts", ["state:a", "state:b"])


@pytest.mark.parametrize("bad", [None, {}, {"revision": 1, "nodes": {"a": {}}}])
def test_invalid_query_history(bad):
    """A malformed query history must not permit a cache hit."""
    assert not QueryGraph.valid(bad)
