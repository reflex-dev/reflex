"""A projection of a rendered component that a test compares in full."""

from typing import Any


def tree(rendered: dict[str, Any]) -> Any:
    """Project a render onto what a test reads: names, props and text.

    Args:
        rendered: The render of a component.

    Returns:
        The text of a text node, ``("svg",)`` for an icon, the branches of a
        condition, else the name, the props and the projection of each child.
    """
    if "contents" in rendered:
        return rendered["contents"]
    if "cond_state" in rendered:
        return (
            "cond",
            rendered["cond_state"],
            tree(rendered["true_value"]),
            tree(rendered["false_value"]),
        )
    if rendered.get("name") == '"svg"':
        return ("svg",)
    return (
        rendered["name"],
        rendered["props"],
        [tree(child) for child in rendered["children"]],
    )
