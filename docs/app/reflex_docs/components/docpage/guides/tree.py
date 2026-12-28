"""Keyboard-accessible file trees for the documentation guides."""

import reflex as rx

FileTree = dict[str, "FileTree | None"]


def _label(name: str, kind: str, *icons: str) -> tuple[rx.Component, ...]:
    """Name a tree entry, announcing whether it is a file or a folder.

    Args:
        name: The file or folder name.
        kind: "File" or "Folder", read out before the name.
        icons: The icon for the entry, then the one for an open folder.

    Returns:
        The icons followed by the name.
    """
    return (
        *(rx.icon(icon, size=16, stroke_width=1.6, aria_hidden=True) for icon in icons),
        rx.el.span(rx.el.span(f"{kind} ", class_name="sr-only"), name),
    )


def _entry(name: str, children: FileTree | None) -> rx.Component:
    """Render a file, an empty folder, or a collapsible directory."""
    if children is None:
        return rx.el.div(*_label(name, "File", "file"))
    if not children:
        return rx.el.div(
            *_label(name, "Folder", "folder"), custom_attrs={"data-folder": ""}
        )
    return rx.el.details(
        rx.el.summary(*_label(name, "Folder", "folder", "folder-open")),
        _entries(children),
        open=True,
    )


def _entries(files: FileTree) -> rx.Component:
    """Keep directory entries in the order supplied by the author."""
    return rx.el.ul(*[
        rx.el.li(_entry(name, children)) for name, children in files.items()
    ])


def file_tree(files: FileTree, label: str = "Project files") -> rx.Component:
    """Display a file hierarchy with folders expanded by default.

    Args:
        files: A mapping of names to nested dictionaries for folders or None for files.
        label: Accessible name of the file hierarchy.

    Returns:
        A list of files and folders that open with a click or the keyboard.
    """
    return rx.el.figure(_entries(files), aria_label=label, class_name="docs-file-tree")
