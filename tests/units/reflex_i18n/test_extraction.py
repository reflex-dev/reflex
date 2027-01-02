"""Tests for extraction keywords: literal arguments of an app's own calls as messages."""

import dataclasses
import re
import sys
from dataclasses import KW_ONLY, dataclass
from pathlib import Path
from typing import ClassVar, NamedTuple

import pytest
from babel.messages.pofile import read_po
from reflex_base.config import get_config
from reflex_i18n import Argument, ExtractKeyword, I18nPlugin, messages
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
    ExtractKeyword(
        "mylib.blocks.instruction",
        messages=[Argument(0, "title"), Argument(1, "text")],
    ),
    ExtractKeyword("mylib.blocks.check_list", messages_from=0),
    ExtractKeyword("mylib.blocks.drawing", messages_from=1),
    ExtractKeyword(
        "mylib.blocks.menu_item",
        messages=[Argument(1, "label")],
        context=Argument(0, "context"),
    ),
    ExtractKeyword(
        "mylib.blocks.count_label", messages=[Argument(0)], plural=Argument(1)
    ),
    ExtractKeyword(
        "mylib.blocks.FactRow", messages=[Argument(0, "label"), Argument(1, "value")]
    ),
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
        site,
        keywords=[
            ExtractKeyword("app.site.helpers.texts.Text", messages=[Argument(0)])
        ],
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
_FORMS = "names its arguments as Argument(position, keyword)"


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
            {"name": "instruction", "messages": [Argument(0)]},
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
            {"name": "my_app.blocks.note", "messages": [(0, "title")]},
            TypeError,
            f"ExtractKeyword 'my_app.blocks.note' {_FORMS}; got (0, 'title').",
            id="argument_tuple",
        ),
        pytest.param(
            {"name": "my_app.blocks.note", "messages": [Argument(0)], "context": 1},
            TypeError,
            f"ExtractKeyword 'my_app.blocks.note' {_FORMS}; got 1.",
            id="context_position",
        ),
        pytest.param(
            {"name": "my_app.blocks.items", "messages_from": "1"},
            TypeError,
            "ExtractKeyword 'my_app.blocks.items': messages_from is a position; got '1'.",
            id="messages_from_string",
        ),
        pytest.param(
            {"name": "my_app.blocks.items", "messages_from": True},
            TypeError,
            "ExtractKeyword 'my_app.blocks.items': messages_from is a position; got True.",
            id="messages_from_bool",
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
            {
                "name": "my_app.blocks.count",
                "messages": [Argument(0), Argument(1)],
                "plural": Argument(2),
            },
            ValueError,
            (
                "ExtractKeyword 'my_app.blocks.count': a plural goes with exactly "
                "one message argument and no messages_from."
            ),
            id="plural_of_two_messages",
        ),
        pytest.param(
            {
                "name": "my_app.blocks.note",
                "messages": [Argument(0), Argument(1, "text")],
                "context": Argument(1),
            },
            ValueError,
            f"ExtractKeyword 'my_app.blocks.note' {_TWICE}",
            id="argument_twice",
        ),
        pytest.param(
            {"name": "my_app.blocks.items", "messages_from": 0, "context": Argument(0)},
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


_ARGUMENT_VALUES = (
    "An Argument has a position from 0, a keyword that is an identifier, or both"
)


@pytest.mark.parametrize(
    ("kwargs", "error", "message"),
    [
        pytest.param(
            {},
            ValueError,
            f"{_ARGUMENT_VALUES}; got Argument(position=None, keyword=None).",
            id="neither",
        ),
        pytest.param(
            {"position": -1},
            ValueError,
            f"{_ARGUMENT_VALUES}; got Argument(position=-1, keyword=None).",
            id="negative_position",
        ),
        pytest.param(
            {"keyword": "the title"},
            ValueError,
            f"{_ARGUMENT_VALUES}; got Argument(position=None, keyword='the title').",
            id="keyword_no_identifier",
        ),
        pytest.param(
            {"position": True},
            TypeError,
            (
                "An Argument has an integer position and a string keyword; got "
                "Argument(position=True, keyword=None)."
            ),
            id="position_bool",
        ),
    ],
)
def test_argument_rejects_an_invalid_one(
    kwargs: dict, error: type[Exception], message: str
):
    with pytest.raises(error) as raised:
        Argument(**kwargs)
    assert str(raised.value) == message


def test_extract_keyword_is_hashable_with_any_sequence():
    arguments = [Argument(0), Argument(keyword="text")]
    keyword = ExtractKeyword("my_app.blocks.instruction", messages=arguments)

    assert keyword.messages == tuple(arguments)
    assert hash(keyword) == hash(
        ExtractKeyword("my_app.blocks.instruction", messages=tuple(arguments))
    )


def test_plugin_rejects_invalid_extract_keywords():
    keyword = ExtractKeyword("my_app.blocks.instruction", messages=[Argument(0)])
    rx_t = ExtractKeyword("reflex.t", messages=[Argument(0)])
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

    catalog = scan_sources(
        lib, keywords=[ExtractKeyword("reflex.t", messages=[Argument(1)])]
    )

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


_DECLARED = """
import dataclasses
from dataclasses import KW_ONLY, dataclass, field
from typing import ClassVar, NamedTuple

import reflex as rx
from other import Base
from reflex_i18n import messages


@messages("title", "text")
def instruction(title, /, text, *, icon=None):
    return title


@rx.i18n.messages("texts")
def check_list(*texts, mark=None):
    return texts


@messages("label", context="area")
def menu_item(area, label):
    return label


@messages("singular", plural="plural")
def count_label(singular, plural, count):
    return singular


@dataclass(frozen=True)
@messages("label", "hint")
class Row:
    kind: ClassVar[str] = "row"
    label: str = ""
    _: KW_ONLY
    hint: str = ""


@messages("text")
@dataclasses.dataclass(kw_only=True)
class Note:
    text: str = ""


@messages("title", "text")
@dataclass
class Text:
    title: str = ""
    text: str = field(default="", kw_only=True)
    shown: bool = field(default=True, init=False)


@dataclass
class Heading(Text):
    level: int = 1


@messages("label", "value")
class Fact(NamedTuple):
    label: str
    value: str = ""


@messages("caption")
class Figure:
    def __init__(self, source, caption=""):
        self.caption = caption


class Choice:
    @classmethod
    @messages("label")
    def of(cls, key, label):
        return label

    @messages("label")
    @staticmethod
    def plain(label):
        return label


@messages("label")
class Button(Base):
    pass
"""


def test_declared_functions_and_classes_are_extraction_keywords(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.chdir(tmp_path)
    lib = _write_lib(
        tmp_path,
        declared=_DECLARED,
        headings=(
            "from dataclasses import dataclass\n"
            "from mylib.declared import Text\n"
            "@dataclass\n"
            "class H2(Text):\n"
            "    level: int = 2\n"
        ),
        page=(
            "from mylib import declared as d\n"
            "from mylib.headings import H2\n"
            'd.instruction("Step title", "Step text")\n'
            'd.instruction(title="Positional only", text="By keyword")\n'
            'd.check_list("One", "Two", mark="No message")\n'
            'd.menu_item("file", "Open")\n'
            'd.count_label("{n} machine", "{n} machines", n)\n'
            'd.Row("Row label", hint="Row hint")\n'
            'd.Note("Keyword only", text="Note text")\n'
            'd.Heading("Heading title", 2, text="Heading text")\n'
            'H2("H2 title")\n'
            'd.Fact("Fact label", "Fact value")\n'
            'd.Figure("figure.svg", "Figure caption")\n'
            'd.Choice.of("key", "Choice label")\n'
            'd.Choice.plain("Static label")\n'
            'd.Button("Unknown layout", label="Button label")\n'
        ),
    )

    # Positions follow each signature or dataclass layout; a class whose
    # __init__ comes from outside the package matches keyword arguments only.
    assert [(m.id, m.context, m.lineno) for m in _scan(lib)] == [
        ("Step title", None, 3),
        ("Step text", None, 3),
        ("By keyword", None, 4),
        ("One", None, 5),
        ("Two", None, 5),
        ("Open", "file", 6),
        (("{n} machine", "{n} machines"), None, 7),
        ("Row label", None, 8),
        ("Row hint", None, 8),
        ("Note text", None, 9),
        ("Heading title", None, 10),
        ("Heading text", None, 10),
        ("H2 title", None, 11),
        ("Fact label", None, 12),
        ("Fact value", None, 12),
        ("Figure caption", None, 13),
        ("Choice label", None, 14),
        ("Static label", None, 15),
        ("Button label", None, 16),
    ]


@dataclasses.dataclass(frozen=True)
class _Found:
    """A message a scan found."""

    id: object
    context: object
    lineno: int


def _scan(lib: Path) -> list[_Found]:
    """Extract a package's messages with no configured keyword.

    Args:
        lib: The package directory.

    Returns:
        Each message's id, context and line, of messages on one line each.
    """
    return [
        _Found(m.id, m.context, m.locations[0][1]) for m in scan_sources(lib) if m.id
    ]


@pytest.mark.parametrize(
    ("imports", "decorator", "declared"),
    [
        pytest.param("import reflex as rx", "rx.i18n.messages", True, id="rx_i18n"),
        pytest.param(
            "from reflex.i18n import messages", "messages", True, id="reflex_i18n"
        ),
        pytest.param("import reflex_i18n", "reflex_i18n.messages", True, id="package"),
        pytest.param(
            "from reflex_i18n import messages as declare", "declare", True, id="alias"
        ),
        pytest.param(
            "from reflex_i18n.extraction import messages",
            "messages",
            True,
            id="extraction_module",
        ),
        pytest.param(
            "from mylib.i18n import messages",
            "messages",
            True,
            id="reexported_by_the_package",
        ),
        pytest.param(
            "from other import messages", "messages", False, id="another_messages"
        ),
    ],
)
def test_a_declaration_resolves_through_any_import(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    imports: str,
    decorator: str,
    declared: bool,
):
    monkeypatch.chdir(tmp_path)
    lib = _write_lib(
        tmp_path,
        # The package re-exports the declared function of its submodule.
        __init__="from mylib.helpers import note\n",
        i18n="from reflex_i18n import messages\n",
        helpers=f'{imports}\n@{decorator}("text")\ndef note(text):\n    return text\n',
        page='from mylib import note\nnote("Hello")\n',
    )

    expected = [_Found("Hello", None, 2)] if declared else []
    assert _scan(lib) == expected


@pytest.mark.parametrize(
    "declaration",
    [
        pytest.param('messages("title")', id="no_such_parameter"),
        pytest.param('messages("attrs")', id="kwargs"),
        pytest.param('messages("text", plural="texts")', id="plural_of_args"),
        pytest.param('messages("text", context="texts")', id="context_of_args"),
        pytest.param('messages("text", "text")', id="parameter_twice"),
        pytest.param("messages(TEXT)", id="no_literal"),
        pytest.param('messages("text", comment="x")', id="unknown_option"),
    ],
)
def test_a_declaration_the_signature_does_not_fit_declares_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, declaration: str
):
    """Importing the module raises for it; extracting just leaves it out."""
    monkeypatch.chdir(tmp_path)
    lib = _write_lib(
        tmp_path,
        helpers=(
            "from reflex_i18n import messages\n"
            f"@{declaration}\n"
            "def note(text, /, *texts, area='', **attrs):\n"
            "    return text\n"
        ),
        page='from mylib.helpers import note\nnote("Hello", "World")\n',
    )

    assert _scan(lib) == []


def test_a_declaration_resolves_in_a_subpackage_scanned_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.chdir(tmp_path)
    site = _write_subpackage(
        tmp_path,
        # scanned before the helpers package that re-exports the declared class
        page='from app.site.helpers import Text\nText("Hello")\n',
        **{
            "helpers.__init__": "from app.site.helpers.texts import Text\n",
            "helpers.texts": (
                "import dataclasses\n"
                "import reflex as rx\n"
                '@rx.i18n.messages("text")\n'
                "@dataclasses.dataclass\n"
                "class Text:\n"
                "    text: str\n"
            ),
        },
    )

    catalog = scan_sources(site)

    assert [(m.id, m.locations) for m in catalog if m.id] == [
        ("Hello", [("app/site/page.py", 2)])
    ]


def _note(text: str, /, *texts: str, area: str = "", **attrs: object) -> str:
    return text


@dataclass(frozen=True)
class _Row:
    kind: ClassVar[str] = "row"
    label: str = ""
    _: KW_ONLY
    hint: str = ""


class _Fact(NamedTuple):
    label: str
    value: str = ""


class _Choice:
    @classmethod
    def of(cls, key: str, label: str) -> str:
        return label


def test_messages_returns_what_it_declares_unchanged():
    static, of = staticmethod(_note), classmethod(_Choice.of.__func__)
    declared = [
        (_note, messages("text", context="area")),
        (_note, messages("texts")),
        (static, messages("text", "area")),
        (of, messages("label")),
        (_Row, messages("label", "hint")),
        (_Fact, messages("label", "value")),
    ]

    for target, declare in declared:
        assert declare(target) is target


def test_messages_declares_a_dataclass_whichever_decorator_comes_first():
    @messages("label", "hint")
    @dataclass
    class Outside:
        label: str = ""
        _: KW_ONLY
        hint: str = ""

    # The fields @dataclass adds after the declaration count as parameters.
    @dataclass
    @messages("label", "hint", "extra")
    class Inside(Outside):
        extra: str = ""

    assert [field.name for field in dataclasses.fields(Inside)] == [
        "label",
        "hint",
        "extra",
    ]


_PARAMETERS = "parameters are text, texts, area, attrs."
_DECLARATION = (
    "messages() names the parameters holding a message, each once, and a "
    "plural only for exactly one of them; got"
)


@pytest.mark.parametrize(
    ("parameters", "options", "target", "message"),
    [
        pytest.param(
            ("title",),
            {},
            _note,
            f"names 'title', which is no parameter of it that holds one text: {_PARAMETERS}",
            id="no_such_parameter",
        ),
        pytest.param(
            ("attrs",), {}, _note, "names 'attrs', which is no parameter", id="kwargs"
        ),
        pytest.param(
            ("text",),
            {"plural": "texts"},
            _note,
            "names 'texts', which is no parameter",
            id="plural_of_args",
        ),
        pytest.param(
            ("texts",),
            {"plural": "area"},
            _note,
            "names 'texts', which is no parameter",
            id="message_of_a_plural_in_args",
        ),
        pytest.param(
            ("kind",),
            {},
            _Row,
            "names 'kind', which is no parameter of it that holds one text: "
            "parameters are label, hint.",
            id="class_variable",
        ),
        pytest.param(
            ("text",),
            {},
            "text",
            "takes a function, a class or a static or class method whose "
            "signature it can read; got 'text'.",
            id="no_callable",
        ),
        pytest.param((), {}, _note, f"{_DECLARATION} messages().", id="nothing"),
        pytest.param(
            ("text", "text"),
            {},
            _note,
            f"{_DECLARATION} messages('text', 'text').",
            id="parameter_twice",
        ),
        pytest.param(
            ("text",),
            {"context": "text"},
            _note,
            f"{_DECLARATION} messages('text', context='text').",
            id="context_is_a_message",
        ),
        pytest.param(
            ("text", "area"),
            {"plural": "texts"},
            _note,
            f"{_DECLARATION} messages('text', 'area', plural='texts').",
            id="plural_of_two_messages",
        ),
        pytest.param(
            ("the text",),
            {},
            _note,
            f"{_DECLARATION} messages('the text').",
            id="no_identifier",
        ),
    ],
)
def test_messages_rejects_a_declaration_the_object_does_not_fit(
    parameters: tuple[str, ...], options: dict, target: object, message: str
):
    with pytest.raises(TypeError, match=re.escape(message)):
        messages(*parameters, **options)(target)


def test_extract_keyword_of_reads_the_arguments_from_the_object():
    module = _note.__module__

    assert ExtractKeyword.of(_note, "text", context="area") == ExtractKeyword(
        f"{module}._note", messages=[Argument(0)], context=Argument(keyword="area")
    )
    assert ExtractKeyword.of(_note, "texts") == ExtractKeyword(
        f"{module}._note", messages_from=1
    )
    assert ExtractKeyword.of(_Row, "label", "hint") == ExtractKeyword(
        f"{module}._Row", messages=[Argument(0, "label"), Argument(keyword="hint")]
    )
    assert ExtractKeyword.of(_Choice.of, "label") == ExtractKeyword(
        f"{module}._Choice.of", messages=[Argument(1, "label")]
    )


def test_extract_keyword_of_needs_a_full_dotted_name():
    def local(text: str) -> str:
        return text

    with pytest.raises(TypeError) as raised:
        ExtractKeyword.of(local, "text")

    assert str(raised.value).startswith(
        "ExtractKeyword.of takes a function or class defined at the top level "
        "of a module, or a method of such a class; got <function "
    )
