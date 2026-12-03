import reflex as rx


def test_text_area_padding_applies_to_the_inner_textarea_only():
    """Padding moves to the inner textarea instead of padding the root twice."""
    text_area = rx.text_area(padding="20px")

    assert text_area._add_style_recursive({}).render()["props"] == [
        'css:({ ["& textarea"] : ({ ["padding"] : "20px" }) })'
    ]


def test_text_area_padding_is_stable_across_style_passes():
    """Styling the same text area twice gives the same result."""
    text_area = rx.text_area(padding="20px")
    first = text_area._add_style_recursive({}).render()["props"]

    assert text_area._add_style_recursive({}).render()["props"] == first


def test_text_area_padding_merges_with_an_inner_textarea_style():
    """Padding still reaches the inner textarea when it already has a style."""
    text_area = rx.text_area(padding="20px", style={"& textarea": {"color": "red"}})

    assert text_area._add_style_recursive({}).render()["props"] == [
        'css:({ ["& textarea"] : ({ ["padding"] : "20px", ["color"] : "red" }) })'
    ]
