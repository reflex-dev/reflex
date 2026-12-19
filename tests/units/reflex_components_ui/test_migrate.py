"""The migration from the Radix components of rx to rx.ui.

Each directory of ``migrate_fixtures`` is an app: ``before`` is the app as
written, ``after`` holds every file the migration changes as it must leave
it, and ``report.txt`` is the whole report. The files end in ``.txt`` so that
no linter of the repository reads them.
"""

from pathlib import Path

import pytest
from reflex_base.registry import RegistrationContext
from reflex_components_ui import migrate
from reflex_components_ui.style.lower import _SPACING_SHORTHANDS
from ui_parity import allowlist

FIXTURES = Path(__file__).parent / "migrate_fixtures"
GUIDE = Path(__file__).parents[3] / "docs" / "styling" / "rx-ui-migration.md"

# The options of each fixture app.
CASES = {
    "names": {},
    "radix_gone": {},
    "radix_kept": {},
    "app_theme": {},
    "styles": {},
    "fix_spacing": {"fix_spacing": True},
}


# The line endings an app is written with: a checkout on Windows may turn the
# ones of the fixtures into CRLF.
NEWLINES = {"lf": "\n", "crlf": "\r\n"}


def _fixture(source: Path, newline: str = "\n") -> dict[str, str]:
    """Read a tree of fixture files.

    Args:
        source: The fixture tree.
        newline: The line ending to give every line.

    Returns:
        The text of every file, by its path relative to the tree without the
        ``.txt``.
    """
    return {
        file.relative_to(source).as_posix().removesuffix(".txt"): (
            file.read_bytes().decode().replace("\r\n", "\n").replace("\n", newline)
        )
        for file in sorted(source.rglob("*.txt"))
    }


def _copy(source: Path, target: Path, newline: str = "\n") -> dict[str, str]:
    """Copy a tree of fixture files, dropping their ``.txt``.

    Args:
        source: The fixture tree.
        target: Where the files go.
        newline: The line ending to give every line.

    Returns:
        The text of every file, by its path relative to the tree.
    """
    files = _fixture(source, newline)
    for name, text in files.items():
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        (target / name).write_bytes(text.encode())
    return files


def _tree(root: Path) -> dict[str, str]:
    """Read every file of a tree.

    Args:
        root: The tree.

    Returns:
        The text of every file, by its path relative to the tree.
    """
    return {
        file.relative_to(root).as_posix(): file.read_bytes().decode()
        for file in sorted(root.rglob("*"))
        if file.is_file()
    }


def _app(root: Path, app: str, config: str) -> None:
    """Write an app of one page, byte for byte, as text mode on Windows would not.

    Args:
        root: Where the app is written.
        app: The source of app/app.py.
        config: The source of rxconfig.py.
    """
    (root / "app").mkdir()
    (root / "app" / "app.py").write_bytes(app.encode())
    (root / "rxconfig.py").write_bytes(config.encode())


def _write(result: migrate.Result) -> None:
    """Write the changes of a migration.

    Args:
        result: The migration.
    """
    for path, (_, new) in result.changes.items():
        path.write_bytes(new.encode())


@pytest.mark.parametrize("newline", sorted(NEWLINES))
@pytest.mark.parametrize("case", sorted(CASES))
def test_fixture_app(case: str, newline: str, tmp_path: Path):
    """An app migrates to its expected files and report, and only once.

    The lines the migration writes end as the lines of the file do.

    Args:
        case: The fixture app.
        newline: The line endings of the app.
        tmp_path: Where the app is copied.
    """
    expected = _copy(FIXTURES / case / "before", tmp_path, NEWLINES[newline])
    expected.update(_fixture(FIXTURES / case / "after", NEWLINES[newline]))
    result = migrate.migrate([tmp_path], **CASES[case])
    _write(result)
    assert _tree(tmp_path) == expected
    report = "".join(item.format(tmp_path) + "\n" for item in result.items)
    assert report == (FIXTURES / case / "report.txt").read_text(encoding="utf-8")
    again = migrate.migrate([tmp_path], **CASES[case])
    assert again.changes == {}


