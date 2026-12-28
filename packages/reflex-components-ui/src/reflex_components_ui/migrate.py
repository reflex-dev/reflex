"""Move an app from the Radix components of ``rx`` to the ones of ``rx.ui``.

Run it on the root of an app, the directory of its ``rxconfig.py``::

    python -m reflex_components_ui.migrate .            # rewrite the files
    python -m reflex_components_ui.migrate . --diff     # also print the diff
    python -m reflex_components_ui.migrate . --check    # change nothing

It rewrites every reference to a component that ``rx.ui`` has, such as
``rx.text.em(...)`` to ``rx.ui.text.em(...)``, moves the theme of the app to
``rx.plugins.UIPlugin`` in ``rxconfig.py``, and reports, with file, line and
column, everything it cannot carry over. A style is checked by building the
``rx.ui`` component from the literal values of the call, so a report is the
error ``rx.ui`` itself would raise. The files are parsed with :mod:`ast` and
edited at the positions it gives, so the text around an edit is kept as it is.
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import dataclasses
import difflib
import io
import os
import re
import sys
import tokenize
from collections.abc import Iterator, Sequence
from functools import cache
from pathlib import Path
from typing import Any

# The directories a walk does not enter, besides hidden ones and virtual
# environments.
_SKIPPED_DIRS = frozenset(("__pycache__", "node_modules"))
# The stylesheets searched for the class names of Radix Themes.
_STYLESHEETS = frozenset((".css", ".scss", ".sass", ".less"))
# The names of rx.ui that are no component of rx.
_NOT_COMPONENTS = frozenset(("tokens", "Theme"))
# The options of rx.theme that rx.ui.Theme takes.
_THEME_OPTIONS = frozenset((
    "accent_color",
    "gray_color",
    "radius",
    "scaling",
    "appearance",
    "panel_background",
    "has_background",
))
# The modules whose components are those of Radix.
_RADIX_MODULES = ("reflex_components_radix", "reflex.components.radix")
# A class name of Radix Themes in a string or a stylesheet.
_RADIX_CLASS = re.compile(r"(?<![\w-])\.?(rt-[A-Za-z][\w-]*)")
# The calls of rx whose value is a Var, whatever their arguments.
_VAR_CALLS = frozenset(("cond", "match"))

# The props whose meaning changes, by component and prop: what to know.
# The props of text that rx.ui's dialog titles and descriptions take and
# rx's drop.
_TYPOGRAPHY_PROPS = (
    "size",
    "weight",
    "align",
    "trim",
    "truncate",
    "wrap",
    "color_scheme",
    "high_contrast",
)

_PROP_NOTES: dict[tuple[str, str], str] = {
    **{
        (component, prop): (
            f"rx.{component} passes {prop} on as a CSS key, which the browser "
            f"ignores; rx.ui.{component} renders it as an attribute, so a label "
            "now names its control."
        )
        for component in ("text", "text.span")
        for prop in ("html_for", "form")
    },
    **{
        (component, prop): (
            f"rx.{component} passes {prop} on as a CSS key, which the browser "
            f"ignores; rx.ui.{component} renders UI SDK's button, which takes it."
        )
        for component in ("button", "icon_button", "color_mode.button")
        for prop in ("focusable_when_disabled", "pending_announcement")
    },
    **{
        ("text_area", prop): (
            f"rx.text_area passes {prop} on as a CSS key, which the browser "
            "ignores; rx.ui.text_area renders UI SDK's textarea, which takes it."
        )
        for prop in ("auto_resize", "submit_shortcut")
    },
    **{
        (component, prop): (
            f"rx.{component} passes {prop} on as a CSS key, which the browser "
            f"ignores; rx.ui.{component} is {kind} as in Radix Themes, so {prop} "
            "now takes effect."
        )
        for component, kind in (
            ("dialog.title", "a heading"),
            ("alert_dialog.title", "a heading"),
            ("dialog.description", "text"),
            ("alert_dialog.description", "text"),
        )
        for prop in _TYPOGRAPHY_PROPS
    },
    **{
        (component, prop): (
            f"rx.{component} renders {prop} as an attribute too; "
            f"rx.ui.{component} declares it, as the name of the group."
        )
        for component in (
            "radio_group",
            "radio",
            "checkbox_group",
            "radio_cards",
            "checkbox_cards",
        )
        for prop in ("aria_label", "aria_labelledby")
    },
    **{
        (component, prop): (
            f"rx.{component}.root passes {prop} on as a CSS key, which the "
            f"browser ignores; rx.ui.{component}.root lays its items out by it."
        )
        for component in ("radio_group", "radio")
        for prop in ("direction", "spacing")
    },
    **{
        (component, prop): (
            f"rx.{component} passes {prop} on as a CSS key, which the browser "
            f"ignores; rx.ui.{component} takes it as Radix Themes does, so it now "
            "takes effect."
        )
        for component in (
            "blockquote",
            "code",
            "heading",
            "link",
            "text",
            "text.em",
            "text.quote",
            "text.span",
            "text.strong",
        )
        for prop in ("truncate", "wrap")
    },
    ("segmented_control", "name"): (
        "rx.segmented_control passes name on as a CSS key, which the browser "
        "ignores; rx.ui.segmented_control submits the value of the chosen item "
        "with its form under it."
    ),
    ("form.label", "name"): (
        "rx.form.label marks itself valid or invalid by the field its name "
        "names; rx.ui.form.label marks no validity of its own and refuses "
        "name: remove it."
    ),
    ("form.validity_state", "name"): (
        "rx.form.validity_state reads the validity of the field its name names; "
        "rx.ui.form.validity_state reads none and refuses name: remove it."
    ),
    **{
        ("scroll_area", prop): (
            f"rx.ui.scroll_area scrolls natively with the scrollbars of the "
            f"browser, which take no {prop}: it has no effect."
        )
        for prop in ("type", "scroll_hide_delay")
    },
    **{
        (component, prop): (
            f"Tab moves between the native checkboxes of rx.ui.{component}, and "
            f"the arrow keys do not: {prop} has no effect."
        )
        for component in ("checkbox_group", "checkbox_cards")
        for prop in ("orientation", "loop")
    },
}
# The values of props whose meaning changes, by component, prop and value.
_VALUE_NOTES: dict[tuple[str, str, Any], str] = {
    ("select", "position", "item-aligned"): (
        'rx.ui.select places its list as position="popper" does: below the '
        "trigger, not over it."
    ),
    ("select.content", "position", "item-aligned"): (
        'rx.ui.select places its list as position="popper" does: below the '
        "trigger, not over it."
    ),
}


@dataclasses.dataclass(frozen=True, slots=True, order=True)
class Item:
    """Something the migration could not carry over, and what to do about it.

    Attributes:
        path: The file.
        line: The line, from 1.
        column: The column, from 1, in characters.
        code: The kind of item, such as ``spacing`` or ``state``.
        message: What it is and what to do.
    """

    path: Path
    line: int
    column: int
    code: str
    message: str

    def format(self, root: Path | None = None) -> str:
        """Write the item as a line of the report.

        Args:
            root: The directory the path is shown relative to, when the file
                is inside it.

        Returns:
            ``path:line:column: [code] message``, the path with forward slashes.
        """
        path = self.path
        if root is not None and path.is_relative_to(root):
            path = path.relative_to(root)
        return (
            f"{path.as_posix()}:{self.line}:{self.column}: [{self.code}] {self.message}"
        )


@dataclasses.dataclass(frozen=True, slots=True)
class Result:
    """What a migration changes and reports.

    Attributes:
        changes: The original and the migrated source of every file it
            changes, by path.
        items: What it reports, in the order of the files and the positions.
    """

    changes: dict[Path, tuple[str, str]]
    items: list[Item]

    def diff(self, root: Path | None = None) -> str:
        """Write the changes as a unified diff.

        Args:
            root: The directory the paths are shown relative to.

        Returns:
            The diff of every changed file, in path order.
        """
        out: list[str] = []
        for path in sorted(self.changes):
            old, new = self.changes[path]
            name = (
                path.relative_to(root) if root and path.is_relative_to(root) else path
            )
            shown = name.as_posix().lstrip("/")
            # Lines without their endings: the diff is printed with the
            # newlines of the terminal, whatever the ones of the file.
            out.extend(
                difflib.unified_diff(
                    old.splitlines(),
                    new.splitlines(),
                    f"a/{shown}",
                    f"b/{shown}",
                    lineterm="",
                )
            )
        return "".join(f"{line}\n" for line in out)


@dataclasses.dataclass(frozen=True, slots=True)
class _Edit:
    """A replacement of a span of a file's bytes."""

    start: int
    end: int
    text: bytes


