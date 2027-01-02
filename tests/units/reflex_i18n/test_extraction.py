"""Tests for extraction keywords: literal arguments of an app's own calls as messages."""

import sys
from pathlib import Path

import pytest
from babel.messages.pofile import read_po
from reflex_base.config import get_config
from reflex_i18n import ExtractKeyword, I18nPlugin
from reflex_i18n.cli import i18n_cli, scan_sources
from reflex_i18n.config import set_active_i18n_config

_BLOCKS = """
from dataclasses import dataclass


def instruction(title, text):
    return title, text


def check_list(*texts, mark=None):
    return texts


def drawing(markup, *texts):
    return markup, texts


def menu_item(context, label):
    return label


def count_label(singular, plural, count):
    return singular


@dataclass
class FactRow:
    label: str = ""
    value: str = ""
"""

_KEYWORDS = (
    ExtractKeyword("mylib.blocks.instruction", messages=[(0, "title"), (1, "text")]),
    ExtractKeyword("mylib.blocks.check_list", messages_from=0),
    ExtractKeyword("mylib.blocks.drawing", messages_from=1),
    ExtractKeyword(
        "mylib.blocks.menu_item", messages=[(1, "label")], context=(0, "context")
    ),
    ExtractKeyword("mylib.blocks.count_label", messages=[0], plural=1),
    ExtractKeyword("mylib.blocks.FactRow", messages=[(0, "label"), (1, "value")]),
)


def _write_lib(root: Path, **modules: str) -> Path:
    """Write the mylib package: its blocks module and the given modules.

    Args:
        root: The directory to create the package in.
        modules: The source of each further module, by its name.

    Returns:
        The package directory.
    """
    lib = root / "mylib"
    lib.mkdir(parents=True, exist_ok=True)
    (lib / "__init__.py").write_text(modules.pop("__init__", ""), encoding="utf-8")
    (lib / "blocks.py").write_text(_BLOCKS, encoding="utf-8")
    for name, source in modules.items():
        path = lib / f"{name.replace('.', '/')}.py"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
    return lib


def _messages(lib: Path) -> list[tuple[object, object, object]]:
    """Extract the package's messages with the test keywords.

    Args:
        lib: The package directory.

    Returns:
        Each message's id, context and locations.
    """
    catalog = scan_sources(lib, keywords=_KEYWORDS)
    return [(m.id, m.context, m.locations) for m in catalog if m.id]


def test_literal_arguments_of_keyword_calls_are_messages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.chdir(tmp_path)
    lib = _write_lib(
        tmp_path,
        page=(
            "from mylib import blocks as b\n"
            "from reflex_i18n import N_\n"
            'steps = [b.instruction("Open the menu", "Press the menu key.")]\n'
            'row = b.FactRow(value="230 V", label="Voltage")\n'
            "items = b.check_list(\n"
            '    "Power on",\n'
            '    "Wait for the beep",\n'
            "    mark=icon,\n"
            ")\n"
            'b.drawing("<svg/>", "1", N_("2"), *more, "after a starred one")\n'
            'b.instruction("", "A step " "without a title.")\n'
            'b.instruction(title, f"Hello {name}")\n'
            'b.menu_item("file menu", "Open")\n'
            'b.menu_item(label="Close", context="file menu")\n'
            'b.menu_item(context, "Computed context")\n'
            'b.count_label("{n} machine", "{n} machines", n)\n'
        ),
    )

    # In source order, keyword arguments in the order written, empty and
    # computed texts left out, a computed context leaving out the whole call,
    # the N_ marker extracted as usual (before the keyword calls of its line).
    assert _messages(lib) == [
        ("Open the menu", None, [("mylib/page.py", 3)]),
        ("Press the menu key.", None, [("mylib/page.py", 3)]),
        ("230 V", None, [("mylib/page.py", 4)]),
        ("Voltage", None, [("mylib/page.py", 4)]),
        ("Power on", None, [("mylib/page.py", 6)]),
        ("Wait for the beep", None, [("mylib/page.py", 7)]),
        ("2", None, [("mylib/page.py", 10)]),
        ("1", None, [("mylib/page.py", 10)]),
        ("A step without a title.", None, [("mylib/page.py", 11)]),
        ("Open", "file menu", [("mylib/page.py", 13)]),
        ("Close", "file menu", [("mylib/page.py", 14)]),
        (("{n} machine", "{n} machines"), None, [("mylib/page.py", 16)]),
    ]


