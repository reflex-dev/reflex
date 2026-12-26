"""Compare incremental builds with cold builds using the same memo layout.

Each reference build starts in a new directory without a manifest. Turning the
cache off would also change where generated memo components are written.
"""

import os
import sys
from collections.abc import Iterator
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from reflex.compiler import disk_cache, rebuild
from tests.compiler_project import compiler_project, write_input

_APP = """\
import os
from pathlib import Path
import reflex as rx

calls = []

class PageState(rx.State):
    counter: int = 7

@rx._x.compile_dependencies(files=["posts/*.md"], env=["PAGE_LOCALE"])
def index():
    calls.append("index")
    posts = sorted(p.name for p in Path("posts").glob("*.md"))
    return rx.el.p(Path("message.md").read_text(), str(posts), os.getenv("PAGE_LOCALE", "en"))

def about():
    calls.append("about")
    return rx.el.p("About", PageState.counter)

app = rx.App()
app.add_page(index, route="/")
app.add_page(about, route="/about")
"""


def _outputs(web: Path) -> dict[Path, bytes]:
    """Return every generated artifact except the incremental cache itself.

    Args:
        web: Build output directory.

    Returns:
        Relative paths mapped to their exact file contents.
    """
    return {
        path.relative_to(web): path.read_bytes()
        for path in web.rglob("*")
        if path.is_file() and path.name != disk_cache._MANIFEST_FILE
    }