@cache
def _covered() -> frozenset[str]:
    """Find the components of rx that rx.ui has.

    Returns:
        The names under both ``rx`` and ``rx.ui``.
    """
    import reflex
    import reflex_components_ui

    return frozenset(
        name
        for name in reflex_components_ui.__all__
        if name not in _NOT_COMPONENTS and hasattr(reflex, name)
    )


def _resolve(package: str, names: Sequence[str]) -> Any:
    """Look a dotted name up in a namespace.

    Args:
        package: ``reflex`` or ``reflex_components_ui``.
        names: The names after it.

    Returns:
        What the names lead to, or None when one is missing.
    """
    import reflex
    import reflex_components_ui

    found: Any = reflex if package == "reflex" else reflex_components_ui
    for name in names:
        found = getattr(found, name, None)
        if found is None:
            return None
    return found


def _declares(names: tuple[str, ...], prop: str) -> bool:
    """Tell whether an rx.ui component declares a prop.

    Args:
        names: The component, such as ``("table", "cell")``.
        prop: The prop.

    Returns:
        Whether the class the component creates has the prop.
    """
    create = _resolve("reflex_components_ui", names)
    owner = getattr(create, "__self__", None)
    if not isinstance(owner, type):
        # A namespace: its __call__ is the create of its root component.
        owner = getattr(getattr(type(create), "__call__", None), "__self__", None)  # noqa: B004
    return isinstance(owner, type) and prop in owner.get_props()


@contextlib.contextmanager
def _probing() -> Iterator[None]:
    """Build a component apart from the app, and keep what it prints out of the report.

    The component is built under a default config rather than the app's: loading
    that would run its ``rxconfig.py``, which the migration only parses, and its
    theme would change what the probe answers. What the component prints, such
    as its warnings, is dropped.

    Yields:
        Nothing: the block runs under the default config, its output dropped.
    """
    from reflex_base.config import Config
    from reflex_base.registry import RegistrationContext

    context = RegistrationContext.ensure_context().fork()
    context._set_config(Config(app_name="app"))
    sink = io.StringIO()
    with context, contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
        yield


@cache
def _builds(names: tuple[str, ...], args: Any) -> bool:
    """Tell whether rx.ui builds a component from its children alone.

    A component that does not, such as a select without its items, cannot be
    probed one prop at a time.

    Args:
        names: The component.
        args: Its literal children, frozen.

    Returns:
        Whether it builds.
    """
    try:
        with _probing():
            _resolve("reflex_components_ui", names)(*_thaw(args))
    except Exception:
        return False
    return True


@cache
def _probe(
    names: tuple[str, ...], args: Any, kwargs: Any, in_state: bool
) -> str | None:
    """Build an rx.ui component and return the style error it raises.

    Args:
        names: The component.
        args: Its literal children, frozen so that the call is cached.
        kwargs: Its props, a frozen dict.
        in_state: Whether to also render it as a component held in state is
            rendered: in the browser, where nothing conditional applies.

    Returns:
        The message of the StyleError, or None when it builds or fails for
        another reason, which is not the migration's to report.
    """
    from reflex_base.components.dynamic import rendering_dynamic_component

    from reflex_components_ui.style.lower import StyleError

    try:
        with _probing():
            component = _resolve("reflex_components_ui", names)(
                *_thaw(args), **_thaw(kwargs)
            )
            if in_state:
                with rendering_dynamic_component():
                    component.render()
    except StyleError as error:
        return str(error)
    except Exception:
        return None
    return None


@cache
def _bare_lengths(names: tuple[str, ...], args: Any, kwargs: Any) -> tuple[str, ...]:
    """Find the lengths a prop gives without a unit, which StyleX makes pixels.

    Args:
        names: The component.
        args: Its literal children, frozen.
        kwargs: The prop, a frozen dict.

    Returns:
        The camelCase properties the prop gives a number written as a string,
        such as ``"4"``, that are lengths: the browser drops such a value of
        rx, and StyleX compiles it to ``4px``.
    """
    from reflex_components_ui.style.lower import BARE_NUMBER, COUNTS, UNITLESS

    def numbers(value: Any) -> bool:
        """Tell whether a lowered value holds a number written as a string.

        Args:
            value: A literal, or a dict of them by condition.

        Returns:
            Whether it, or one of its conditions, is such a number.
        """
        if value.__class__ is dict:
            return any(numbers(item) for item in value.values())
        return value.__class__ is str and BARE_NUMBER.fullmatch(value) is not None

    try:
        with _probing():
            create = _resolve("reflex_components_ui", names)
            style = create(*_thaw(args), **_thaw(kwargs))._element_styles().style.style
            base = create(*_thaw(args))._element_styles().style.style
    except Exception:
        return ()
    return tuple(
        prop
        for prop, value in style.items()
        if prop not in UNITLESS
        and prop not in COUNTS
        and not prop.startswith("--")
        and base.get(prop) != value
        and numbers(value)
    )


def _freeze(value: Any) -> Any:
    """Make a value hashable, for the cache of the probes.

    Args:
        value: A literal, a dict or a list of them, or a Var.

    Returns:
        The value with dicts as tuples of pairs and lists as tuples, tagged.
    """
    if value.__class__ is dict:
        return ("dict", tuple((key, _freeze(item)) for key, item in value.items()))
    if value.__class__ is list:
        return ("list", tuple(_freeze(item) for item in value))
    if value.__class__ in (set, tuple):
        return ("tuple", tuple(_freeze(item) for item in value))
    return ("value", value)


def _thaw(frozen: Any) -> Any:
    """Undo :func:`_freeze`.

    Args:
        frozen: A frozen value.

    Returns:
        The value.
    """
    tag, value = frozen
    if value is _STATE:
        from reflex_base.vars.base import Var

        return Var(_js_expr="value")
    if value.__class__ is _Color:
        import reflex

        return reflex.color(*value.args)
    if tag == "dict":
        return {key: _thaw(item) for key, item in value}
    if tag == "list":
        return [_thaw(item) for item in value]
    if tag == "tuple":
        return tuple(_thaw(item) for item in value)
    return value


def _source_files(paths: Sequence[Path]) -> Iterator[Path]:
    """Walk the paths for the files a migration reads.

    Args:
        paths: Files and directories.

    Yields:
        Every Python file and stylesheet, outside hidden directories, virtual
        environments and the directories in ``_SKIPPED_DIRS``, in path order.
    """
    for path in paths:
        if path.is_file():
            yield path
            continue
        for directory, dirs, files in os.walk(path):
            here = Path(directory)
            dirs[:] = sorted(
                name
                for name in dirs
                if not name.startswith(".")
                and name not in _SKIPPED_DIRS
                and not (here / name / "pyvenv.cfg").exists()
            )
            for name in sorted(files):
                file = here / name
                if file.suffix == ".py" or file.suffix in _STYLESHEETS:
                    yield file


def _find_rxconfig(paths: Sequence[Path]) -> Path | None:
    """Find the rxconfig.py of the app the paths belong to.

    Args:
        paths: The paths given to the migration.

    Returns:
        The rxconfig.py of the directory given, when one of them has one.
    """
    for path in paths:
        if path.is_dir() and (path / "rxconfig.py").is_file():
            return path / "rxconfig.py"
    return None