@pytest.mark.parametrize(
    ("module", "imports", "call"),
    [
        ("page", "import mylib.blocks as b", "b.instruction"),
        ("page", "import mylib.blocks", "mylib.blocks.instruction"),
        ("page", "from mylib import blocks", "blocks.instruction"),
        ("page", "from mylib.blocks import instruction as step", "step"),
        ("page", "from . import blocks as b", "b.instruction"),
        ("page", "from .blocks import instruction", "instruction"),
        ("pages.help", "from ..blocks import instruction", "instruction"),
        ("pages.help", "from .. import blocks", "blocks.instruction"),
        ("blocks_user", "from mylib import instruction", "instruction"),
        ("blocks_user", "import mylib", "mylib.instruction"),
    ],
)
def test_a_keyword_call_resolves_through_any_import(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    module: str,
    imports: str,
    call: str,
):
    monkeypatch.chdir(tmp_path)
    lib = _write_lib(
        tmp_path,
        # The package re-exports the function of its submodule.
        __init__="from mylib.blocks import instruction\n",
        **{
            module: (
                f"{imports}\n"
                "from other import instruction as other_instruction\n"
                f'{call}("Open the menu", "")\n'
                'other_instruction("Not mylib", "")\n'
            )
        },
        **({"pages.__init__": ""} if module.startswith("pages.") else {}),
    )
    path = f"mylib/{module.replace('.', '/')}.py"

    assert _messages(lib) == [("Open the menu", None, [(path, 3)])]