@pytest.mark.parametrize("declared", [True, False])
@pytest.mark.parametrize("hinted", [False, True])
def test_incremental_matches_clean_after_each_edit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    hinted: bool,
    declared: bool,
):
    """Replay a sequence through both the CLI and daemon validation paths.

    Args:
        tmp_path: Isolated app project.
        monkeypatch: Fixture controlling module imports and build options.
        hinted: Whether the daemon supplies the edited paths.
        declared: Whether the page declares its environment and glob inputs.
    """
    build = compiler_project(tmp_path, monkeypatch)
    source = tmp_path / "differential.py"
    message = tmp_path / "message.md"
    base = (
        _APP
        if declared
        else _APP.replace(
            '@rx._x.compile_dependencies(files=["posts/*.md"], env=["PAGE_LOCALE"])', ""
        )
    )
    write_input(source, base)
    write_input(message, "one")
    cached = tmp_path / ".web"

    def edits() -> Iterator[tuple[Path | None, list[str] | None]]:
        """Edit one input or damage one output between builds.

        Yields:
            Input reported by the watcher and any expected page evaluations.
        """
        yield None, ["index", "about"]
        yield None, []
        write_input(message, "two")
        yield message, None
        renamed = base.replace('route="/about"', 'route="/about", title="Team"')
        for version in (
            renamed,
            renamed + 'app.add_page(about, route="/team")\n',
            base,
        ):
            write_input(source, version)
            yield source, None
        write_input(source, base.replace('"About"', '"Who we are"'))
        yield source, ["about"]
        write_input(source, base)
        yield source, ["about"]
        write_input(source, base.replace("counter: int = 7", "counter: int = 8"))
        yield source, None
        (cached / "app/routes/_index.jsx").unlink()
        yield None, None
        (cached / "utils/context.jsx").write_bytes(b"damaged")
        yield None, None
        stat = message.stat()
        replacement = tmp_path / "new.md"
        replacement.write_text("one")
        os.utime(replacement, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        replacement.replace(message)
        yield message, None
        monkeypatch.setenv("PAGE_LOCALE", "fr")
        yield None, ["index"]
        post = tmp_path / "posts/first.md"
        post.parent.mkdir()
        write_input(post, "hello")
        yield post, ["index"]
        post.unlink()
        yield post, ["index"]
        yield None, []

        # Both upload APIs need the marker on hits and unrelated edits. A
        # fresh process must remove it when the last use disappears.
        previous = source.read_text()
        for content, locale in (
            ('rx.el.p(rx.get_upload_url("avatar.png"))', "es"),
            ('rx.upload(id="avatar")', "pt"),
        ):
            write_input(
                source, previous.replace('rx.el.p("About", PageState.counter)', content)
            )
            yield source, None
            yield None, []
            monkeypatch.setenv("PAGE_LOCALE", locale)
            yield None, ["index"]
        write_input(source, previous)
        yield source, None

    for step, (file, calls) in enumerate(edits()):
        rebuild.set_changed_hint(({file} if file else set()) if hinted else None)
        try:
            evaluated = build(cached, cache=True)
            assert disk_cache.load_manifest() is not None
        finally:
            rebuild.set_changed_hint(None)
        clean = tmp_path / f"clean-{step}"
        build(clean, cache=True)
        assert _outputs(cached) == _outputs(clean), step
        if calls is not None:
            assert evaluated == calls, step


@settings(max_examples=12, deadline=None)
@given(
    hinted=st.booleans(),
    edits=st.lists(
        st.sampled_from((
            "change",
            "revert",
            "rename",
            "redirect",
            "locale",
            "fail",
            "damage",
            "post",
        )),
        min_size=2,
        max_size=7,
    ),
)
def test_random_edit_sequence(hinted: bool, edits: list[str]):
    """Compare every successful revision, including recovery from exceptions.

    Args:
        hinted: Use watcher hints on each edit.
        edits: Shrinkable sequence of operations on this project.
    """
    with TemporaryDirectory() as directory, pytest.MonkeyPatch.context() as patch:
        root = Path(directory)
        build = compiler_project(root, patch)
        source = root / "differential.py"
        cached = root / ".web"
        message = root / "message.md"
        alternate = root / "alternate.md"
        write_input(message, "original")
        write_input(alternate, "alternate")
        write_input(source, _APP)
        post = root / "posts" / "post.md"
        post.parent.mkdir()
        build(cached, cache=True)
        for step, operation in enumerate(edits):
            changed = set()
            if operation == "change":
                write_input(message, str(step))
                changed.add(message)
            elif operation == "revert":
                write_input(source, _APP)
                write_input(message, "original")
                changed.update((message, source))
            elif operation == "redirect":
                write_input(source, _APP.replace("message.md", "alternate.md"))
                changed.add(source)
            elif operation == "rename":
                write_input(source, _APP.replace('route="/about"', 'route="/team"'))
                changed.add(source)
            elif operation == "post":
                if post.exists():
                    post.unlink()
                else:
                    write_input(post, "")
                changed.add(post)
            elif operation == "locale":
                patch.setenv("PAGE_LOCALE", str(step))
            elif operation == "damage":
                (cached / "app/routes/_index.jsx").unlink()
            else:
                previous = source.read_text()
                write_input(
                    source,
                    _APP.replace(
                        'calls.append("index")', 'raise ValueError("failed edit")'
                    ),
                )
                with pytest.raises(ValueError) as failure:
                    build(cached, cache=True)
                assert failure.value.args == ("failed edit",)
                write_input(source, previous)
                changed.add(source)
            rebuild.set_changed_hint(changed if hinted else None)
            try:
                build(cached, cache=True)
                assert disk_cache.load_manifest() is not None
            finally:
                rebuild.set_changed_hint(None)
            clean = root / f"clean-{step}"
            build(clean, cache=True)
            assert _outputs(cached) == _outputs(clean), (step, operation)


@pytest.mark.parametrize(
    "loader",
    [
        'import functools\n@functools.lru_cache()\ndef label():\n    return os.getenv("PAGE_LOCALE", "en")',
        'title = os.getenv("PAGE_LOCALE", "en")\ndef label():\n    return title',
    ],
)
def test_shared_lookups_invalidate_consumers(tmp_path, monkeypatch, loader):
    """A value read once per process must invalidate both rendered consumers."""
    build = compiler_project(tmp_path, monkeypatch)
    source = tmp_path / "differential.py"
    write_input(
        source,
        f"""import os
import reflex as rx
calls = []
{loader}

def index():
    calls.append("index")
    return rx.el.p(label())

def about():
    calls.append("about")
    return rx.el.span(label())

app = rx.App()
app.add_page(index, route="/")
app.add_page(about, route="/about")
""",
    )
    cached = tmp_path / ".web"
    build(cached, cache=True)
    assert build(cached, cache=True) == []
    monkeypatch.setenv("PAGE_LOCALE", "fr")
    assert build(cached, cache=True) == ["index", "about"]
    clean = tmp_path / "clean"
    build(clean, cache=True)
    assert _outputs(cached) == _outputs(clean)


@pytest.mark.parametrize("edited", ["first", "second"])
@pytest.mark.parametrize("auto_memoize", [True, False])
def test_client_state_conflict_with_reused_page(
    tmp_path, monkeypatch, edited, auto_memoize
):
    """A changed page must agree with a cached page's named client state."""
    from reflex_base.client_state import _collect_declarations
    from reflex_base.config import get_config
    from reflex_base.utils.exceptions import ClientStateConflictError

    build = compiler_project(tmp_path, monkeypatch)
    monkeypatch.setattr(get_config(), "auto_memoize", auto_memoize)
    source = tmp_path / "differential.py"
    base = """import reflex as rx
calls = []

def first():
    calls.append("first")
    return rx.text(rx.client_state(False, name="shared_open").value)

def second():
    calls.append("second")
    return rx.text(rx.client_state(False, name="shared_open").value)

app = rx.App()
app.add_page(first, route="/first")
app.add_page(second, route="/second")
"""
    cached = tmp_path / ".web"
    write_input(source, base)
    with _collect_declarations():
        assert build(cached, cache=True) == ["first", "second"]
    with _collect_declarations():
        assert build(cached, cache=True) == []

    before, after = base.split(f"def {edited}()")
    write_input(source, before + f"def {edited}()" + after.replace("False", "True", 1))
    with _collect_declarations(), pytest.raises(ClientStateConflictError) as clean:
        build(tmp_path / "clean", cache=False)
    with _collect_declarations(), pytest.raises(ClientStateConflictError) as changed:
        build(cached, cache=True)
    assert str(changed.value) == str(clean.value)

    # Updating both declarations is legal. A failed attempt must not leave
    # its old defaults in the next compile's declaration scope.
    write_input(source, base.replace("False", "True"))
    with _collect_declarations():
        assert build(cached, cache=True) == ["first", "second"]
    with _collect_declarations():
        assert build(cached, cache=True) == []
    with _collect_declarations():
        build(tmp_path / "recovery", cache=True)
    assert _outputs(cached) == _outputs(tmp_path / "recovery")


def test_generated_client_state_names_follow_page_order(tmp_path, monkeypatch):
    """Skipping an earlier page must not move the next local state into its slot."""
    import itertools

    from reflex_base.client_state import _collect_declarations

    build = compiler_project(tmp_path, monkeypatch)
    source = tmp_path / "differential.py"
    base = """import reflex as rx
calls = []

def first():
    calls.append("first")
    return rx.text(rx.client_state(1).value)

def second():
    calls.append("second")
    return rx.text(rx.client_state(2).value)

app = rx.App()
app.add_page(first, route="/first")
app.add_page(second, route="/second")
"""

    def compile_pages(web: Path, *, cache: bool) -> list[str]:
        """Start a new client-state namespace as a fresh process would.

        Args:
            web: Output directory.
            cache: Whether to reuse prior page results.

        Returns:
            The evaluated user pages.
        """
        monkeypatch.setattr("reflex_base.client_state._name_counter", itertools.count())
        with _collect_declarations():
            return build(web, cache=cache)

    cached = tmp_path / ".web"
    write_input(source, base)
    assert compile_pages(cached, cache=True) == ["first", "second"]
    assert compile_pages(cached, cache=True) == []
    write_input(source, base.replace("state(2)", "state(3)"))
    compile_pages(cached, cache=True)
    clean = tmp_path / "clean"
    compile_pages(clean, cache=True)
    assert _outputs(cached) == _outputs(clean)


def test_on_load_registration_is_stable_across_imports(tmp_path, monkeypatch):
    """State-bound on_load handlers permit hits and still detect replacements."""
    build = compiler_project(tmp_path, monkeypatch)
    source = tmp_path / "differential.py"
    base = _APP.replace(
        "    counter: int = 7",
        """    counter: int = 7

    @rx.event
    def load(self) -> None:
        self.counter += 1

    @rx.event
    def reset_count(self) -> None:
        self.counter = 0""",
    ).replace('route="/about"', 'route="/about", on_load=PageState.load')
    write_input(source, base)
    write_input(tmp_path / "message.md", "one")
    cached = tmp_path / ".web"
    assert build(cached, cache=True) == ["index", "about"]
    assert build(cached, cache=True) == []
    write_input(source, base.replace('"About"', '"Team"'))
    assert build(cached, cache=True) == ["about"]
    write_input(
        source, base.replace("on_load=PageState.load", "on_load=PageState.reset_count")
    )
    assert build(cached, cache=True) == ["index", "about"]
    assert build(cached, cache=True) == []
    clean = tmp_path / "clean"
    build(clean, cache=True)
    assert _outputs(cached) == _outputs(clean)


_ADDED_MEMBERS = """\
import reflex as rx
calls = []

class SharedState(rx.State):
    label: str = "shared"

def ensure(default):
    if "extra" not in SharedState.__fields__:
        SharedState.add_var("extra", int, default)
        SharedState._create_setter("extra", SharedState.extra)

def first():
    calls.append("first")
    FIRST
    return rx.el.p("First", SharedState.label)

def second():
    calls.append("second")
    SECOND
    return rx.el.p("Second", SharedState.label)

app = rx.App()
app.add_page(first, route="/first")
app.add_page(second, route="/second")
"""

_EVALUATED = "rx.el.div(SharedState._evaluate(lambda state: rx.el.span(state.label)))"


@pytest.mark.usefixtures("forked_registration_context")
@pytest.mark.parametrize(
    ("first", "second", "edits"),
    [
        # A page adds a var and its setter to a state defined at import.
        (
            (
                "SharedState.add_var('extra', int, 3); "
                "SharedState._create_setter('extra', SharedState.extra)"
            ),
            "",
            [('"Second"', '"Later"', ["second"]), ("int, 3", "int, 4", ["first"])],
        ),
        # Both pages register the var only if the other has not.
        (
            "ensure(1)",
            "ensure(2)",
            [('"Second"', '"Later"', ["second"]), ('"First"', '"Earlier"', ["first"])],
        ),
        # A computed var evaluated from a function, as rx.dynamic does.
        (
            f"rx.el.div({_EVALUATED})",
            "",
            [('"Second"', '"Later"', ["second"]), ("rx.el.span", "rx.el.b", ["first"])],
        ),
        # Both pages claim names from the same family; later names take suffixes.
        (
            f"rx.el.div({_EVALUATED})",
            f"rx.el.div({_EVALUATED})",
            [('"Second"', '"Later"', None), ('"First"', '"Earlier"', None)],
        ),
    ],
    ids=["add_var", "ensure", "evaluate", "evaluate_twice"],
)
def test_members_added_to_imported_states_survive_reuse(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    first: str,
    second: str,
    edits: list[tuple[str, str, list[str] | None]],
):
    """Vars a page adds to an imported state must stay when only other pages run.

    Args:
        tmp_path: Isolated app project.
        monkeypatch: Fixture controlling module imports and build options.
        first: Statement run while the first page evaluates.
        second: Statement run while the second page evaluates.
        edits: Source replacements, each with the pages it must re-evaluate.
    """
    build = compiler_project(tmp_path, monkeypatch)
    source = tmp_path / "differential.py"
    text = _ADDED_MEMBERS.replace("FIRST", first).replace("SECOND", second)
    write_input(source, text)
    cached = tmp_path / ".web"
    assert build(cached, cache=True) == ["first", "second"]
    assert build(cached, cache=True) == []
    for step, (old, new, calls) in enumerate(edits):
        text = text.replace(old, new)
        write_input(source, text)
        evaluated = build(cached, cache=True)
        clean = tmp_path / f"clean-{step}"
        build(clean, cache=True)
        assert _outputs(cached) == _outputs(clean), step
        if calls is not None:
            assert evaluated == calls, step


@pytest.mark.parametrize(
    ("name", "value", "calls"),
    [
        # A config field read while building the app root.
        ("REFLEX_REACT_STRICT_MODE", "false", ["index", "about"]),
        # An environment setting read while compiling the contexts file.
        ("REFLEX_REACT_OWNER_STACKS", "1", ["index", "about"]),
        # A config field one page reads.
        ("REFLEX_TELEMETRY_ENABLED", "false", ["about"]),
    ],
)
def test_settings_from_the_environment_invalidate_their_outputs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    value: str,
    calls: list[str],
):
    """A setting no tracked file holds must still invalidate what it shaped.

    Args:
        tmp_path: Isolated app project.
        monkeypatch: Fixture controlling module imports and build options.
        name: The environment variable.
        value: Its new value.
        calls: The pages the change must re-evaluate.
    """
    for variable in (
        "REFLEX_REACT_STRICT_MODE",
        "REFLEX_REACT_OWNER_STACKS",
        "REFLEX_TELEMETRY_ENABLED",
    ):
        monkeypatch.delenv(variable, raising=False)
    build = compiler_project(tmp_path, monkeypatch)
    write_input(
        tmp_path / "differential.py",
        """import reflex as rx
from reflex_base.config import get_config
calls = []

class PageState(rx.State):
    counter: int = 7

def index():
    calls.append("index")
    return rx.el.p("Index", PageState.counter)

def about():
    calls.append("about")
    return rx.el.p(str(get_config().telemetry_enabled))

app = rx.App()
app.add_page(index, route="/")
app.add_page(about, route="/about")
""",
    )
    cached = tmp_path / ".web"
    assert build(cached, cache=True) == ["index", "about"]
    assert build(cached, cache=True) == []
    initial_root = (cached / "app/root.jsx").read_bytes()
    monkeypatch.setenv(name, value)
    assert build(cached, cache=True) == calls
    assert build(cached, cache=True) == []
    clean = tmp_path / "clean"
    build(clean, cache=True)
    if name == "REFLEX_REACT_STRICT_MODE":
        assert (clean / "app/root.jsx").read_bytes() != initial_root
    assert _outputs(cached) == _outputs(clean)