class _Source:
    """The bytes of a file, the positions of its lines and its edits."""

    def __init__(self, path: Path, data: bytes):
        """Index the lines of a file.

        Args:
            path: The file.
            data: Its bytes.
        """
        self.path = path
        self.data = data
        self.lines = data.splitlines(keepends=True)
        # The line ending the lines it writes take: the one of its first line.
        self.newline = (
            "\r\n" if self.lines[:1] and self.lines[0].endswith(b"\r\n") else "\n"
        )
        self.starts = [0]
        for line in self.lines:
            self.starts.append(self.starts[-1] + len(line))
        self.edits: list[_Edit] = []
        self.items: list[Item] = []

    def offset(self, line: int, column: int) -> int:
        """Turn a position of ast into an offset.

        Args:
            line: The line, from 1.
            column: The column in UTF-8 bytes, from 0.

        Returns:
            The offset in the file's bytes.
        """
        return self.starts[line - 1] + column

    def start(self, node: Any) -> int:
        """Find where a node starts.

        Args:
            node: A node with a position.

        Returns:
            Its offset.
        """
        return self.offset(node.lineno, node.col_offset)

    def end(self, node: Any) -> int:
        """Find where a node ends.

        Args:
            node: A node with a position.

        Returns:
            The offset after it.
        """
        return self.offset(node.end_lineno, node.end_col_offset)

    def text(self, node: Any) -> str:
        """Read the source of a node.

        Args:
            node: A node with a position.

        Returns:
            Its text.
        """
        return self.data[self.start(node) : self.end(node)].decode()

    def item(self, node: Any, code: str, message: str) -> Item:
        """Make an item at a node.

        Args:
            node: A node with a position.
            code: The kind of item.
            message: What it is and what to do.

        Returns:
            The item, its column counted in characters.
        """
        line = self.lines[node.lineno - 1]
        column = len(line[: node.col_offset].decode("utf-8", "replace")) + 1
        return Item(self.path, node.lineno, column, code, message)

    def report(self, node: Any, code: str, message: str) -> None:
        """Report an item at a node.

        Args:
            node: A node with a position.
            code: The kind of item.
            message: What it is and what to do.
        """
        self.items.append(self.item(node, code, message))

    def edit(self, start: int, end: int, text: str) -> None:
        """Replace a span of the file.

        Args:
            start: The offset of its first byte.
            end: The offset after its last byte.
            text: What replaces it, its lines ending as those of any file
                do: they end as the lines of this one.
        """
        if self.newline != "\n":
            text = text.replace("\r\n", "\n").replace("\n", self.newline)
        self.edits.append(_Edit(start, end, text.encode()))

    def apply(self, start: int = 0, end: int | None = None) -> str:
        """Apply the edits inside a span.

        Args:
            start: The offset the span starts at.
            end: The offset after it, the end of the file when left out.

        Returns:
            The text of the span with every edit inside it applied.
        """
        end = len(self.data) if end is None else end
        out: list[bytes] = []
        at = start
        for edit in sorted(self.edits, key=lambda edit: (edit.start, edit.end)):
            if edit.start < at or edit.end > end:
                continue
            out.extend((self.data[at : edit.start], edit.text))
            at = edit.end
        out.append(self.data[at:end])
        return b"".join(out).decode()

    def indent(self, node: Any) -> str:
        """Read the indentation of the line a node starts on.

        Args:
            node: A node with a position.

        Returns:
            The whitespace that starts the line.
        """
        line = self.lines[node.lineno - 1].decode()
        return line[: len(line) - len(line.lstrip())]

    def remove(self, items: Sequence[Any], drop: Sequence[int], close: int) -> None:
        """Remove some items of a comma separated list, with their commas.

        Args:
            items: The items, in source order.
            drop: The indexes of the ones to remove.
            close: The offset of the bracket that closes the list.
        """
        dropped = set(drop)
        kept = [index for index in range(len(items)) if index not in dropped]
        last_kept = kept[-1] if kept else -1
        for index in sorted(dropped):
            if index < last_kept:
                # Up to the item after it: its comma and the space after go.
                self.edit(self.start(items[index]), self.start(items[index + 1]), "")
        trailing = [index for index in dropped if index > last_kept]
        if not trailing:
            return
        last = self.end(items[max(trailing)])
        if kept:
            self.edit(self.end(items[last_kept]), last, "")
            return
        # Every item goes: so does a trailing comma, which would stand alone.
        after = last
        while after < close and self.data[after : after + 1] in b" \t\r\n":
            after += 1
        if self.data[after : after + 1] == b",":
            last = after + 1
        self.edit(self.start(items[min(trailing)]), last, "")


def _arguments(call: ast.Call) -> list[ast.expr | ast.keyword]:
    """List the arguments of a call in source order.

    Args:
        call: The call.

    Returns:
        Its positional and keyword arguments.
    """
    return sorted(
        [*call.args, *call.keywords], key=lambda arg: (arg.lineno, arg.col_offset)
    )


def _insert_item(
    source: _Source, items: Sequence[Any], open_line: int, open_end: int, text: str
) -> None:
    """Add an item after the last of a comma separated list.

    Args:
        source: The file.
        items: The items, in source order.
        open_line: The line of the opening bracket.
        open_end: The offset after the opening bracket, for an empty list.
        text: The source of the item.
    """
    if not items:
        source.edit(open_end, open_end, text)
        return
    last = items[-1]
    # One item a line when the last one is not on the line of the bracket.
    separator = ",\n" + source.indent(last) if last.lineno != open_line else ", "
    end = source.end(last)
    source.edit(end, end, separator + text)


# A scope of its own: a function, a lambda or a comprehension.
_Scope = (
    ast.FunctionDef
    | ast.AsyncFunctionDef
    | ast.Lambda
    | ast.ListComp
    | ast.SetComp
    | ast.GeneratorExp
    | ast.DictComp
)
_SCOPES = (
    ast.FunctionDef,
    ast.AsyncFunctionDef,
    ast.Lambda,
    ast.ListComp,
    ast.SetComp,
    ast.GeneratorExp,
    ast.DictComp,
)
_COMPREHENSIONS = (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)

# What a name is bound to: the reflex module, a name imported from it, or
# something the analysis does not know (None).
_MODULE = ("module",)


def _scope_parts(node: _Scope) -> tuple[list[ast.AST], list[ast.AST]]:
    """Split a scope into what runs around it and what runs in it.

    Args:
        node: The scope.

    Returns:
        The nodes evaluated in the enclosing scope (decorators, defaults,
        annotations, the first iterable of a comprehension), and those
        evaluated in the scope itself.
    """
    if isinstance(node, _COMPREHENSIONS):
        first, *rest = node.generators
        inner: list[ast.AST] = (
            [node.key, node.value] if isinstance(node, ast.DictComp) else [node.elt]
        )
        return [first.iter], [*inner, first.target, *first.ifs, *rest]
    arguments = node.args
    outer: list[ast.AST] = [
        *arguments.defaults,
        *(default for default in arguments.kw_defaults if default is not None),
    ]
    if isinstance(node, ast.Lambda):
        return outer, [node.body]
    outer.extend(node.decorator_list)
    outer.extend(
        arg.annotation
        for arg in (
            *arguments.posonlyargs,
            *arguments.args,
            arguments.vararg,
            *arguments.kwonlyargs,
            arguments.kwarg,
        )
        if arg is not None and arg.annotation is not None
    )
    if node.returns is not None:
        outer.append(node.returns)
    return outer, list(node.body)


def _scope_names(node: _Scope) -> tuple[dict[str, set[Any]], set[str]]:
    """Find what each name a scope binds is bound to, and the names it reads.

    The scopes it holds are scopes of their own: of a function or a class
    only the name is bound here, with what runs around it, and of a
    comprehension only what runs around it and the targets of its ``:=``.
    A name declared ``global`` or ``nonlocal`` is no binding of the scope,
    though what it assigns to that name is.

    Args:
        node: The scope.

    Returns:
        What every name bound in the scope may be bound to (``_MODULE``,
        ``("from", name)`` for a name imported from reflex, None for anything
        else), and the names the scope reads.
    """
    bindings: dict[str, set[Any]] = {}

    def bind(name: str, target: Any = None) -> None:
        """Record what a name of the scope may be bound to.

        Args:
            name: The name.
            target: What it is bound to: ``_MODULE``, ``("from", name)``, or None.
        """
        bindings.setdefault(name, set()).add(target)

    if not isinstance(node, _COMPREHENSIONS):
        arguments = node.args
        for arg in (
            *arguments.posonlyargs,
            *arguments.args,
            arguments.vararg,
            *arguments.kwonlyargs,
            arguments.kwarg,
        ):
            if arg is not None:
                bind(arg.arg)
    used: set[str] = set()
    stack = _scope_parts(node)[1]
    while stack:
        child = stack.pop()
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bind(child.name)
            if isinstance(child, ast.ClassDef):
                stack.extend([*child.decorator_list, *child.bases, *child.keywords])
            else:
                stack.extend(_scope_parts(child)[0])
            continue
        if isinstance(child, _SCOPES):
            stack.extend(_scope_parts(child)[0])
            if isinstance(child, _COMPREHENSIONS):
                stack.extend(
                    named.target
                    for named in ast.walk(child)
                    if isinstance(named, ast.NamedExpr)
                )
            continue
        if isinstance(child, ast.Name):
            if isinstance(child.ctx, ast.Load):
                used.add(child.id)
            else:
                bind(child.id)
        elif isinstance(child, ast.Import):
            for alias in child.names:
                if alias.asname:
                    bind(alias.asname, _MODULE if alias.name == "reflex" else None)
                else:
                    # import reflex.el binds reflex, the package.
                    top = alias.name.partition(".")[0]
                    bind(top, _MODULE if top == "reflex" else None)
        elif isinstance(child, ast.ImportFrom):
            from_reflex = child.level == 0 and child.module == "reflex"
            for alias in child.names:
                if alias.name != "*":
                    bind(
                        alias.asname or alias.name,
                        ("from", alias.name) if from_reflex else None,
                    )
        elif (
            isinstance(child, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar))
            and child.name
        ):
            bind(child.name)
        elif isinstance(child, ast.MatchMapping) and child.rest:
            bind(child.rest)
        stack.extend(ast.iter_child_nodes(child))
    return bindings, used