def test_a_keyword_call_in_its_own_module(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.chdir(tmp_path)
    lib = _write_lib(tmp_path)
    (lib / "blocks.py").write_text(
        _BLOCKS + 'WELCOME = instruction("Welcome", "")\n', encoding="utf-8"
    )

    line = _BLOCKS.count("\n") + 1
    assert _messages(lib) == [("Welcome", None, [("mylib/blocks.py", line)])]


def _write_subpackage(root: Path, **modules: str) -> Path:
    """Write the modules of the app.site package, below the app package.

    Args:
        root: The directory to create the packages in.
        modules: The source of each module, by its name below app.site.

    Returns:
        The app.site package directory.
    """
    site = root / "app" / "site"
    site.mkdir(parents=True)
    (root / "app" / "__init__.py").write_text("", encoding="utf-8")
    (site / "__init__.py").write_text("", encoding="utf-8")
    for name, source in modules.items():
        path = site / f"{name.replace('.', '/')}.py"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
    return site


def test_a_keyword_call_resolves_in_a_subpackage_scanned_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.chdir(tmp_path)
    site = _write_subpackage(
        tmp_path,
        # scanned before the helpers package that re-exports the keyword
        page='from app.site.helpers import Text\nText("Hello")\n',
        **{
            "helpers.__init__": "from app.site.helpers.texts import Text\n",
            "helpers.texts": "def Text(text):\n    return text\n",
        },
    )

    catalog = scan_sources(
        site, keywords=[ExtractKeyword("app.site.helpers.texts.Text", messages=[0])]
    )

    assert [(m.id, m.locations) for m in catalog if m.id] == [
        ("Hello", [("app/site/page.py", 2)])
    ]


def test_a_reexported_module_the_scan_cannot_read_ends_the_lookup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.chdir(tmp_path)
    site = _write_subpackage(
        tmp_path,
        page='from app.site.widgets import image\nimage("No keyword")\n',
        # the image module is not there to read, as a compiled extension's source
        **{"widgets.__init__": "from app.site.widgets.image import image\n"},
    )

    assert [m.id for m in scan_sources(site) if m.id] == []


def test_a_name_no_import_binds_is_no_keyword_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.chdir(tmp_path)
    lib = _write_lib(
        tmp_path,
        page=(
            "from mylib import blocks as b\n"
            'instruction("Unbound", "")\n'
            'self.instruction("An attribute of an object", "")\n'
            'b.instruction.__call__("A method of the function", "")\n'
        ),
    )

    assert _messages(lib) == []


def test_rx_t_is_extracted_as_before_next_to_extraction_keywords(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.chdir(tmp_path)
    lib = _write_lib(
        tmp_path,
        page=(
            "import reflex as rx\n"
            "from mylib import blocks as b\n"
            'b.instruction(rx.t("Save", context="verb"), "Saves the file.")\n'
        ),
    )

    assert _messages(lib) == [
        ("Save", "verb", [("mylib/page.py", 3)]),
        ("Saves the file.", None, [("mylib/page.py", 3)]),
    ]


_TWICE = (
    "names an argument twice: its messages, plural and context are different "
    "arguments, and those given by position come before messages_from."
)
_FORMS = (
    "names an argument by its position, its keyword, or both as (position, keyword)"
)
_VALUES = "names an argument by a position from 0 or a keyword that is an identifier"


def test_a_call_resolves_in_its_lexical_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """A function's imports and names hide the module's, and stay in it."""
    monkeypatch.chdir(tmp_path)
    lib = _write_lib(
        tmp_path,
        page=(
            "from other import instruction\n"
            "from mylib import blocks\n"
            "\n"
            "def imports_its_own():\n"
            "    from mylib.blocks import instruction\n"
            '    instruction("Nested import", "")\n'
            "\n"
            'instruction("Module import of another function", "")\n'
            "\n"
            "def takes_one(\n"
            '    blocks: Annotated[object, blocks.instruction("Annotation", "")],\n'
            "):\n"
            '    blocks.instruction("Parameter", "")\n'
            "\n"
            "def assigns_one():\n"
            "    blocks = load()\n"
            '    blocks.instruction("Local value", "")\n'
            "\n"
            'def uses_the_modules(title=blocks.instruction("Default value", "")):\n'
            '    blocks.instruction("Enclosing import", "")\n'
            '    [blocks.instruction("Comprehension target", "") for blocks in others]\n'
            '    return lambda blocks: blocks.instruction("Lambda parameter", "")\n'
            "\n"
            "def declares_it_global():\n"
            "    global blocks\n"
            '    blocks.instruction("Global", "")\n'
            "    blocks = None\n"
            "\n"
            "class Page:\n"
            "    from mylib.blocks import check_list\n"
            '    items = check_list("Class body")\n'
            "\n"
            "    def render(self):\n"
            '        return check_list("Method of the class")\n'
        ),
    )

    assert [m.id for m in scan_sources(lib, keywords=_KEYWORDS) if m.id] == [
        "Nested import",
        "Annotation",
        "Default value",
        "Enclosing import",
        "Global",
        "Class body",
    ]


@pytest.mark.skipif(
    sys.version_info < (3, 15), reason="unpacking comprehensions came in 3.15"
)
def test_a_dict_unpacking_comprehension_is_scanned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """``{**mapping for ...}`` has no value; its key and iterables are still scanned."""
    monkeypatch.chdir(tmp_path)
    lib = _write_lib(
        tmp_path,
        page=(
            "from mylib.blocks import check_list\n"
            "\n"
            'merged = {**check_list("Key") for rows in check_list("Iterable")}\n'
        ),
    )

    assert sorted(m.id for m in scan_sources(lib, keywords=_KEYWORDS) if m.id) == [
        "Iterable",
        "Key",
    ]


@pytest.mark.parametrize(
    ("kwargs", "error", "message"),
    [
        pytest.param(
            {"name": "instruction", "messages": [0]},
            ValueError,
            (
                "ExtractKeyword.name must be the full dotted name of a function or "
                "class, e.g. 'my_app.blocks.instruction'; got 'instruction'."
            ),
            id="bare_name",
        ),
        pytest.param(
            {"name": "my_app.blocks.instruction"},
            ValueError,
            (
                "ExtractKeyword 'my_app.blocks.instruction' names no argument "
                "holding a message: give messages or messages_from."
            ),
            id="no_message",
        ),
        pytest.param(
            {"name": "my_app.blocks.note", "messages": "title"},
            TypeError,
            (
                "ExtractKeyword 'my_app.blocks.note': messages is a sequence of "
                "arguments; got the string 'title'."
            ),
            id="messages_string",
        ),
        pytest.param(
            {"name": "my_app.blocks.note", "messages": [[0, "title"]]},
            TypeError,
            f"ExtractKeyword 'my_app.blocks.note' {_FORMS}; got [0, 'title'].",
            id="argument_list",
        ),
        pytest.param(
            {"name": "my_app.blocks.note", "messages": [True]},
            TypeError,
            f"ExtractKeyword 'my_app.blocks.note' {_FORMS}; got True.",
            id="argument_bool",
        ),
        pytest.param(
            {"name": "my_app.blocks.note", "messages": [-1]},
            ValueError,
            f"ExtractKeyword 'my_app.blocks.note' {_VALUES}; got -1.",
            id="negative_position",
        ),
        pytest.param(
            {"name": "my_app.blocks.note", "messages": ["the title"]},
            ValueError,
            f"ExtractKeyword 'my_app.blocks.note' {_VALUES}; got 'the title'.",
            id="keyword_no_identifier",
        ),
        pytest.param(
            {"name": "my_app.blocks.items", "messages_from": "1"},
            TypeError,
            "ExtractKeyword 'my_app.blocks.items': messages_from is a position; got '1'.",
            id="messages_from_string",
        ),
        pytest.param(
            {"name": "my_app.blocks.items", "messages_from": -1},
            ValueError,
            (
                "ExtractKeyword 'my_app.blocks.items': messages_from is a position "
                "from 0; got -1."
            ),
            id="messages_from_negative",
        ),
        pytest.param(
            {"name": "my_app.blocks.count", "messages": [0, 1], "plural": 2},
            ValueError,
            (
                "ExtractKeyword 'my_app.blocks.count': a plural goes with exactly "
                "one message argument and no messages_from."
            ),
            id="plural_of_two_messages",
        ),
        pytest.param(
            {"name": "my_app.blocks.note", "messages": [0, (1, "text")], "context": 1},
            ValueError,
            f"ExtractKeyword 'my_app.blocks.note' {_TWICE}",
            id="argument_twice",
        ),
        pytest.param(
            {"name": "my_app.blocks.items", "messages_from": 0, "context": 0},
            ValueError,
            f"ExtractKeyword 'my_app.blocks.items' {_TWICE}",
            id="context_in_messages_from",
        ),
    ],
)
def test_extract_keyword_rejects_an_invalid_spec(
    kwargs: dict, error: type[Exception], message: str
):
    with pytest.raises(error) as raised:
        ExtractKeyword(**kwargs)
    assert str(raised.value) == message


def test_extract_keyword_is_hashable_with_any_sequence():
    keyword = ExtractKeyword("my_app.blocks.instruction", messages=[0, "text"])

    assert keyword.messages == (0, "text")
    assert hash(keyword) == hash(
        ExtractKeyword("my_app.blocks.instruction", messages=(0, "text"))
    )


def test_plugin_rejects_invalid_extract_keywords():
    keyword = ExtractKeyword("my_app.blocks.instruction", messages=[0])
    rx_t = ExtractKeyword("reflex.t", messages=[0])
    try:
        with pytest.raises(TypeError) as type_error:
            I18nPlugin(locales=["en"], extract_keywords=["my_app.blocks.P"])  # pyright: ignore[reportArgumentType]
        with pytest.raises(ValueError) as twice_error:
            I18nPlugin(locales=["en"], extract_keywords=[keyword, keyword])
        with pytest.raises(ValueError) as rx_t_error:
            I18nPlugin(locales=["en"], extract_keywords=[rx_t])
    finally:
        set_active_i18n_config(None)

    assert str(type_error.value) == (
        "I18nPlugin.extract_keywords must hold ExtractKeyword instances; got "
        "'my_app.blocks.P'."
    )
    assert str(twice_error.value) == (
        "I18nPlugin.extract_keywords names 'my_app.blocks.instruction' twice."
    )
    assert str(rx_t_error.value) == (
        "I18nPlugin.extract_keywords names 'reflex.t', which is rx.t: reflex "
        "i18n extract collects its messages already."
    )


def test_a_keyword_named_like_rx_t_does_not_replace_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.chdir(tmp_path)
    lib = _write_lib(
        tmp_path, page='import reflex as rx\nrx.t("Save", context="verb")\n'
    )

    catalog = scan_sources(lib, keywords=[ExtractKeyword("reflex.t", messages=[1])])

    assert [(m.id, m.context) for m in catalog if m.id] == [("Save", "verb")]


def test_extract_uses_the_plugins_keywords(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """The app's catalogs, and a package's managed from the app, follow them."""
    from click.testing import CliRunner

    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path / "src"))
    lib = _write_lib(
        tmp_path / "src",
        page='from mylib import blocks as b\nb.instruction("Open the menu", "")\n',
    )
    monkeypatch.setattr("reflex.utils.prerequisites.get_compiled_app", lambda **_: None)
    monkeypatch.setattr("reflex_i18n.cli._app_source_dir", lambda: lib)
    plugin = I18nPlugin(locales=["en", "de"], extract_keywords=_KEYWORDS)
    monkeypatch.setattr(get_config(), "plugins", [plugin])
    runner = CliRunner()
    try:
        app_result = runner.invoke(i18n_cli, ["extract"])
        init_result = runner.invoke(i18n_cli, ["init", "de", "--package", "mylib"])
    finally:
        set_active_i18n_config(None)

    assert app_result.exit_code == 0, app_result.output
    assert init_result.exit_code == 0, init_result.output
    for catalog in (tmp_path / "locales" / "de.po", lib / "locales" / "de.po"):
        with catalog.open("rb") as po_file:
            assert [m.id for m in read_po(po_file) if m.id] == ["Open the menu"]
