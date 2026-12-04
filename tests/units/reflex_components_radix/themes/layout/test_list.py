import reflex as rx


def test_list_item_renders_text_child_as_span():
    """A text child renders as a span, and the caller's text is left unchanged."""
    text = rx.text("x")
    item = rx.list.item(text)

    assert str(item) == 'jsx("li",{},jsx(RadixThemesText,{as:"span"},"x"))'
    assert str(text) == 'jsx(RadixThemesText,{as:"p"},"x")'


def test_list_item_displays_icon_child_inline():
    """An icon child without a display gets an inline one on a copy."""
    icon = rx.icon("check")
    item = rx.list.item(icon)

    assert (
        str(item) == 'jsx("li",{},jsx(LucideCheck,{css:({ ["display"] : "inline" })},))'
    )
    assert str(icon) == "jsx(LucideCheck,{},)"


def test_list_item_keeps_icon_display():
    """An icon child that sets its own display keeps it."""
    icon = rx.icon("check", display="block")
    item = rx.list.item(icon)

    assert item.children[0] is icon