@pytest.mark.usefixtures("preserve_memo_registries")
def test_root_memos_survive_a_fresh_registry(tmp_path, monkeypatch):
    """Root wrappers register their memos only on the full compile path."""
    from reflex_base.components.memo import MEMOS

    build = compiler_project(tmp_path, monkeypatch)
    source = tmp_path / "differential.py"
    write_input(source, _APP)
    write_input(tmp_path / "message.md", "one")
    cached = tmp_path / ".web"
    MEMOS.clear()
    assert build(cached, cache=True) == ["index", "about"]
    manifest = disk_cache.load_manifest()
    assert manifest is not None
    assert sorted(
        key for record in manifest["memo_files"].values() for key in record["root_defs"]
    ) == [
        ["DefaultOverlayComponents", "reflex.app"],
        ["MemoizedToastProvider", "reflex.compiler.compiler"],
    ]
    MEMOS.clear()
    assert build(cached, cache=True) == []
    write_input(source, _APP.replace('"About"', '"Team"'))
    assert build(cached, cache=True) == ["about"]
    clean = tmp_path / "clean"
    MEMOS.clear()
    build(clean, cache=True)
    assert _outputs(cached) == _outputs(clean)


def test_clean_build_does_not_record_after_cached_build(tmp_path, monkeypatch):
    """The reference compile must never collect incremental dependencies."""
    build = compiler_project(tmp_path, monkeypatch)
    write_input(
        tmp_path / "differential.py",
        """import reflex as rx
from reflex.compiler import page_cache
calls = []

def index():
    calls.append("tracking" if page_cache._active_reads.get() is not None else "clean")
    return rx.el.p("Hello")

app = rx.App()
app.add_page(index, route="/")
""",
    )
    assert build(tmp_path / "cached", cache=True) == ["tracking"]
    assert build(tmp_path / "clean", cache=False) == ["clean"]
    assert build(tmp_path / "next", cache=True) == ["tracking"]