class _Analysis:
    """What the migration found in one Python file."""

    def __init__(self, source: _Source, fix_spacing: bool):
        """Start the analysis of a file.

        Args:
            source: The file.
            fix_spacing: Whether to rewrite the margin and padding props.
        """
        self.source = source
        self.fix_spacing = fix_spacing
        # The names the reflex module is bound to.
        self.modules: set[str] = set()
        # The covered components imported by name: local name to rx name.
        self.imported: dict[str, str] = {}
        self.import_nodes: list[ast.ImportFrom] = []
        # The local names some use of which stays on rx.
        self.blocked_names: set[str] = set()
        # Where a Radix component stays: the node and what it is.
        self.radix: list[tuple[Any, str]] = []
        self.skip: set[int] = set()
        self.blocked_refs: set[int] = set()
        # The dotted names rewritten to rx.ui, and the imports moved to it.
        self.rewritten: set[int] = set()
        self.moved: set[str] = set()
        self.state_classes: set[str] = set()
        self.component_states: set[str] = set()
        self.in_state = 0
        # The theme of an App(theme=...) call, and the call.
        self.app_theme: tuple[ast.Call, ast.keyword] | None = None
        # The dicts assigned once at the top of the module, by name.
        self.constants: dict[str, ast.Dict] = {}
        # The names imported from other files of the app: the file and the name.
        self.style_imports: dict[str, tuple[Path, str]] = {}
        # The analysis of every Python file of the app, by path.
        self.project: dict[Path, _Analysis] = {}

    def collect(self, tree: ast.Module, roots: Sequence[Path]) -> None:
        """Read what the imports of the file bind, and its dicts.

        Args:
            tree: Its syntax tree.
            roots: The directories an absolute import of the app starts from.
        """
        assigned: dict[str, int] = {}
        for statement in tree.body:
            targets = (
                statement.targets
                if isinstance(statement, ast.Assign)
                else [statement.target]
                if isinstance(statement, ast.AnnAssign)
                else []
            )
            for target in targets:
                if isinstance(target, ast.Name):
                    assigned[target.id] = assigned.get(target.id, 0) + 1
                    if isinstance(statement.value, ast.Dict):  # pyright: ignore[reportAttributeAccessIssue]
                        self.constants[target.id] = statement.value  # pyright: ignore[reportAttributeAccessIssue]
        for name, count in assigned.items():
            if count > 1:
                self.constants.pop(name, None)
        for statement in tree.body:
            if isinstance(statement, ast.ImportFrom):
                origin = _module_file(self.source.path, statement, roots)
                if origin is not None:
                    for alias in statement.names:
                        self.style_imports[alias.asname or alias.name] = (
                            origin,
                            alias.name,
                        )
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "reflex":
                        self.modules.add(alias.asname or "reflex")
                    elif alias.name.startswith(_RADIX_MODULES):
                        self.radix.append((node, f"import {alias.name}"))
                        self.source.report(
                            node,
                            "kept",
                            f"{alias.name} is imported directly: its components are "
                            "not migrated, and keep RadixThemesPlugin.",
                        )
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                self._import_from(node)

    def run(self, tree: ast.Module) -> None:
        """Rewrite and check the components of the file.

        Args:
            tree: Its syntax tree.
        """
        self._visit(tree)
        self._rewrite_imports()
        self._remaining_radix(tree)

    def _remaining_radix(self, tree: ast.Module) -> None:
        """Keep RadixThemesPlugin for every reference that may still be Radix.

        A pass over the whole file, which knows nothing of scopes: the reflex
        module read whole, a covered component or ``radix`` reached through it
        that was not rewritten, and a component imported from reflex whose
        import stays.

        Args:
            tree: Its syntax tree.
        """
        source = self.source
        known = [(source.start(node), source.end(node)) for node, _ in self.radix]
        covered = _covered()
        stack: list[ast.AST] = [tree]
        while stack:
            node = stack.pop()
            if isinstance(node, ast.Attribute):
                base: ast.expr = node
                first = ""
                while isinstance(base, ast.Attribute):
                    first = base.attr
                    base = base.value
                if isinstance(base, ast.Name) and base.id in self.modules:
                    if (
                        (first in covered or first == "radix")
                        and id(node) not in self.rewritten
                        and id(node) not in self.skip
                    ):
                        self._remaining(node, known)
                    continue
            elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                if node.id in self.modules or (
                    node.id in self.imported and node.id not in self.moved
                ):
                    self._remaining(node, known)
            stack.extend(ast.iter_child_nodes(node))

    def _remaining(self, node: ast.expr, known: list[tuple[int, int]]) -> None:
        """Record a reference that keeps RadixThemesPlugin, once.

        Args:
            node: The reference.
            known: The spans of what already keeps it.
        """
        start = self.source.start(node)
        if not any(low <= start < high for low, high in known):
            self.radix.append((node, self.source.text(node)))

    def _import_from(self, node: ast.ImportFrom) -> None:
        """Record what a from-import binds.

        Args:
            node: The import.
        """
        module = node.module or ""
        if module.startswith(_RADIX_MODULES):
            self.radix.append((node, f"from {module} import ..."))
            self.source.report(
                node,
                "kept",
                f"{module} is imported from directly: its components are not "
                "migrated, and keep RadixThemesPlugin.",
            )
            return
        if module != "reflex":
            return
        covered = _covered()
        for alias in node.names:
            if alias.name == "*":
                self.radix.append((node, "from reflex import *"))
                self.source.report(
                    node,
                    "unresolved",
                    "from reflex import * binds the Radix components under their "
                    "own names: import the ones of rx.ui by name instead.",
                )
            elif alias.name in covered:
                self.imported[alias.asname or alias.name] = alias.name
        if any(alias.name in covered for alias in node.names):
            self.import_nodes.append(node)

    def _scope(self, node: _Scope) -> None:
        """Visit a scope, where a name it binds to something else hides reflex.

        A name it binds to what the file already binds it to, the reflex module
        or the same name imported from reflex, is that binding still.

        Args:
            node: The function, lambda or comprehension.
        """
        outer, inner = _scope_parts(node)
        for child in outer:
            self._visit(child)
        bindings, used = _scope_names(node)
        hidden_modules = {
            name
            for name in self.modules & bindings.keys()
            if bindings[name] != {_MODULE}
        }
        hidden_imports = {
            name: self.imported.pop(name)
            for name in [*self.imported.keys() & bindings.keys()]
            if bindings[name] != {("from", self.imported[name])}
        }
        hidden = sorted(hidden_modules | hidden_imports.keys())
        if hidden:
            name = getattr(
                node,
                "name",
                "a lambda" if isinstance(node, ast.Lambda) else "a comprehension",
            )
            self.source.report(
                node,
                "unresolved",
                f"{name} binds {', '.join(hidden)} itself: its uses of "
                f"{'it' if len(hidden) == 1 else 'them'} are not migrated. "
                "Check them by hand.",
            )
            # An import the scope may still read stays on reflex.
            self.blocked_names.update(hidden_imports.keys() & used)
        self.modules -= hidden_modules
        try:
            for child in inner:
                self._visit(child)
        finally:
            self.modules |= hidden_modules
            self.imported.update(hidden_imports)

    def _visit(self, node: ast.AST) -> None:
        """Visit a node and what it holds.

        Args:
            node: The node.
        """
        if isinstance(node, ast.ClassDef):
            self._class(node)
            return
        if isinstance(node, _SCOPES):
            self._scope(node)
            return
        if isinstance(node, ast.Call):
            self._call(node)
        elif isinstance(node, ast.Attribute):
            if self._attribute(node):
                return
        elif isinstance(node, ast.Name):
            self._name(node)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            self._radix_classes(node, node.value)
        for child in ast.iter_child_nodes(node):
            self._visit(child)

    def _class(self, node: ast.ClassDef) -> None:
        """Visit a class, noting whether it is a state.

        Args:
            node: The class.
        """
        bases = {_last_name(base) for base in node.bases}
        is_component_state = bool(bases & ({"ComponentState"} | self.component_states))
        is_state = not is_component_state and any(
            base is not None and (base.endswith("State") or base in self.state_classes)
            for base in bases
        )
        if is_component_state:
            self.component_states.add(node.name)
        elif is_state:
            self.state_classes.add(node.name)
        self.in_state += is_state
        for child in ast.iter_child_nodes(node):
            self._visit(child)
        self.in_state -= is_state

    def _target(self, func: ast.expr) -> tuple[str, ...] | None:
        """Read the rx component a callee names.

        Args:
            func: The callee.

        Returns:
            Its names under rx, such as ``("text", "em")``, when it is a
            covered component.
        """
        names: list[str] = []
        while isinstance(func, ast.Attribute):
            names.append(func.attr)
            func = func.value
        if not isinstance(func, ast.Name):
            return None
        names.reverse()
        if func.id in self.modules:
            if names and names[0] in _covered():
                return tuple(names)
            return None
        if func.id in self.imported:
            return (self.imported[func.id], *names)
        return None

    def _attribute(self, node: ast.Attribute) -> bool:
        """Rewrite an attribute that names a covered component.

        Args:
            node: The outermost attribute of a dotted name.

        Returns:
            Whether the node is a dotted name on the reflex module, whose
            parts need no visit.
        """
        names: list[str] = []
        base: ast.expr = node
        while isinstance(base, ast.Attribute):
            names.append(base.attr)
            base = base.value
        if not isinstance(base, ast.Name) or base.id not in self.modules:
            return False
        names.reverse()
        if names[0] == "radix":
            self.radix.append((node, self.source.text(node)))
            self.source.report(
                node,
                "kept",
                f"{self.source.text(node)} is a Radix component by its own name: "
                "not migrated, and keeps RadixThemesPlugin.",
            )
            return True
        if names[0] not in _covered() or id(node) in self.skip:
            return True
        if id(node) in self.blocked_refs:
            return True
        resolved = self._resolve_members(node, names)
        if resolved:
            end = self.source.end(base)
            self.source.edit(end, end, ".ui")
            self.rewritten.add(id(node))
        return True

    def _resolve_members(self, node: Any, names: Sequence[str]) -> bool:
        """Check that rx.ui has every member a dotted name reaches.

        Args:
            node: The node, for the report.
            names: The names after the module.

        Returns:
            Whether the name can be rewritten: rx.ui has it, or rx lacks it too.
        """
        if _resolve("reflex_components_ui", names) is not None:
            return True
        if _resolve("reflex", names) is None:
            return True
        dotted = ".".join(names)
        self.radix.append((node, f"rx.{dotted}"))
        self.source.report(
            node,
            "kept",
            f"rx.ui has no {dotted}: rx.{dotted} is kept, and keeps RadixThemesPlugin.",
        )
        return False

    def _name(self, node: ast.Name) -> None:
        """Visit a name: the module passed on as a value, or a covered import.

        Args:
            node: The name.
        """
        if node.id in self.modules and isinstance(node.ctx, ast.Load):
            self.radix.append((node, node.id))
            self.source.report(
                node,
                "unresolved",
                f"the module {node.id} is passed on as a value: the components "
                "reached through it are not migrated. Pass rx.ui, or name them.",
            )
        elif node.id in self.imported and id(node) in self.blocked_refs:
            self.blocked_names.add(node.id)

    def _call(self, node: ast.Call) -> None:
        """Check the arguments of a call of a covered component.

        Args:
            node: The call.
        """
        if self._app_call(node):
            return
        names = self._target(node.func)
        if names is None or id(node.func) in self.skip:
            return
        if self.in_state and self._held_in_state(node, names):
            func = node.func
            self.blocked_refs.add(id(func))
            while isinstance(func, ast.Attribute):
                func = func.value
            self.blocked_refs.add(id(func))
            return
        args = _literal_args(node)
        component = ".".join(names)
        builds = _builds(names, args)
        given = {keyword.arg for keyword in node.keywords if keyword.arg}
        for keyword in node.keywords:
            if keyword.arg is None:
                self.source.report(
                    keyword,
                    "unresolved",
                    f"the props passed to rx.{component} with ** are not checked: "
                    "check the calls that pass them for the props and styles this "
                    "report lists.",
                )
                continue
            # A namespace and its root take the same props.
            self._notes(component.removesuffix(".root"), keyword)
            # A component rx.ui cannot build from its literal children alone,
            # such as a select without its items, cannot be probed.
            if builds:
                self._keyword(names, args, keyword, given)

    def _app_call(self, node: ast.Call) -> bool:
        """Record the theme of an App(theme=...) call.

        Args:
            node: A call.

        Returns:
            Whether the call is the App of the app.
        """
        func = node.func
        is_app = (
            isinstance(func, ast.Attribute)
            and func.attr == "App"
            and isinstance(func.value, ast.Name)
            and func.value.id in self.modules
        )
        if not is_app:
            return False
        for keyword in node.keywords:
            if keyword.arg == "theme":
                self.app_theme = (node, keyword)
                self.skip.add(id(_callee(keyword.value)))
        return True

    def _held_in_state(self, node: ast.Call, names: tuple[str, ...]) -> bool:
        """Check a component built in a state, which is rendered in the browser.

        Args:
            node: The call.
            names: The component.

        Returns:
            Whether rx.ui cannot render it there, so that it stays on rx.
        """
        kwargs = {}
        for keyword in node.keywords:
            if keyword.arg is None:
                continue
            try:
                kwargs[keyword.arg] = ast.literal_eval(keyword.value)
            except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
                continue
        args = _literal_args(node)
        message = _probe(names, args, _freeze(kwargs), in_state=True)
        if message is None:
            # A probe that failed for another reason tells nothing.
            if _builds(names, args):
                return False
            message = (
                f"rx.ui.{'.'.join(names)} does not build from the literal "
                "children of the call, so whether it renders from state is "
                "unknown."
            )
        self.radix.append((node, f"rx.{'.'.join(names)}"))
        self.source.report(
            node,
            "state",
            f"rx.{'.'.join(names)} is built in a state, and kept: {message}",
        )
        return True

    def _notes(self, component: str, keyword: ast.keyword) -> None:
        """Report what changes with a prop of a component, or with its value.

        Args:
            component: The component, such as ``text.span``.
            keyword: The prop.
        """
        prop = keyword.arg
        note = _PROP_NOTES.get((component, prop))  # pyright: ignore[reportArgumentType]
        if note is None and isinstance(keyword.value, ast.Constant):
            note = _VALUE_NOTES.get((component, prop, keyword.value.value))  # pyright: ignore[reportArgumentType]
        if note is not None:
            self.source.report(keyword, "prop", note)

    def _keyword(
        self,
        names: tuple[str, ...],
        args: Any,
        keyword: ast.keyword,
        given: set[Any],
    ) -> None:
        """Check one prop of a covered component.

        Args:
            names: The component.
            args: Its literal children, frozen.
            keyword: The prop.
            given: The props the call names.
        """
        prop = keyword.arg
        assert prop is not None
        if prop == "style" and isinstance(keyword.value, ast.Name):
            found = self._style_by_name(keyword.value.id)
            if found is None:
                self.source.report(
                    keyword,
                    "unresolved",
                    f"the style {keyword.value.id} is not a dict assigned once at "
                    "the top of a module of the app: it is not checked. Check it "
                    "for the styles this report lists.",
                )
            else:
                self._style(names, args, found[1], given, found[0])
            return
        value, exact = _value(keyword.value, self.modules, prop)
        if value is _UNKNOWN:
            return
        if prop == "style" and isinstance(keyword.value, ast.Dict):
            self._style(names, args, keyword.value, given, self)
            return
        self._check(names, args, keyword, prop, keyword.value, value, exact, given)

    def _style(
        self,
        names: tuple[str, ...],
        args: Any,
        style: ast.Dict,
        given: set[Any],
        owner: _Analysis,
    ) -> None:
        """Check every key of a literal style dict.

        Args:
            names: The component.
            args: Its literal children, frozen.
            style: The dict.
            given: The props of the call.
            owner: The analysis of the file the dict is written in.
        """
        keys = {key.value for key in style.keys if isinstance(key, ast.Constant)}
        for key, node in zip(style.keys, style.values, strict=True):
            if not (isinstance(key, ast.Constant) and isinstance(key.value, str)):
                continue
            value, exact = _value(node, owner.modules, key.value)
            if value is _UNKNOWN:
                continue
            self._check(
                names,
                args,
                key,
                key.value,
                node,
                value,
                exact,
                keys,
                style=True,
                source=owner.source,
            )

    def _style_by_name(self, name: str) -> tuple[_Analysis, ast.Dict] | None:
        """Find the dict a style named by a variable is.

        Args:
            name: The variable.

        Returns:
            The analysis of the file that assigns the dict and the dict, when
            the variable is a dict assigned once at the top of this module or
            imported from another module of the app.
        """
        if name in self.constants:
            return self, self.constants[name]
        origin = self.style_imports.get(name)
        if origin is None:
            return None
        owner = self.project.get(origin[0])
        if owner is None or origin[1] not in owner.constants:
            return None
        return owner, owner.constants[origin[1]]

    def _check(
        self,
        names: tuple[str, ...],
        args: Any,
        at: ast.keyword | ast.Constant,
        key: str,
        node: ast.expr,
        value: Any,
        exact: bool,
        given: set[Any],
        style: bool = False,
        source: _Source | None = None,
    ) -> None:
        """Build the component with one style and report what it raises.

        Args:
            names: The component.
            args: Its literal children, frozen.
            at: The keyword or the key of the style, where an item is reported.
            key: The prop or the style key.
            node: The value as written.
            value: The value, a placeholder Var where it is bound to state.
            exact: Whether the value is the one written.
            given: The other props or keys beside it, for a rewrite.
            style: Whether the key is one of a style dict.
            source: The file the style is written in, this one when left out.
        """
        source = source or self.source
        from reflex_components_ui.style.lower import (
            _LAYOUT,
            _SPACING_SHORTHANDS,
            _space,
        )

        kwargs = {"style": {key: value}} if style else {key: value}
        message = _probe(names, args, _freeze(kwargs), in_state=False)
        if exact:
            self._important(source, at, value)
        if message is None:
            if exact and _bare_lengths(names, args, _freeze(kwargs)):
                written = source.text(node)
                source.report(
                    at,
                    "unit",
                    f"{key}={written} gives a length without a unit, which is not "
                    "valid CSS: the browser drops it from rx, and rx.ui compiles it "
                    "to pixels. Remove it to keep the page as it is, or give it a "
                    "unit.",
                )
            return
        spacing = key in _SPACING_SHORTHANDS and not _declares(names, key)
        if not spacing:
            if not exact and "bound to state" in message:
                prefix = f"if {source.text(node)} is bound to state: "
                if key in {"background", "bg"}:
                    message += (
                        f" When it holds a color, write background_color="
                        f"{source.text(node)}."
                    )
                message = prefix + message
            source.report(at, "style", message)
            return
        replacement = _LAYOUT[key][0]
        rewritable = (
            exact
            and value.__class__ is str
            and replacement not in given
            and _quoted(source, node)
            and (not style or _quoted(source, at))
        )
        if self.fix_spacing and rewritable:
            quote = source.data[source.start(node)]
            new = _space(value)
            start = source.start(at)
            if style:
                key_quote = chr(source.data[start])
                source.edit(
                    start, source.end(at), f"{key_quote}{replacement}{key_quote}"
                )
            else:
                source.edit(start, start + len(key), replacement)
            source.edit(
                source.start(node),
                source.end(node),
                f"{chr(quote)}{new}{chr(quote)}",
            )
            return
        if self.fix_spacing:
            reason = (
                f"{replacement} is already given"
                if replacement in given
                else "its value is not a string literal"
            )
            message += f" Not rewritten: {reason}."
        elif rewritable:
            message += " --fix-spacing rewrites it."
        source.report(at, "spacing", message)

    def _important(self, source: _Source, at: Any, value: Any) -> None:
        """Report the !important a literal style holds.

        Args:
            source: The file the style is written in.
            at: Where the style is.
            value: Its literal value.
        """
        if value.__class__ is dict:
            for item in value.values():
                self._important(source, at, item)
        elif value.__class__ is str and "!important" in value:
            source.report(
                at,
                "important",
                f'"{value}": rx.ui merges a style over the component\'s own, so it '
                "needs no !important to win; remove it.",
            )

    def _radix_classes(self, node: ast.Constant, text: str) -> None:
        """Report the class names of Radix Themes a string holds.

        Args:
            node: The string.
            text: Its value.
        """
        for match in _RADIX_CLASS.finditer(text):
            self.source.report(node, "radix-class", _radix_class_message(match[1]))

    def _module_span(self, node: ast.ImportFrom) -> tuple[int, int]:
        """Find the module name of a from-import, which ast gives no position.

        Args:
            node: The import.

        Returns:
            The offsets of the name's first byte and of the byte after it.
        """
        start = self.source.start(node)
        lines = self.source.data[start : self.source.end(node)].splitlines(
            keepends=True
        )
        tokens = tokenize.tokenize(iter(lines).__next__)
        name = next(
            token
            for token in tokens
            if token.type == tokenize.NAME and token.string == node.module
        )
        (row, column), (_, end_column) = name.start, name.end
        line_start = start + sum(len(line) for line in lines[: row - 1])
        line = lines[row - 1].decode()
        return (
            line_start + len(line[:column].encode()),
            line_start + len(line[:end_column].encode()),
        )

    def _rewrite_imports(self) -> None:
        """Move the covered components of from-imports to reflex_components_ui."""
        for node in self.import_nodes:
            moved = [
                index
                for index, alias in enumerate(node.names)
                if (alias.asname or alias.name) in self.imported
                and (alias.asname or alias.name) not in self.blocked_names
            ]
            self.moved.update(
                node.names[index].asname or node.names[index].name for index in moved
            )
            for alias in node.names:
                local = alias.asname or alias.name
                if local in self.blocked_names:
                    self.source.report(
                        alias,
                        "kept",
                        f"{local} stays imported from reflex for the use that stays "
                        f"on rx, and so do its other uses: name them "
                        f"rx.ui.{alias.name} to migrate them.",
                    )
            if not moved:
                continue
            if len(moved) == len(node.names):
                start, end = self._module_span(node)
                self.source.edit(start, end, "reflex_components_ui")
                continue
            names = ", ".join(self.source.text(node.names[index]) for index in moved)
            line = f"from reflex_components_ui import {names}"
            close = self.source.end(node)
            self.source.remove(node.names, moved, close)
            self.source.edit(close, close, f"\n{self.source.indent(node)}{line}")


