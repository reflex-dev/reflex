"""A damaged cache must be treated as a cold start before it can affect a build."""

import json

import pytest

from reflex.compiler import disk_cache

from .test_disk_cache import _compile, _FakePage, _page_a, _use_tmp_web_dir


@pytest.mark.parametrize(
    ("field", "replacement"),
    [
        ("entry", {"path": None}),
        ("module_states", {"names": [], "files": "state.py", "dynamic": []}),
        ("app_root", {"libraries": [], "wraps": {}}),
        ("app_root.inputs", {"style": []}),
        ("app_root.observed", {"dir:bad\0path": "digest"}),
        ("files", {"input.py": ["digest", "mtime", 7, 8, 9]}),
        ("outputs", {"route.jsx": []}),
        ("plugin_sources", {"broken\x00.jsx": "jsx"}),
        ("queries", {"nodes": {}, "revision": 0}),
        ("queries.nodes", {"contexts": {"digest": "state"}}),
        ("memo_files", {"memo.jsx": {"def_keys": [], "deps": []}}),
        (
            "memo_files",
            {
                "memo.jsx": {
                    "import_defs": [],
                    "root_defs": [],
                    "route_defs": {"a": [["Badge"]]},
                    "deps": [],
                }
            },
        ),
        (
            "memo_files",
            {
                "memo.jsx": {
                    "import_defs": [],
                    "root_defs": [],
                    "route_defs": {"gone": [["Badge", "widgets"]]},
                    "deps": [],
                }
            },
        ),
        ("install_libraries", ["react", {}]),
        ("import_names", {"page.py": [None, []]}),
        ("import_names", {"page.py": "garbage"}),
        ("import_names", {"page.py": [[1], []]}),
        ("import_names", {"page.py": [[1, 2, 3, 4], [None]]}),
        ("pages", {"a": None}),
        *[
            (
                "pages.a.added_members",
                {
                    "initial_state": {},
                    "client_storage": {},
                    "schema": {},
                    "evaluated": {},
                    field: [],
                },
            )
            for field in ("schema", "evaluated")
        ],
        # A handler recorded by its name alone, without its parameters.
        (
            "pages.a.added_members",
            {
                "initial_state": {},
                "client_storage": {},
                "schema": {"state": [[], [], ["set_value"]]},
                "evaluated": {},
            },
        ),
        (
            "pages.a.added_members",
            {
                "initial_state": {},
                "client_storage": {},
                "schema": {"state": [[], [], [["set\0value", []]]]},
                "evaluated": {},
            },
        ),
        ("pages.a.dynamic_claims", [["state"]]),
        ("pages.a.declared", {"digest": None, "files": []}),
        ("pages.a.observed", {"dir:bad\0path": "digest"}),
        ("pages.a.observed", {"env:NAME": []}),
        ("pages.a.deps", [[]]),
        ("pages.a.state_slice", {"initial_state": {}, "client_storage": {}}),
    ],
)
def test_damaged_manifest(tmp_path, monkeypatch, field, replacement):
    """Reject malformed same-version records, including corrupt nested data."""
    _use_tmp_web_dir(tmp_path, monkeypatch)
    pages = [_FakePage(route="a", component=_page_a)]
    ctx = _compile(pages)
    disk_cache.write_manifest(ctx, pages, ctx.all_imports, root=tmp_path)
    record = disk_cache.load_manifest()
    assert record is not None
    *parents, key = field.split(".")
    part = record
    for name in parents:
        part = part[name]
    part[key] = replacement
    disk_cache._manifest_path().write_text(json.dumps(record))
    assert disk_cache.load_manifest() is None