def test_page_analysis_once_per_evaluated_route(tmp_path, monkeypatch, mocker):
    """Dependency discovery and frontend projections must not repeat for one page."""
    from reflex.compiler import page_cache, page_results

    build = compiler_project(tmp_path, monkeypatch)
    source = tmp_path / "differential.py"
    write_input(source, _APP)
    write_input(tmp_path / "message.md", "one")
    cached = tmp_path / ".web"
    functions = [
        # App-level factories also have source files. Count page analysis only.
        mocker.spy(page_cache, "page_dependency_files"),
        mocker.spy(page_results, "_record_app_wraps"),
        mocker.spy(page_results, "_memo_keys"),
    ]
    assert build(cached, cache=True) == ["index", "about"]
    assert [fn.call_count for fn in functions] == [3, 3, 3]  # Includes the default 404.
    write_input(source, _APP.replace('"About"', '"Team"'))
    assert build(cached, cache=True) == ["about"]
    assert [fn.call_count for fn in functions] == [4, 4, 4]
    assert build(cached, cache=True) == []
    assert [fn.call_count for fn in functions] == [4, 4, 4]


def test_equal_template_inputs_skip_jsx_generation(tmp_path, monkeypatch, mocker):
    """A changed source with an identical frontend must stop before the template."""
    from reflex.compiler import templates

    build = compiler_project(tmp_path, monkeypatch)
    source = tmp_path / "differential.py"
    write_input(source, _APP)
    write_input(tmp_path / "message.md", "same")
    cached = tmp_path / ".web"
    render = mocker.spy(templates, "page_template")

    assert build(cached, cache=True) == ["index", "about"]
    assert render.call_count == 3
    original = _outputs(cached)
    before = disk_cache.load_manifest()
    assert before is not None

    write_input(source, _APP.replace("str(posts)", "str(list(posts))"))
    assert build(cached, cache=True) == ["index"]
    assert render.call_count == 3
    assert _outputs(cached) == original
    after = disk_cache.load_manifest()
    assert after is not None
    nodes = after["queries"]["nodes"]
    assert nodes["tree:index"]["digest"] != nodes["jsx:index"]["digest"]
    assert nodes["tree:index"]["changed_at"] == before["queries"]["revision"]
    assert nodes["jsx:index"]["changed_at"] == before["queries"]["revision"]
    assert nodes["jsx:index"]["verified_at"] == after["queries"]["revision"]

    write_input(source, _APP.replace("str(posts)", "str(posts) + '!'"))
    assert build(cached, cache=True) == ["index"]
    assert render.call_count == 4
    clean = tmp_path / "clean"
    assert build(clean, cache=True) == ["index", "about"]
    assert _outputs(cached) == _outputs(clean)