def _quoted(source: _Source, node: Any) -> bool:
    """Tell whether a node is a plain quoted string, without a prefix.

    Args:
        source: The file of the node.
        node: A node.

    Returns:
        Whether its source starts with a quote.
    """
    start = source.start(node)
    return isinstance(node, ast.Constant) and source.data[start : start + 1] in (
        b'"',
        b"'",
    )


def _module_file(
    path: Path, node: ast.ImportFrom, roots: Sequence[Path]
) -> Path | None:
    """Find the file of the app a from-import reads.

    Args:
        path: The file the import is in.
        node: The import.
        roots: The directories an absolute import starts from.

    Returns:
        The module's file, when it is one of the app.
    """
    parts = (node.module or "").split(".") if node.module else []
    bases = [path.parents[node.level - 1]] if node.level else list(roots)
    for base in bases:
        module = base.joinpath(*parts)
        for file in (module.with_suffix(".py"), module / "__init__.py"):
            if parts and file.is_file():
                return file
    return None


def _radix_class_message(name: str) -> str:
    """Word the report of a class name of Radix Themes.

    Args:
        name: The class name.

    Returns:
        The message.
    """
    return (
        f'targets the Radix Themes class "{name}", which no rx.ui component '
        "carries: style the component through its props and style, or give it a "
        "class_name of your own."
    )