def test_untouched_files(tmp_path: Path):
    """Files with nothing to migrate are left as they are, byte for byte.

    Args:
        tmp_path: Where the app is copied.
    """
    _copy(FIXTURES / "names" / "before", tmp_path)
    result = migrate.migrate([tmp_path])
    assert sorted(path.relative_to(tmp_path).as_posix() for path in result.changes) == [
        "app/app.py",
        "rxconfig.py",
    ]


def test_files_without_their_rxconfig(tmp_path: Path):
    """A migration of files leaves the rxconfig.py of their app alone.

    Args:
        tmp_path: Where the app is copied.
    """
    _copy(FIXTURES / "radix_gone" / "before", tmp_path)
    result = migrate.migrate([tmp_path / "app"])
    assert list(result.changes) == [tmp_path / "app" / "app.py"]
    assert result.items == []


@pytest.mark.parametrize("newline", sorted(NEWLINES))
def test_main_check_and_diff(
    newline: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
):
    """--check changes nothing and fails, --diff prints the diff, and a run writes.

    The diff is printed with the newlines of the terminal, whatever the line
    endings of the files.

    Args:
        newline: The line endings of the app.
        tmp_path: Where the app is copied.
        monkeypatch: Changes the working directory.
        capsys: Captures the output.
    """
    files = _copy(FIXTURES / "app_theme" / "before", tmp_path, NEWLINES[newline])
    monkeypatch.chdir(tmp_path)
    assert migrate.main([".", "--check", "--diff"]) == 1
    assert _tree(tmp_path) == files
    assert capsys.readouterr().out == (
        "--- a/app/app.py\n"
        "+++ b/app/app.py\n"
        "@@ -2,17 +2,10 @@\n"
        " \n"
        " \n"
        " def index() -> rx.Component:\n"
        '-    return rx.center(rx.text("Hello"))\n'
        '+    return rx.ui.center(rx.ui.text("Hello"))\n'
        " \n"
        " \n"
        " app = rx.App(\n"
        "-    theme=rx.theme(\n"
        "-        rx.theme_panel(),\n"
        '-        accent_color="orange",\n'
        '-        radius="none",\n'
        "-        has_background=True,\n"
        '-        style={"color": "red"},\n'
        "-    ),\n"
        '     style={"font_family": "Inter"},\n'
        " )\n"
        " app.add_page(index)\n"
        "--- a/rxconfig.py\n"
        "+++ b/rxconfig.py\n"
        "@@ -2,4 +2,9 @@\n"
        " \n"
        " config = rx.Config(\n"
        '     app_name="app",\n'
        "+    plugins=[rx.plugins.UIPlugin(theme=rx.ui.Theme(\n"
        '+        accent_color="orange",\n'
        '+        radius="none",\n'
        "+        has_background=True,\n"
        "+    ))],\n"
        " )\n"
        "app/app.py:10:9: [theme] rx.ui.Theme takes no child: left out of the theme "
        "of UIPlugin. Render it in the page, or wrap the page in rx.ui.theme(...).\n"
        "app/app.py:14:9: [theme] rx.ui.Theme takes no option style: left out of the "
        "theme of UIPlugin. Render it in the page, or wrap the page in "
        "rx.ui.theme(...).\n"
        "2 files would change, 2 items to review.\n"
    )
    assert migrate.main(["."]) == 0
    capsys.readouterr()
    assert _tree(tmp_path) != files
    assert migrate.main([".", "--check"]) == 0
    assert capsys.readouterr().out == "0 files would change, 0 items to review.\n"