@pytest.mark.parametrize(
    "listing", ["os.listdir('posts')", "[e.name for e in os.scandir('posts')]"]
)
def test_shared_directory_listing_is_validated_after_removal(
    tmp_path, monkeypatch, listing
):
    """Both consumers of a cached directory read must see a deletion."""
    build = compiler_project(tmp_path, monkeypatch)
    source = tmp_path / "differential.py"
    directory = tmp_path / "posts"
    directory.mkdir()
    item = directory / "unusual.bin"
    write_input(item, "")
    write_input(
        source,
        f"""import functools
import os
import reflex as rx
calls = []

@functools.lru_cache()
def items():
    return str({listing})

def index():
    calls.append("index")
    return rx.el.p(items())

def about():
    calls.append("about")
    return rx.el.span(items())

app = rx.App()
app.add_page(index, route="/")
app.add_page(about, route="/about")
""",
    )
    cached = tmp_path / ".web"
    assert build(cached, cache=True) == ["index", "about"]
    assert build(cached, cache=True) == []
    item.unlink()
    rebuild.set_changed_hint({item})
    try:
        assert build(cached, cache=True) == ["index", "about"]
    finally:
        rebuild.set_changed_hint(None)
    assert build(cached, cache=True) == []
    clean = tmp_path / "clean"
    build(clean, cache=True)
    assert _outputs(cached) == _outputs(clean)


def test_lazy_import_keeps_the_evaluated_source_index(tmp_path, monkeypatch, mocker):
    """Adding a module during evaluation must refresh edges without re-parsing."""
    from reflex.compiler.analysis import ModuleAnalysis

    build = compiler_project(tmp_path, monkeypatch)
    source = tmp_path / "differential.py"
    write_input(source, _APP)
    write_input(tmp_path / "message.md", "first")
    helper = tmp_path / "sample_lazy_helper.py"
    write_input(helper, 'title = "Team"')
    monkeypatch.syspath_prepend(str(tmp_path))
    web = tmp_path / ".web"
    assert build(web, cache=True) == ["index", "about"]
    write_input(
        source,
        _APP.replace(
            'return rx.el.p("About", PageState.counter)',
            "from sample_lazy_helper import title\n    return rx.el.p(title, PageState.counter)",
        ),
    )
    parse = mocker.spy(ModuleAnalysis, "parse")
    try:
        assert build(web, cache=True) == ["about"]
        manifest = disk_cache.load_manifest()
        assert manifest is not None
        assert str(helper) in manifest["pages"]["about"]["deps"]
        assert [call.args[-1] for call in parse.call_args_list].count(str(source)) == 1
    finally:
        sys.modules.pop("sample_lazy_helper", None)