def _last_name(node: ast.expr) -> str | None:
    """Read the last name of a dotted name.

    Args:
        node: An expression.

    Returns:
        The name, or None when the expression is no dotted name.
    """
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Name):
        return node.id
    return None


def _callee(node: ast.expr) -> ast.expr | None:
    """Read the callee of a call.

    Args:
        node: An expression.

    Returns:
        The callee when the expression is a call.
    """
    return node.func if isinstance(node, ast.Call) else None


_UNKNOWN = object()
# A value read from state, which a probe is given as a Var.
_STATE = object()


@dataclasses.dataclass(frozen=True, slots=True)
class _Color:
    """An rx.color(...) call with literal arguments, which a probe evaluates.

    Attributes:
        args: Its arguments.
    """

    args: tuple[Any, ...]


def _literal_args(node: ast.Call) -> Any:
    """Read the children of a call that are literals.

    Args:
        node: The call.

    Returns:
        The positional arguments when all of them are literals, else none,
        frozen.
    """
    try:
        return _freeze([ast.literal_eval(arg) for arg in node.args])
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return _freeze([])


def _value(node: ast.expr, modules: set[str], key: str = "") -> tuple[Any, bool]:
    """Read the value of a prop or a style as rx.ui would see it.

    Args:
        node: The value as written.
        modules: The names of the reflex module.
        key: The prop or the style key it is the value of.

    Returns:
        The value and whether it is exactly the one written: a literal, or a
        dict of them. A value read from state is a placeholder Var, and a value
        that cannot be read is ``_UNKNOWN``, except for a margin or padding
        prop of Radix, which rx.ui refuses whatever its value: a placeholder.
    """
    from reflex_components_ui.style.lower import _SPACING_SHORTHANDS

    value, exact = _read(node, modules)
    if value is _UNKNOWN and key in _SPACING_SHORTHANDS:
        return _STATE, False
    return value, exact


