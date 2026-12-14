"""Test revision tracking across incremental compiler runs."""

import json

import pytest

from reflex.compiler.queries import QueryGraph


def test_revalidation_backdates_unchanged_results():
    """A changed source need not invalidate the consumer of its projection."""
    graph = QueryGraph()
    graph.record("state:a", "initial")
    graph.record("state:b", "second")
    assert not graph.reuse("contexts", ["state:a", "state:b"])
    graph.record("contexts", "out", ["state:a", "state:b"])
    data = json.loads(json.dumps(graph.dump()))
    next_run = QueryGraph(data)
    next_run.record("state:a", "initial")
    assert not next_run.reuse("contexts", ["state:a", "state:b"])
    next_run.record("state:b", "second")
    assert next_run.reuse("contexts", ["state:a", "state:b"])
    assert next_run.dump()["nodes"]["state:a"]["changed_at"] == 1
    assert next_run.dump()["nodes"]["state:a"]["verified_at"] == 2
    assert next_run.dump()["nodes"]["state:b"]["verified_at"] == 2
    later = QueryGraph(next_run.dump())
    later.record("state:b", "different")
    later.record("state:a", "initial")
    assert not later.reuse("contexts", ["state:a", "state:b"])


@pytest.mark.parametrize("bad", [None, {}, {"revision": 1, "nodes": {"a": {}}}])
def test_invalid_query_history(bad):
    """A malformed query history must not permit a cache hit."""
    assert not QueryGraph.valid(bad)


def test_rewired_query_backdates_only_the_result():
    """Removing or reordering equal inputs must still evaluate the consumer."""
    graph = QueryGraph()
    for key in ("a", "b"):
        graph.record(key, "same")
    graph.record("page", "same", ["a", "b"])
    graph.record("artifact", "same", ["page"])
    current = QueryGraph(graph.dump())
    for key in ("a", "b"):
        current.record(key, "same")
    assert not current.reuse("page", ["b", "a"])
    assert not current.reuse("page", ["b"])
    assert not current.record("page", "same", ["b"])
    assert current.reuse("artifact", ["page"])
    assert current.nodes["page"]["inputs"] == ["b"]
    assert graph.nodes["page"]["inputs"] == ["a", "b"]


def test_dangling_and_cyclic_edges_are_invalid():
    """Edges must describe a closed DAG."""
    graph = QueryGraph()
    graph.record("a", "x", ["b"])
    assert not QueryGraph.valid(graph.dump())
    graph.record("b", "y", ["a"])
    assert not QueryGraph.valid(graph.dump())


def test_compiler_cutoff_preserves_independent_projections():
    """Backend edits stop at a page whose rendered frontend is unchanged."""
    from reflex.compiler.compile_queries import CompileQueries

    graph = CompileQueries()
    page = {"deps": ["view.py::index"], "registration": "route", "declared": None}
    graph.evaluate("index", "old", {}, {}, [])
    graph.record("state:index", "schema", ["page:index"])
    graph.bind("index", page, {"view.py::index": ["before"]})
    current = CompileQueries(graph.dump())
    files = {"view.py::index": ["after"]}
    assert not current.hit("index", page, files)
    assert current.evaluate("index", "old", {}, {}, []) == set()
    current.record("state:index", "schema", ["page:index"])
    current.bind("index", page, files)
    assert current.nodes["analysis:index"]["changed_at"] == 2
    assert current.nodes["jsx:index"]["changed_at"] == 1
    later = CompileQueries(current.dump())
    assert later.hit("index", page, files)
    assert later.evaluate("index", "new", {}, {}, []) == {"tree", "jsx"}


def test_replacing_dependencies_retires_old_inputs():
    """A dropped input, including its name, should leave published history."""
    from reflex.compiler.compile_queries import CompileQueries

    graph = CompileQueries()
    page = {"deps": ["old"], "registration": "route", "declared": None}
    graph.evaluate("index", "same", {}, {}, [])
    graph.record("state:index", "schema", ["page:index"])
    graph.bind("index", page, {"old": ["x"]})
    current = CompileQueries(graph.dump())
    current.evaluate("index", "same", {}, {}, [])
    current.record("state:index", "schema", ["page:index"])
    current.bind("index", {**page, "deps": ["new"]}, {"new": ["x"]})
    history = current.dump()
    assert "file:old" not in history["nodes"]
    assert history["nodes"]["analysis:index"]["inputs"] == ["file:new"]
    assert QueryGraph.valid(history)


def test_validates_deep_dependencies_and_repeated_edges_without_recursion():
    """Shared inputs and chains deeper than the call stack must validate."""
    graph = QueryGraph()
    for step in range(2500):
        graph.record(str(step), "same", [str(step + 1), "shared", "shared"])
    graph.record("2500", "tail")
    graph.record("shared", "leaf")
    assert QueryGraph.valid(graph.dump())
    graph.record("shared", "cycle", ["0"])
    assert not QueryGraph.valid(graph.dump())


def test_tree_and_jsx_backdate_independently():
    """A new template input can still produce the same artifact."""
    from reflex.compiler.compile_queries import CompileQueries

    graph = CompileQueries()
    graph.evaluate("index", "unchanged", {}, {}, [], tree="first")
    next_run = CompileQueries(graph.dump())
    assert next_run.evaluate("index", "unchanged", {}, {}, [], tree="new") == {"tree"}
    assert next_run.nodes["tree:index"]["changed_at"] == 2
    assert next_run.nodes["jsx:index"]["changed_at"] == 1