@pytest.mark.usefixtures("preserve_memo_registries")
def test_shared_user_memo_file_keeps_all_definitions(tmp_path, monkeypatch):
    """Import-time and page-local memos in one module must survive cache hits."""
    build = compiler_project(tmp_path, monkeypatch)
    source = tmp_path / "differential.py"
    code = """import reflex as rx
import os
calls = []

@rx.memo
def imported(text: rx.Var[str]) -> rx.Component:
    return rx.el.span(text)

@rx._x.compile_dependencies(env=["PAGE_LOCALE"])
def index():
    calls.append('index')

    @rx.memo
    def badge(text: rx.Var[str]) -> rx.Component:
        return rx.el.strong(text, os.getenv("PAGE_LOCALE", "one"))

    return rx.el.div(imported(text='title'), badge(text='label'))

def about():
    calls.append('about')

    @rx.memo
    def details(text: rx.Var[str]) -> rx.Component:
        return rx.el.em(text)

    return details(text="about")

@rx._x.compile_dependencies(env=["ADD_BADGE"])
def other():
    calls.append('other')
    if os.getenv("ADD_BADGE"):
        @rx.memo
        def extra(text: rx.Var[str]) -> rx.Component:
            return rx.el.i(text)
        return extra(text="extra")
    return rx.el.div('independent')

app = rx.App()
app.add_page(index, route="/")
app.add_page(about, route="/about")
app.add_page(other, route="/other")
"""
    monkeypatch.delenv("ADD_BADGE", raising=False)
    write_input(source, code)
    cached = tmp_path / ".web"
    assert build(cached, cache=True) == ["index", "about", "other"]
    initial = _outputs(cached)
    assert build(cached, cache=True) == []
    assert _outputs(cached) == initial
    monkeypatch.setenv("PAGE_LOCALE", "two")
    assert build(cached, cache=True) == ["index", "about"]
    assert _outputs(cached) != initial
    clean = tmp_path / "clean"
    build(clean, cache=True)
    assert _outputs(cached) == _outputs(clean)
    assert build(cached, cache=True) == []
    assert _outputs(cached) == _outputs(clean)
    for enabled in ("1", ""):
        monkeypatch.setenv("ADD_BADGE", enabled)
        evaluated = build(cached, cache=True)
        assert sorted(evaluated) == ["about", "index", "other"]
        clean = tmp_path / ("added" if enabled else "removed")
        build(clean, cache=True)
        assert _outputs(cached) == _outputs(clean)
        assert build(cached, cache=True) == []
        assert _outputs(cached) == _outputs(clean)


@pytest.mark.usefixtures("preserve_memo_registries")
def test_memo_only_rebuild_preserves_generated_refs(tmp_path, monkeypatch):
    """A lazy memo may first run inside a page or during a memo-only rewrite."""
    build = compiler_project(tmp_path, monkeypatch)
    source = tmp_path / "differential.py"
    code = """import reflex as rx
calls = []

@rx.memo
def footer() -> rx.Component:
    return rx.auto_scroll("Footer")

def index():
    calls.append("index")
    return footer()

app = rx.App()
app.add_page(index, route="/")
"""
    web = tmp_path / ".web"
    write_input(source, code)
    assert build(web, cache=True) == ["index"]
    initial = _outputs(web)

    # The memo tracks the entire module, but the page's function is unchanged.
    write_input(source, code + "# edited\n")
    assert build(web, cache=True) == []
    assert _outputs(web) == initial


_FONT_EDIT = ('{"font_size": "10px"}', '{"font_size": "20px"}')


def _app_with_imported_page(tmp_path, monkeypatch, option, style):
    """Set up independent page modules, one also exporting an app setting.

    Args:
        tmp_path: The project directory.
        monkeypatch: Test isolation.
        option: A keyword argument for the app constructor.
        style: The initial shared value, as Python source.

    Returns:
        The extra module path and a function to build the project.
    """
    build = compiler_project(tmp_path, monkeypatch)
    monkeypatch.syspath_prepend(str(tmp_path))
    for module in ("extra", "independent"):
        monkeypatch.delitem(sys.modules, module, raising=False)
    # The index page has no dependency on extra.py except via the app options.
    write_input(
        tmp_path / "independent.py",
        """import reflex as rx
calls = []

def index():
    calls.append("index")
    return rx.el.p("index")
""",
    )
    helper = tmp_path / "extra.py"
    code = f"""import reflex as rx
from independent import calls
page_style = {style}

def about():
    calls.append("about")
    return rx.el.p("about")
"""
    write_input(helper, code)
    write_input(
        tmp_path / "differential.py",
        f"""import reflex as rx
from extra import about, page_style
from independent import calls, index

app = rx.App({option})
app.add_page(index, route="/")
app.add_page(about, route="/about")
""",
    )

    def compile_app(web: Path) -> list[str]:
        """Reload both page modules on every compile, as a fresh process does.

        Args:
            web: Output directory for this build.

        Returns:
            The page functions evaluated during compilation.
        """
        try:
            return build(web, cache=True)
        finally:
            sys.modules.pop("extra", None)
            sys.modules.pop("independent", None)

    return helper, compile_app