def _read(node: ast.expr, modules: set[str]) -> tuple[Any, bool]:
    """Read a value as written, without regard to what it is the value of.

    Args:
        node: The value as written.
        modules: The names of the reflex module.

    Returns:
        As for :func:`_value`.
    """
    try:
        return ast.literal_eval(node), True
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        pass
    if isinstance(node, ast.Dict):
        out: dict[str, Any] = {}
        exact = True
        for key, item in zip(node.keys, node.values, strict=True):
            if not (isinstance(key, ast.Constant) and isinstance(key.value, str)):
                return _UNKNOWN, False
            value, item_exact = _read(item, modules)
            if value is _UNKNOWN:
                return _UNKNOWN, False
            out[key.value] = value
            exact &= item_exact
        return out, exact
    if isinstance(node, ast.Call):
        func = node.func
        if (
            isinstance(func, ast.Attribute)
            and isinstance(func.value, ast.Name)
            and func.value.id in modules
        ):
            if func.attr in _VAR_CALLS:
                return _STATE, False
            if func.attr == "color" and not node.keywords:
                try:
                    args = tuple(ast.literal_eval(arg) for arg in node.args)
                except (
                    ValueError,
                    TypeError,
                    SyntaxError,
                    MemoryError,
                    RecursionError,
                ):
                    return _UNKNOWN, False
                return _Color(args), True
        func_base = func.value if isinstance(func, ast.Attribute) else None
        return (_state_like(func_base, modules), False)
    return _state_like(node, modules), False


def _state_like(node: ast.expr | None, modules: set[str]) -> Any:
    """Read an expression that may hold a value of state.

    Args:
        node: The expression.
        modules: The names of the reflex module.

    Returns:
        A placeholder Var when the expression reads an attribute or an item of
        something other than the reflex module, as ``State.color`` does, and
        ``_UNKNOWN`` otherwise.
    """
    if not isinstance(node, (ast.Attribute, ast.Subscript)):
        return _UNKNOWN
    base: ast.expr = node
    while isinstance(base, (ast.Attribute, ast.Subscript, ast.Call)):
        base = base.func if isinstance(base, ast.Call) else base.value
    # In a method of a state, self holds Python values, not Vars.
    if isinstance(base, ast.Name) and base.id not in modules and base.id != "self":
        return _STATE
    return _UNKNOWN


def _theme(source: _Source, call: ast.Call, module: str, *, keep: bool) -> str:
    """Turn an rx.theme(...) call into an rx.ui.Theme(...).

    Args:
        source: The file the call is in.
        call: The call.
        module: The name of the reflex module in the file the theme goes to.
        keep: Whether the call is changed in place. Otherwise the file is left
            as it is and only the source of the new theme is returned.

    Returns:
        The source of the theme, with the options rx.ui.Theme does not take
        left out and reported.
    """
    arguments = _arguments(call)
    drop = []
    for index, arg in enumerate(arguments):
        if isinstance(arg, ast.keyword) and arg.arg in _THEME_OPTIONS:
            continue
        if isinstance(arg, ast.keyword) and arg.arg is None:
            source.report(
                arg,
                "theme",
                "the options of the theme passed with ** are kept: rx.ui.Theme "
                f"takes {', '.join(sorted(_THEME_OPTIONS))}.",
            )
            continue
        drop.append(index)
        what = f"option {arg.arg}" if isinstance(arg, ast.keyword) else "child"
        source.report(
            arg,
            "theme",
            f"rx.ui.Theme takes no {what}: left out of the theme of UIPlugin. "
            "Render it in the page, or wrap the page in rx.ui.theme(...).",
        )
    saved = len(source.edits)
    source.edit(source.start(call.func), source.end(call.func), f"{module}.ui.Theme")
    source.remove(arguments, drop, source.end(call) - 1)
    text = source.apply(source.start(call), source.end(call))
    if not keep:
        del source.edits[saved:]
    return text


def _literal_theme(call: ast.Call) -> bool:
    """Tell whether the options an rx.ui.Theme keeps of an rx.theme are literals.

    Only then does the theme mean the same in another file.

    Args:
        call: The rx.theme(...) call.

    Returns:
        Whether every kept option, and every mapping passed with ``**``, is a
        literal.
    """
    for keyword in call.keywords:
        if keyword.arg is None or keyword.arg in _THEME_OPTIONS:
            try:
                ast.literal_eval(keyword.value)
            except ValueError:
                return False
    return True


def _is_theme_call(node: ast.expr | None, modules: set[str]) -> bool:
    """Tell whether an expression is an rx.theme(...) call.

    Args:
        node: The expression.
        modules: The names of the reflex module.

    Returns:
        Whether it is one.
    """
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "theme"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id in modules
    )


class _Config:
    """The rxconfig.py of the app: its Config call and its plugins."""

    def __init__(self, analysis: _Analysis, tree: ast.Module):
        """Find the Config call and the plugins in it.

        Args:
            analysis: The analysis of the file, whose imports are collected.
            tree: Its syntax tree.
        """
        self.source = analysis.source
        self.modules = analysis.modules
        self.config: ast.Call | None = None
        self.plugins: ast.List | None = None
        self.plugins_keyword: ast.keyword | None = None
        self.radix: list[int] = []
        self.ui = False
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and _last_name(node.func) == "Config":
                self.config = node
                for keyword in node.keywords:
                    if keyword.arg == "plugins":
                        self.plugins_keyword = keyword
        if self.plugins_keyword is not None and isinstance(
            self.plugins_keyword.value, ast.List
        ):
            self.plugins = self.plugins_keyword.value
            for index, item in enumerate(self.plugins.elts):
                name = _last_name(item.func if isinstance(item, ast.Call) else item)
                if name == "RadixThemesPlugin":
                    self.radix.append(index)
                    if isinstance(item, ast.Call):
                        for keyword in item.keywords:
                            analysis.skip.add(id(_callee(keyword.value)))
                elif name == "UIPlugin":
                    self.ui = True

    def _problem(self) -> str | None:
        """Find what keeps the plugins from being changed.

        Returns:
            What to do by hand, or None when the plugins can be changed.
        """
        if self.config is None:
            return (
                "no rx.Config(...) call: add rx.plugins.UIPlugin() to the plugins "
                "of the app yourself."
            )
        if self.plugins_keyword is not None and self.plugins is None:
            return (
                "plugins is not a list: add rx.plugins.UIPlugin() to it yourself, "
                "and remove RadixThemesPlugin once no Radix component is left."
            )
        if not self.modules:
            return (
                "reflex is not imported as a module: add rx.plugins.UIPlugin() to "
                "the plugins yourself."
            )
        return None

    def migrate(
        self,
        app_theme: tuple[_Analysis, ast.Call, ast.keyword] | None,
        keeps: list[Item],
    ) -> bool:
        """Configure UIPlugin, and remove RadixThemesPlugin when nothing needs it.

        Args:
            app_theme: The file, the call and the keyword of an App(theme=...),
                whose theme wins over the one of RadixThemesPlugin, as it does
                in Reflex.
            keeps: Where a Radix component stays in the app.

        Returns:
            Whether RadixThemesPlugin is gone, so that App(theme=...) can go too.
        """
        source = self.source
        problem = self._problem()
        if problem is not None:
            at = self.plugins_keyword or self.config
            if at is None:
                source.items.append(Item(source.path, 1, 1, "config", problem))
            else:
                source.report(at, "config", problem)
            return False
        assert self.config is not None
        module = min(self.modules)
        elts = self.plugins.elts if self.plugins is not None else []
        close = source.end(self.plugins) - 1 if self.plugins is not None else 0
        if keeps and self.radix:
            root = source.path.parent
            where = ", ".join(
                f"{item.format(root).split(': [', 1)[0]} ({item.message})"
                for item in keeps
            )
            source.report(
                elts[self.radix[0]],
                "config",
                "RadixThemesPlugin stays, for the Radix components that remain: "
                f"{where}.",
            )
        gone = not keeps
        if self.ui:
            if self.radix and gone:
                source.remove(elts, self.radix, close)
            return gone
        replace = self.radix and gone
        theme = self._theme(module, app_theme, in_place=bool(replace))
        if replace:
            self._replace(elts[self.radix[0]], module, theme, app_theme is not None)
            source.remove(elts, self.radix[1:], close)
            return True
        plugin = (
            f"{module}.plugins.UIPlugin({'' if theme is None else f'theme={theme}'})"
        )
        if self.plugins is None:
            _insert_item(
                source,
                _arguments(self.config),
                self.config.func.end_lineno or 1,
                source.end(self.config.func) + 1,
                f"plugins=[{plugin}]",
            )
        else:
            _insert_item(
                source,
                elts,
                self.plugins.lineno,
                source.start(self.plugins) + 1,
                plugin,
            )
        return gone

    def _replace(
        self, plugin: ast.expr, module: str, theme: str | None, from_app: bool
    ) -> None:
        """Turn RadixThemesPlugin into UIPlugin where it is written.

        Args:
            plugin: The plugin as written.
            module: The name of the reflex module.
            theme: The source of the theme, or None for the default one.
            from_app: Whether the theme comes from App(theme=...), so that it
                replaces the one of the plugin.
        """
        source = self.source
        name = f"{module}.plugins.UIPlugin"
        if not isinstance(plugin, ast.Call):
            source.edit(source.start(plugin), source.end(plugin), name)
            return
        arguments = _arguments(plugin)
        keyword = next((k for k in plugin.keywords if k.arg == "theme"), None)
        convertible = keyword is not None and _is_theme_call(
            keyword.value, self.modules
        )
        if theme is not None and (from_app or not convertible):
            text = f"{name}(theme={theme})"
            source.edit(source.start(plugin), source.end(plugin), text)
            return
        source.edit(source.start(plugin.func), source.end(plugin.func), name)
        # The theme was converted in place: only the other arguments go.
        drop = [
            index
            for index, arg in enumerate(arguments)
            if not (convertible and arg is keyword)
        ]
        source.remove(arguments, drop, source.end(plugin) - 1)

    def _theme(
        self,
        module: str,
        app_theme: tuple[_Analysis, ast.Call, ast.keyword] | None,
        in_place: bool,
    ) -> str | None:
        """Find the theme of the app and write it as an rx.ui.Theme.

        Args:
            module: The name of the reflex module in rxconfig.py.
            app_theme: The file, the call and the keyword of an App(theme=...).
            in_place: Whether a theme of RadixThemesPlugin is converted where
                it is written, the plugin becoming UIPlugin.

        Returns:
            The source of the theme, or None for the default one.
        """
        if app_theme is not None:
            analysis, _, keyword = app_theme
            value = keyword.value
            if isinstance(value, ast.Call) and _is_theme_call(value, analysis.modules):
                if _literal_theme(value):
                    return _theme(analysis.source, value, module, keep=False)
                analysis.source.report(
                    keyword,
                    "theme",
                    "the theme of App uses names of its file, which are not "
                    "defined in rxconfig.py: it stays, and UIPlugin has the "
                    "default theme. Give UIPlugin an rx.ui.Theme(...) with the "
                    "same options yourself.",
                )
                return None
            analysis.source.report(
                keyword,
                "theme",
                "the theme of App is not an rx.theme(...) call: give UIPlugin "
                "an rx.ui.Theme(...) with the same options yourself.",
            )
            return None
        if not self.radix or self.plugins is None:
            return None
        plugin = self.plugins.elts[self.radix[0]]
        if not isinstance(plugin, ast.Call):
            return None
        for keyword in plugin.keywords:
            if keyword.arg != "theme":
                continue
            if isinstance(keyword.value, ast.Call) and _is_theme_call(
                keyword.value, self.modules
            ):
                return _theme(self.source, keyword.value, module, keep=in_place)
            self.source.report(
                keyword,
                "theme",
                "the theme of RadixThemesPlugin is not an rx.theme(...) call: give "
                "UIPlugin an rx.ui.Theme(...) with the same options yourself.",
            )
        return None