def test_probes_leave_the_rxconfig_of_the_app_unrun(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """The components the migration probes are built without the app's config.

    Loading it would run the app's ``rxconfig.py``, which ``--check`` must not
    do, and leave its bytecode in the app.

    Args:
        tmp_path: Where the app is copied.
        monkeypatch: Changes the working directory.
    """
    files = _copy(FIXTURES / "app_theme" / "before", tmp_path)
    monkeypatch.chdir(tmp_path)
    # The probes of an earlier test would answer without building anything.
    for probe in (migrate._builds, migrate._probe, migrate._bare_lengths):
        probe.cache_clear()
    assert migrate.main([".", "--check"]) == 1
    assert RegistrationContext.get()._config is None
    assert sorted(path.name for path in tmp_path.iterdir()) == ["app", "rxconfig.py"]
    assert _tree(tmp_path) == files


def test_app_theme_with_names_stays(tmp_path: Path):
    """A theme of App whose options use names of its file stays where it is.

    Moved to rxconfig.py, the names would be undefined there.

    Args:
        tmp_path: Where the app is written.
    """
    app = (
        "import reflex as rx\n"
        "\n"
        'ACCENT = "orange"\n'
        "app = rx.App(theme=rx.theme(accent_color=ACCENT))\n"
    )
    config = 'import reflex as rx\n\nconfig = rx.Config(app_name="app")\n'
    _app(tmp_path, app, config)
    result = migrate.migrate([tmp_path])
    _write(result)
    assert _tree(tmp_path) == {
        "app/app.py": app,
        "rxconfig.py": (
            "import reflex as rx\n"
            "\n"
            'config = rx.Config(app_name="app", '
            "plugins=[rx.plugins.UIPlugin()])\n"
        ),
    }
    assert [item.format(tmp_path) for item in result.items] == [
        (
            "app/app.py:4:14: [theme] the theme of App uses names of its file, "
            "which are not defined in rxconfig.py: it stays, and UIPlugin has the "
            "default theme. Give UIPlugin an rx.ui.Theme(...) with the same "
            "options yourself."
        )
    ]


def test_app_theme_stays_when_ui_plugin_is_already_configured(tmp_path: Path):
    """A theme of App stays when rxconfig.py already has UIPlugin.

    The codemod leaves an existing UIPlugin alone, so the options of the theme
    of App have nowhere to go: removing App(theme=...) would lose them.

    Args:
        tmp_path: Where the app is written.
    """
    app = 'import reflex as rx\n\napp = rx.App(theme=rx.theme(accent_color="orange"))\n'
    config = (
        "import reflex as rx\n"
        "\n"
        'config = rx.Config(app_name="app", plugins=[rx.plugins.UIPlugin()])\n'
    )
    _app(tmp_path, app, config)
    result = migrate.migrate([tmp_path])
    _write(result)
    assert _tree(tmp_path) == {"app/app.py": app, "rxconfig.py": config}
    assert [item.format(tmp_path) for item in result.items] == [
        (
            "app/app.py:3:14: [theme] rxconfig.py already has UIPlugin, which "
            "the migration leaves as it is: App(theme=...) stays. Give UIPlugin "
            "an rx.ui.Theme(...) with the same options yourself, then remove it."
        )
    ]


def test_unchecked_state_component_stays(tmp_path: Path):
    """A component built in a state that cannot be probed stays on rx.

    The icon of the button is not a literal, so the probe builds the button
    without a child, which rx.ui refuses: that tells nothing of whether it
    renders from state, which it does not.

    Args:
        tmp_path: Where the app is written.
    """
    app = (
        "import reflex as rx\n"
        "\n"
        "\n"
        "class State(rx.State):\n"
        "    @rx.var\n"
        "    def like(self) -> rx.Component:\n"
        '        return rx.icon_button(rx.icon("heart"))\n'
    )
    _app(tmp_path, app, 'import reflex as rx\n\nconfig = rx.Config(app_name="app")\n')
    result = migrate.migrate([tmp_path])
    _write(result)
    assert _tree(tmp_path)["app/app.py"] == app
    assert [item.format(tmp_path) for item in result.items] == [
        (
            "app/app.py:7:16: [state] rx.icon_button is built in a state, and "
            "kept: rx.ui.icon_button does not build from the literal children "
            "of the call, so whether it renders from state is unknown."
        )
    ]


def test_local_names_are_not_the_module(tmp_path: Path):
    """A parameter or local named as the reflex module or an import is left alone.

    Args:
        tmp_path: Where the app is written.
    """
    app = (
        "import reflex as rx\n"
        "from reflex import text\n"
        "\n"
        "\n"
        "def page(rx):\n"
        '    return rx.box("Hello")\n'
        "\n"
        "\n"
        "def other():\n"
        "    text = rx.heading\n"
        '    return text("Hi")\n'
        "\n"
        "\n"
        "def index():\n"
        '    return page(rx.ui), rx.box("World")\n'
    )
    _app(tmp_path, app, 'import reflex as rx\n\nconfig = rx.Config(app_name="app")\n')
    result = migrate.migrate([tmp_path])
    _write(result)
    assert _tree(tmp_path)["app/app.py"] == (
        "import reflex as rx\n"
        "from reflex import text\n"
        "\n"
        "\n"
        "def page(rx):\n"
        '    return rx.box("Hello")\n'
        "\n"
        "\n"
        "def other():\n"
        "    text = rx.ui.heading\n"
        '    return text("Hi")\n'
        "\n"
        "\n"
        "def index():\n"
        '    return page(rx.ui), rx.ui.box("World")\n'
    )
    assert [item.format(tmp_path) for item in result.items] == [
        (
            "app/app.py:2:20: [kept] text stays imported from reflex for the use "
            "that stays on rx, and so do its other uses: name them rx.ui.text to "
            "migrate them."
        ),
        (
            "app/app.py:5:1: [unresolved] page binds rx itself: its uses of it "
            "are not migrated. Check them by hand."
        ),
        (
            "app/app.py:9:1: [unresolved] other binds text itself: its uses of "
            "it are not migrated. Check them by hand."
        ),
    ]


def test_names_bound_in_a_nested_function_are_its_own(tmp_path: Path):
    """A helper that binds rx itself hides it in the helper, not around it.

    Args:
        tmp_path: Where the app is written.
    """
    app = (
        "import reflex as rx\n"
        "\n"
        "\n"
        "def index():\n"
        "    def helper():\n"
        "        rx = None\n"
        "        return rx\n"
        "\n"
        '    return rx.box("Hello")\n'
    )
    _app(tmp_path, app, 'import reflex as rx\n\nconfig = rx.Config(app_name="app")\n')
    result = migrate.migrate([tmp_path])
    _write(result)
    assert _tree(tmp_path)["app/app.py"] == app.replace("rx.box", "rx.ui.box")
    assert [item.format(tmp_path) for item in result.items] == [
        (
            "app/app.py:5:5: [unresolved] helper binds rx itself: its uses of it "
            "are not migrated. Check them by hand."
        )
    ]


def test_uses_of_a_hidden_module_keep_radix(tmp_path: Path):
    """Components a function reaches through its own rx may be Radix: its plugin stays.

    Args:
        tmp_path: Where the app is written.
    """
    app = 'import reflex as rx\n\n\ndef page(rx):\n    return rx.box("Hello")\n'
    config = (
        "import reflex as rx\n"
        "\n"
        'config = rx.Config(app_name="app", plugins=[rx.plugins.RadixThemesPlugin()])\n'
    )
    _app(tmp_path, app, config)
    result = migrate.migrate([tmp_path])
    _write(result)
    assert _tree(tmp_path) == {
        "app/app.py": app,
        "rxconfig.py": (
            "import reflex as rx\n"
            "\n"
            'config = rx.Config(app_name="app", plugins=[rx.plugins.RadixThemesPlugin(), '
            "rx.plugins.UIPlugin()])\n"
        ),
    }
    assert [item.format(tmp_path) for item in result.items] == [
        (
            "app/app.py:4:1: [unresolved] page binds rx itself: its uses of it "
            "are not migrated. Check them by hand."
        ),
        (
            "rxconfig.py:3:45: [config] RadixThemesPlugin stays, for the Radix "
            "components that remain: app/app.py:5:12 (rx.box)."
        ),
    ]


def test_local_import_of_reflex_is_checked_as_the_import(tmp_path: Path):
    """A component imported from reflex inside a function is no local of its own.

    Built in a state, it goes through the check of a component built in a
    state as the import at the top of the file does.

    Args:
        tmp_path: Where the app is written.
    """
    app = (
        "import reflex as rx\n"
        "\n"
        "\n"
        "class State(rx.State):\n"
        "    @rx.var\n"
        "    def go(self) -> rx.Component:\n"
        "        from reflex import button\n"
        "\n"
        '        return button("Go")\n'
    )
    _app(tmp_path, app, 'import reflex as rx\n\nconfig = rx.Config(app_name="app")\n')
    result = migrate.migrate([tmp_path])
    _write(result)
    assert _tree(tmp_path)["app/app.py"] == app
    assert [item.format(tmp_path) for item in result.items] == [
        (
            "app/app.py:7:28: [kept] button stays imported from reflex for the "
            "use that stays on rx, and so do its other uses: name them "
            "rx.ui.button to migrate them."
        ),
        (
            "app/app.py:9:16: [state] rx.button is built in a state, and kept: "
            'rx.ui.button: the style "backgroundColor" has conditions ("default", '
            '"@media (hover: hover)", ":is([data-state=\'open\'], [data-open])", '
            "\":active:not(:is([data-state='open'], [data-open]))\", "
            '"[data-disabled]"), which a component rendered from state cannot '
            "apply: its code is evaluated in the browser and never reaches the "
            "StyleX compiler. Use an unconditional value there, or render the "
            "component in a page and show it with rx.cond."
        ),
    ]


def test_import_with_skipped_uses_stays(tmp_path: Path):
    """An import a function may still read under a name it binds stays on reflex.

    Args:
        tmp_path: Where the app is written.
    """
    app = (
        "from reflex import text\n"
        "\n"
        "\n"
        "def other(flag):\n"
        "    if flag:\n"
        "        text = str\n"
        '    return text("Hi")\n'
    )
    _app(tmp_path, app, 'import reflex as rx\n\nconfig = rx.Config(app_name="app")\n')
    result = migrate.migrate([tmp_path])
    _write(result)
    assert _tree(tmp_path)["app/app.py"] == app
    assert [item.format(tmp_path) for item in result.items] == [
        (
            "app/app.py:1:20: [kept] text stays imported from reflex for the use "
            "that stays on rx, and so do its other uses: name them rx.ui.text to "
            "migrate them."
        ),
        (
            "app/app.py:4:1: [unresolved] other binds text itself: its uses of it "
            "are not migrated. Check them by hand."
        ),
    ]


# Each binding or read of a name the file binds to reflex, in an app that
# starts "import reflex as rx" and keeps RadixThemesPlugin: the page, what it
# becomes (None when it stays as written), the whole report, and whether
# RadixThemesPlugin stays beside UIPlugin.
SCOPES: dict[str, tuple[str, str | None, list[str], bool]] = {
    "import_reflex_as_rx": (
        'def page():\n    import reflex as rx\n\n    return rx.box("Go")\n',
        'def page():\n    import reflex as rx\n\n    return rx.ui.box("Go")\n',
        [],
        False,
    ),
    "from_reflex_import_button": (
        'def page():\n    from reflex import button\n\n    return button("Go")\n',
        'def page():\n    from reflex_components_ui import button\n\n    return button("Go")\n',
        [],
        False,
    ),
    "from_reflex_import_button_as_b": (
        'def page():\n    from reflex import button as b\n\n    return b("Go")\n',
        'def page():\n    from reflex_components_ui import button as b\n\n    return b("Go")\n',
        [],
        False,
    ),
    "from_reflex_import_el_as_rx": (
        'def page():\n    from reflex import el as rx\n\n    return rx.button("Go")\n',
        None,
        [
            "app/app.py:4:1: [unresolved] page binds rx itself: its uses of it are not migrated. Check them by hand.",
            "rxconfig.py:3:45: [config] RadixThemesPlugin stays, for the Radix components that remain: app/app.py:7:12 (rx.button).",
        ],
        True,
    ),
    "import_reflex_el_as_rx": (
        'def page():\n    import reflex.el as rx\n\n    return rx.button("Go")\n',
        None,
        [
            "app/app.py:4:1: [unresolved] page binds rx itself: its uses of it are not migrated. Check them by hand.",
            "rxconfig.py:3:45: [config] RadixThemesPlugin stays, for the Radix components that remain: app/app.py:7:12 (rx.button).",
        ],
        True,
    ),
    "parameter": (
        'def page(rx):\n    return rx.box("Go")\n',
        None,
        [
            "app/app.py:4:1: [unresolved] page binds rx itself: its uses of it are not migrated. Check them by hand.",
            "rxconfig.py:3:45: [config] RadixThemesPlugin stays, for the Radix components that remain: app/app.py:5:12 (rx.box).",
        ],
        True,
    ),
    "assignment": (
        'def page():\n    rx = make()\n    return rx.box("Go")\n',
        None,
        [
            "app/app.py:4:1: [unresolved] page binds rx itself: its uses of it are not migrated. Check them by hand.",
            "rxconfig.py:3:45: [config] RadixThemesPlugin stays, for the Radix components that remain: app/app.py:6:12 (rx.box).",
        ],
        True,
    ),
    "nested_helper": (
        'def page():\n    def helper():\n        rx = None\n        return rx\n\n    return rx.box("Go")\n',
        'def page():\n    def helper():\n        rx = None\n        return rx\n\n    return rx.ui.box("Go")\n',
        [
            "app/app.py:5:5: [unresolved] helper binds rx itself: its uses of it are not migrated. Check them by hand.",
            "rxconfig.py:3:45: [config] RadixThemesPlugin stays, for the Radix components that remain: app/app.py:7:16 (rx).",
        ],
        True,
    ),
    "comprehension": (
        'def page(items):\n    return [rx.box(rx) for rx in items], rx.text("Go")\n',
        'def page(items):\n    return [rx.box(rx) for rx in items], rx.ui.text("Go")\n',
        [
            "app/app.py:5:12: [unresolved] a comprehension binds rx itself: its uses of it are not migrated. Check them by hand.",
            "rxconfig.py:3:45: [config] RadixThemesPlugin stays, for the Radix components that remain: app/app.py:5:13 (rx.box), app/app.py:5:20 (rx).",
        ],
        True,
    ),
    "lambda": (
        'page = lambda rx: rx.box("Go")\nother = rx.text("Go")\n',
        'page = lambda rx: rx.box("Go")\nother = rx.ui.text("Go")\n',
        [
            "app/app.py:4:8: [unresolved] a lambda binds rx itself: its uses of it are not migrated. Check them by hand.",
            "rxconfig.py:3:45: [config] RadixThemesPlugin stays, for the Radix components that remain: app/app.py:4:19 (rx.box).",
        ],
        True,
    ),
    "global": (
        'def page():\n    global rx\n    return rx.box("Go")\n',
        'def page():\n    global rx\n    return rx.ui.box("Go")\n',
        [],
        False,
    ),
    "greptile_default_comprehension": (
        'def page(rx=rx):\n    return [rx.text(x) for x in ("Hello",)]\n',
        None,
        [
            "app/app.py:4:1: [unresolved] page binds rx itself: its uses of it are not migrated. Check them by hand.",
            "app/app.py:4:13: [unresolved] the module rx is passed on as a value: the components reached through it are not migrated. Pass rx.ui, or name them.",
            "rxconfig.py:3:45: [config] RadixThemesPlugin stays, for the Radix components that remain: app/app.py:4:13 (rx), app/app.py:5:13 (rx.text).",
        ],
        True,
    ),
    "nested_comprehension": (
        'def page(rx):\n    return [[rx.text(x) for x in row] for row in (("a",),)]\n',
        None,
        [
            "app/app.py:4:1: [unresolved] page binds rx itself: its uses of it are not migrated. Check them by hand.",
            "rxconfig.py:3:45: [config] RadixThemesPlugin stays, for the Radix components that remain: app/app.py:5:14 (rx.text).",
        ],
        True,
    ),
    "generator": (
        'def page(rx):\n    return list(rx.text(x) for x in ("a",))\n',
        None,
        [
            "app/app.py:4:1: [unresolved] page binds rx itself: its uses of it are not migrated. Check them by hand.",
            "rxconfig.py:3:45: [config] RadixThemesPlugin stays, for the Radix components that remain: app/app.py:5:17 (rx.text).",
        ],
        True,
    ),
    "lambda_in_function": (
        'def page(rx):\n    make = lambda: rx.box("Go")\n    return make()\n',
        None,
        [
            "app/app.py:4:1: [unresolved] page binds rx itself: its uses of it are not migrated. Check them by hand.",
            "rxconfig.py:3:45: [config] RadixThemesPlugin stays, for the Radix components that remain: app/app.py:5:20 (rx.box).",
        ],
        True,
    ),
    "decorator": (
        'def page(rx):\n    @rx.memo\n    def inner():\n        return rx.box("Go")\n\n    return inner\n',
        None,
        [
            "app/app.py:4:1: [unresolved] page binds rx itself: its uses of it are not migrated. Check them by hand.",
            "rxconfig.py:3:45: [config] RadixThemesPlugin stays, for the Radix components that remain: app/app.py:7:16 (rx.box).",
        ],
        True,
    ),
    "default_argument": (
        'def page(ns, box=rx.box):\n    return box("Go")\n',
        'def page(ns, box=rx.ui.box):\n    return box("Go")\n',
        [],
        False,
    ),
}


@pytest.mark.parametrize("case", SCOPES)
def test_local_bindings_hide_reflex_unless_they_bind_it(case: str, tmp_path: Path):
    """A name bound in a scope is the binding of the file only when it binds the same.

    ``import reflex as rx`` and ``from reflex import button`` bind what the
    file binds those names to; anything else hides the name in that scope,
    whose uses of it stay as written. RadixThemesPlugin stays for every
    reference that may still reach a Radix component, wherever it is read.

    Args:
        case: The binding.
        tmp_path: Where the app is written.
    """
    page, migrated, reports, kept = SCOPES[case]
    header = "import reflex as rx\n\n\n"
    radix = "rx.plugins.RadixThemesPlugin()"
    _app(
        tmp_path,
        header + page,
        f'import reflex as rx\n\nconfig = rx.Config(app_name="app", plugins=[{radix}])\n',
    )
    result = migrate.migrate([tmp_path])
    _write(result)
    plugins = f"{radix}, rx.plugins.UIPlugin()" if kept else "rx.plugins.UIPlugin()"
    assert _tree(tmp_path) == {
        "app/app.py": header + (page if migrated is None else migrated),
        "rxconfig.py": (
            f'import reflex as rx\n\nconfig = rx.Config(app_name="app", plugins=[{plugins}])\n'
        ),
    }
    assert [item.format(tmp_path) for item in result.items] == reports


def test_reports_follow_the_allowlist():
    """The codemod reports every prop difference the parity allowlist records."""
    entries = allowlist.load().api
    spacing = [entry for entry in entries if entry.kind == "style"]
    # A length without a unit is reported through the error rx.ui gives it.
    assert [(entry.component, sorted(entry.names)) for entry in spacing] == [
        ("*", sorted(_SPACING_SHORTHANDS)),
        ("*", ["length without a unit"]),
    ]
    # The codemod reads a namespace and its root as one component.
    props = {
        (entry.component.removesuffix(".root"), name)
        for entry in entries
        if entry.kind == "prop"
        for name in entry.names
    }
    # The other notes are of props rx.ui has as well, which have no effect.
    no_effect = {
        ("scroll_area", "type"),
        ("scroll_area", "scroll_hide_delay"),
        *(
            (component, prop)
            for component in ("checkbox_group", "checkbox_cards")
            for prop in ("orientation", "loop")
        ),
    }
    assert props == set(migrate._PROP_NOTES) - no_effect


def test_guide_lists_the_allowlist():
    """The behaviour differences of the migration guide are those of the allowlist."""
    text = GUIDE.read_text(encoding="utf-8")
    start = "<!-- differences: generated by `uv run python scripts/ui_parity.py differences` -->\n"
    end = "\n\n<!-- end of differences -->"
    section = text[text.index(start) + len(start) : text.index(end)]
    assert section == allowlist.differences_markdown(allowlist.load())