@pytest.mark.parametrize(
    ("option", "artifact", "edit"),
    [
        ("style=page_style", "utils/theme.js", _FONT_EDIT),
        ("style={rx.el.p: page_style}", "app/routes/_index.jsx", _FONT_EDIT),
        (
            'head_components=[rx.el.meta(name="size", content=page_style["font_size"])]',
            "app/_document.js",
            _FONT_EDIT,
        ),
        (
            'html_custom_attrs={"data-size": page_style["font_size"]}',
            "app/_document.js",
            _FONT_EDIT,
        ),
        (
            'extra_app_wraps={(1, "Banner"): lambda _: rx.el.div(style=page_style)}',
            "app/root.jsx",
            _FONT_EDIT,
        ),
        (
            'theme=rx.theme(custom_attrs={"data-size": page_style["font_size"]})',
            "app/root.jsx",
            _FONT_EDIT,
        ),
        (
            "theme=rx.theme(**page_style)",
            "utils/context.jsx",
            ('{"appearance": "dark"}', '{"appearance": "light"}'),
        ),
        (
            "style={rx.el.p: page_style}",
            "app/routes/_index.jsx",
            (
                '{"font_size": rx.breakpoints(initial="11px", sm="22px")}',
                '{"font_size": dict(initial="11px", sm="22px")}',
            ),
        ),
    ],
    ids=[
        "global-style",
        "component-style",
        "head",
        "html-attrs",
        "wrapper",
        "theme",
        "appearance",
        "breakpoints",
    ],
)
def test_imported_app_options_invalidate_outputs(
    tmp_path, monkeypatch, option, artifact, edit
):
    """An imported module can provide both a page and app-wide inputs."""
    helper, compile_app = _app_with_imported_page(
        tmp_path, monkeypatch, option, edit[0]
    )
    web = tmp_path / ".web"
    clean = tmp_path / "clean"
    assert compile_app(web) == ["index", "about"]
    initial = (web / artifact).read_bytes()
    assert compile_app(web) == []
    write_input(helper, helper.read_text().replace(*edit))
    compile_app(web)
    assert compile_app(clean) == ["index", "about"]
    expected = (clean / artifact).read_bytes()
    assert expected != initial
    if edit == _FONT_EDIT:
        assert expected == initial.replace(b"10px", b"20px")
    assert _outputs(web) == _outputs(clean)
    assert compile_app(web) == []


@pytest.mark.parametrize(
    ("binding", "expression", "before", "after"),
    [
        ("from layout import sidebar as panel", "panel()", "sidebar", "footer"),
        ("import layout as panel", "panel.sidebar()", "import layout", "import second"),
    ],
)
def test_app_wrapper_tracks_reexports(
    tmp_path, monkeypatch, binding, expression, before, after
):
    """A page module can change a wrapper's binding without editing its definition."""
    for name in ("layout", "second"):
        monkeypatch.delitem(sys.modules, name, raising=False)
        write_input(
            tmp_path / f"{name}.py",
            f"""import reflex as rx

def sidebar():
    return rx.el.div(id="{name}-sidebar")

def footer():
    return rx.el.div(id="{name}-footer")
""",
        )
    source, compile_app = _app_with_imported_page(
        tmp_path,
        monkeypatch,
        f'extra_app_wraps={{(1, "Banner"): lambda _: {expression}}}',
        _FONT_EDIT[0],
    )
    entry = tmp_path / "differential.py"
    write_input(entry, entry.read_text().replace("about, page_style", "about, panel"))
    write_input(source, binding + "\n" + source.read_text())
    web = tmp_path / ".web"
    clean = tmp_path / "clean"
    try:
        assert compile_app(web) == ["index", "about"]
        assert compile_app(web) == []
        old = (web / "app/root.jsx").read_bytes()
        write_input(source, source.read_text().replace(before, after))
        compile_app(web)
        compile_app(clean)
        assert old != (clean / "app/root.jsx").read_bytes()
        assert _outputs(web) == _outputs(clean)
    finally:
        sys.modules.pop("layout", None)
        sys.modules.pop("second", None)


def test_static_app_wrapper_keeps_page_edits_local(tmp_path, monkeypatch):
    """A wrapper defined next to page imports need not depend on all of them."""
    source, compile_app = _app_with_imported_page(
        tmp_path,
        monkeypatch,
        'extra_app_wraps={(1, "Layout"): lambda _: rx.el.div(id="layout")}',
        _FONT_EDIT[0],
    )
    web = tmp_path / ".web"
    assert compile_app(web) == ["index", "about"]
    write_input(
        source, source.read_text().replace('rx.el.p("about")', 'rx.el.p("Team")')
    )
    assert compile_app(web) == ["about"]
    clean = tmp_path / "clean"
    assert compile_app(clean) == ["index", "about"]
    assert _outputs(web) == _outputs(clean)


@pytest.mark.parametrize("source", ["file", "new-file", "env"])
def test_app_factory_reads_invalidate_outputs(tmp_path, monkeypatch, source):
    """A wrapper or hydration fallback can read inputs outside page evaluation."""
    build = compiler_project(tmp_path, monkeypatch)
    banner = tmp_path / "banner.txt"
    monkeypatch.setenv("BANNER_TEXT", "first")
    if source == "file":
        write_input(banner, "first")
    if source == "env":
        option = "hydrate_fallback=banner"
        artifact = "utils/components/HydrateFallback.jsx"
    else:
        option = 'extra_app_wraps={(1, "Banner"): lambda _: banner()}'
        artifact = "app/root.jsx"
    write_input(
        tmp_path / "differential.py",
        f"""import os
from pathlib import Path
import reflex as rx
calls = []

def banner():
    path = Path("banner.txt")
    return rx.el.div(id=path.read_text() if path.exists() else os.getenv("BANNER_TEXT"))

def index():
    calls.append("index")
    return rx.el.p("index")

app = rx.App({option})
app.add_page(index, route="/")
""",
    )
    web = tmp_path / ".web"
    clean = tmp_path / "clean"
    assert build(web, cache=True) == ["index"]
    initial = (web / artifact).read_bytes()
    assert build(web, cache=True) == []
    if source == "env":
        monkeypatch.setenv("BANNER_TEXT", "later")
    else:
        write_input(banner, "later")
    build(web, cache=True)
    assert build(clean, cache=True) == ["index"]
    expected = (clean / artifact).read_bytes()
    assert expected != initial
    assert expected == initial.replace(b"first", b"later")
    assert _outputs(web) == _outputs(clean)
    assert build(web, cache=True) == []