def migrate(paths: Sequence[Path], *, fix_spacing: bool = False) -> Result:
    """Migrate the files under some paths from rx to rx.ui.

    Nothing is written: the result holds the migrated sources.

    Args:
        paths: Files and directories. The rxconfig.py of the app is changed
            when one of them is the directory that holds it.
        fix_spacing: Whether to rewrite the margin and padding props of Radix,
            which rx ignores, into the styles that set the spacing Radix means.

    Returns:
        The changed sources and the report.
    """
    paths = [Path(path).absolute() for path in paths]
    rxconfig = _find_rxconfig(paths)
    analyses: list[_Analysis] = []
    sources: list[_Source] = []
    project: dict[Path, _Analysis] = {}
    trees: list[tuple[_Analysis, ast.Module]] = []
    config = None
    for file in _source_files(paths):
        source = _Source(file, file.read_bytes())
        sources.append(source)
        if file.suffix in _STYLESHEETS:
            _scan_stylesheet(source)
            continue
        try:
            source.data.decode()
            tree = ast.parse(source.data, filename=str(file))
        except (SyntaxError, UnicodeDecodeError) as error:
            source.items.append(
                Item(
                    file,
                    getattr(error, "lineno", None) or 1,
                    1,
                    "skipped",
                    f"not migrated: {error.__class__.__name__}: {error}",
                )
            )
            continue
        analysis = _Analysis(source, fix_spacing)
        analysis.collect(tree, [path for path in paths if path.is_dir()])
        analysis.project = project
        project[file] = analysis
        trees.append((analysis, tree))
    for analysis, tree in trees:
        if analysis.source.path == rxconfig:
            config = _Config(analysis, tree)
        analysis.run(tree)
        analyses.append(analysis)
    if config is not None:
        _migrate_config(config, analyses)
    changes: dict[Path, tuple[str, str]] = {}
    items: list[Item] = []
    for source in sources:
        items.extend(source.items)
        if source.edits:
            old = source.data.decode()
            new = source.apply()
            if new != old:
                changes[source.path] = (old, new)
    # A dict of styles shared by several components is reported once.
    return Result(changes, sorted(set(items)))


def _migrate_config(config: _Config, analyses: Sequence[_Analysis]) -> None:
    """Move the theme to UIPlugin, once the components of every file are known.

    Args:
        config: The rxconfig.py of the app.
        analyses: The analysis of every Python file.
    """
    keeps: list[Item] = []
    app_theme = None
    for analysis in analyses:
        for node, what in analysis.radix:
            keeps.append(analysis.source.item(node, "kept", what))
        if analysis.app_theme is not None and app_theme is None:
            app_theme = (analysis, *analysis.app_theme)
    keeps.sort()
    radix_gone = config.migrate(app_theme, keeps)
    if app_theme is None:
        return
    analysis, call, keyword = app_theme
    source = analysis.source
    if config.ui:
        # The theme was not read into the UIPlugin the app already has.
        source.report(
            keyword,
            "theme",
            "rxconfig.py already has UIPlugin, which the migration leaves as it "
            "is: App(theme=...) stays. Give UIPlugin an rx.ui.Theme(...) with the "
            "same options yourself, then remove it.",
        )
        return
    value = keyword.value
    if (
        isinstance(value, ast.Call)
        and _is_theme_call(value, analysis.modules)
        and not _literal_theme(value)
    ):
        # Reported where the theme of UIPlugin was looked for.
        return
    if radix_gone:
        arguments = _arguments(call)
        source.remove(arguments, [arguments.index(keyword)], source.end(call) - 1)
    else:
        source.report(
            keyword,
            "theme",
            "App(theme=...) stays for the Radix components that remain; UIPlugin "
            "has the same theme as an rx.ui.Theme.",
        )


def _scan_stylesheet(source: _Source) -> None:
    """Report the class names of Radix Themes in a stylesheet.

    Args:
        source: The stylesheet.
    """
    for number, line in enumerate(
        source.data.decode("utf-8", "replace").splitlines(), 1
    ):
        for match in _RADIX_CLASS.finditer(line):
            source.items.append(
                Item(
                    source.path,
                    number,
                    match.start() + 1,
                    "radix-class",
                    _radix_class_message(match[1]),
                )
            )


def main(argv: Sequence[str] | None = None) -> int:
    """Run the migration from the command line.

    Args:
        argv: The arguments, those of the process when left out.

    Returns:
        The exit status: 1 with --check when a file would change, else 0.
    """
    parser = argparse.ArgumentParser(
        prog="python -m reflex_components_ui.migrate",
        description="Move an app from the Radix components of rx to rx.ui.",
    )
    parser.add_argument(
        "paths",
        nargs="+",
        type=Path,
        help="the root of the app, the directory of rxconfig.py, or files in it",
    )
    parser.add_argument(
        "--check", action="store_true", help="change nothing, only report"
    )
    parser.add_argument("--diff", action="store_true", help="print the diff")
    parser.add_argument(
        "--fix-spacing",
        action="store_true",
        help="rewrite the margin and padding props of Radix, which rx ignores, "
        "into the styles that set that spacing: this adds spacing the page "
        "never had",
    )
    options = parser.parse_args(argv)
    result = migrate(options.paths, fix_spacing=options.fix_spacing)
    root = Path.cwd()
    if options.diff:
        sys.stdout.write(result.diff(root))
    if not options.check:
        for path, (_, new) in result.changes.items():
            path.write_bytes(new.encode())
    for item in result.items:
        sys.stdout.write(item.format(root) + "\n")
    verb = "would change" if options.check else "changed"
    sys.stdout.write(
        f"{len(result.changes)} file{'s' * (len(result.changes) != 1)} {verb}, "
        f"{len(result.items)} item{'s' * (len(result.items) != 1)} to review.\n"
    )
    return 1 if options.check and result.changes else 0


if __name__ == "__main__":
    sys.exit(main())
