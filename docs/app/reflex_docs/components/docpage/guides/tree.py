"""Keyboard-accessible file trees for the documentation guides."""

import reflex as rx

FileTree = dict[str, "FileTree | None"]
_ROW = "flex min-w-0 items-center gap-2 rounded-md py-1.5 pr-2"


def _entry(name: str, children: FileTree | None) -> rx.Component:
    """Render a file, an empty folder, or a collapsible directory."""
    label = (
        rx.icon(
            "file" if children is None else "folder",
            size=16,
            aria_hidden=True,
            class_name="shrink-0 text-muted-foreground",
        ),
        rx.el.span(
            rx.el.span(
                "Folder " if children is not None else "File ", class_name="sr-only"
            ),
            name,
            class_name="min-w-0 break-words",
        ),
    )
    if not children:
        return rx.el.div(*label, class_name=_ROW + " pl-7")
    return rx.el.details(
        rx.el.summary(
            rx.icon("chevron-right", size=12, aria_hidden=True, class_name="shrink-0"),
            *label,
            class_name=_ROW
            + " cursor-pointer list-none pl-2 hover:bg-muted focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring [&::-webkit-details-marker]:hidden",
        ),
        _entries(children),
        open=True,
        class_name="[&[open]>summary>svg:first-child]:rotate-90",
    )


def _entries(files: FileTree) -> rx.Component:
    """Keep directory entries in the order supplied by the author."""
    return rx.el.ul(
        *[rx.el.li(_entry(name, children)) for name, children in files.items()],
        class_name="m-0 list-none p-0",
    )


def file_tree(files: FileTree, label: str = "Project files") -> rx.Component:
    """Display a file hierarchy with folders expanded by default.

    Args:
        files: A mapping of names to nested dictionaries for folders or None for files.
        label: Accessible name of the file hierarchy.

    Returns:
        A list of files and folders that open with a click or the keyboard.
    """
    return rx.el.figure(
        _entries(files),
        aria_label=label,
        class_name="m-0 mb-6 rounded-xl border border-border bg-background p-3 font-mono text-sm leading-5 text-foreground [&_details>ul]:ml-3.5 [&_details>ul]:border-l [&_details>ul]:border-border [&_details>ul]:pl-1.5",
    )