def test_page_stylesheets_follow_their_files(tmp_path, monkeypatch):
    """A reused page's stylesheets follow their files, its links the files' names."""
    build = compiler_project(tmp_path, monkeypatch)
    assets = tmp_path / "assets"
    (assets / "pages" / "more").mkdir(parents=True)
    write_input(assets / "pages" / "base.css", "p { color: red; }")
    write_input(assets / "_colors.scss", "$accent: red;")
    write_input(assets / "theme.scss", '@import "colors";\nh1 { color: $accent; }')
    write_input(
        tmp_path / "differential.py",
        """import reflex as rx
calls = []

def index():
    calls.append("index")
    return rx.el.p("index")

def about():
    calls.append("about")
    return rx.el.p("about")

app = rx.App()
app.add_page(index, route="/", stylesheets=["/pages", "/theme.scss"])
app.add_page(about, route="/about")
""",
    )
    web = tmp_path / ".web"
    styles = web / "styles"
    assert build(web, cache=True) == ["index", "about"]
    assert build(web, cache=True) == []

    # Edits to the files, a sass import's too, leave the page as it is.
    write_input(assets / "pages" / "base.css", "p { color: blue; }")
    write_input(assets / "_colors.scss", "$accent: blue;")
    assert build(web, cache=True) == []
    assert (styles / "pages" / "base.css").read_text() == "p { color: blue; }"
    assert (styles / "theme.css").read_text() == "h1{color:blue}\n"

    # A file added below the directory gets a link.
    write_input(assets / "pages" / "more" / "extra.css", "a { color: red; }")
    assert build(web, cache=True) == ["index"]
    assert build(web, cache=True) == []
    assert build(tmp_path / "clean", cache=True) == ["index", "about"]
    assert _outputs(web) == _outputs(tmp_path / "clean")

    # A namesake renames the compiled sass file the page links.
    write_input(assets / "theme.css", "h2 { color: red; }")
    assert build(web, cache=True) == ["index"]
    assert build(web, cache=True) == []
    assert build(tmp_path / "namesake", cache=True) == ["index", "about"]
    route = Path("app/routes/_index.jsx")
    assert (web / route).read_text() == (tmp_path / "namesake" / route).read_text()
    assert (styles / "theme.scss.css").read_text() == "h1{color:blue}\n"


def test_stylesheet_linked_in_a_rebuild_reaches_the_vite_allowlist(
    tmp_path, monkeypatch
):
    """The first stylesheet an incremental rebuild links lets Vite serve assets."""
    build = compiler_project(tmp_path, monkeypatch)
    styles = tmp_path / "assets" / "styles"
    styles.mkdir(parents=True)
    write_input(
        tmp_path / "differential.py",
        """import reflex as rx
calls = []

def index():
    calls.append("index")
    return rx.el.p("index")

app = rx.App(stylesheets=["/styles"])
app.add_page(index, route="/")
""",
    )
    web = tmp_path / ".web"
    assert build(web, cache=True) == ["index"]
    write_input(styles / "base.css", "p { color: red; }")
    assert build(web, cache=True) == []
    assert build(tmp_path / "clean", cache=True) == ["index"]
    assert _outputs(web) == _outputs(tmp_path / "clean")


def test_reused_pages_compile_a_shared_stylesheet_once(tmp_path, monkeypatch):
    """Reused pages that share a sass file compile it once per rebuild."""
    import sass

    build = compiler_project(tmp_path, monkeypatch)
    assets = tmp_path / "assets"
    assets.mkdir()
    write_input(assets / "_colors.scss", "$accent: red;")
    write_input(assets / "theme.scss", '@import "colors";\nh1 { color: $accent; }')
    write_input(
        tmp_path / "differential.py",
        """import reflex as rx
calls = []

def index():
    calls.append("index")
    return rx.el.p("index")

def about():
    calls.append("about")
    return rx.el.p("about")

app = rx.App()
app.add_page(index, route="/", stylesheets=["/theme.scss"])
app.add_page(about, route="/about", stylesheets=["/theme.scss"])
""",
    )
    web = tmp_path / ".web"
    assert build(web, cache=True) == ["index", "about"]

    compiled = []
    sass_compile = sass.compile

    def counting_compile(**kwargs):
        compiled.append(Path(kwargs["filename"]).name)
        return sass_compile(**kwargs)

    monkeypatch.setattr(sass, "compile", counting_compile)
    write_input(assets / "_colors.scss", "$accent: blue;")
    assert build(web, cache=True) == []
    assert compiled == ["theme.scss"]
    assert (web / "styles" / "theme.css").read_text() == "h1{color:blue}\n"
