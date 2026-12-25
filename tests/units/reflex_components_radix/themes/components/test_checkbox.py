from reflex_components_radix.themes.components.checkbox import checkbox


def test_checkbox_label_prop_is_the_label_text():
    """The label prop becomes the label text instead of a checkbox prop."""
    rendered = checkbox(name="accept", label="Accept terms and conditions").render()

    (flex,) = rendered["children"]
    box, label = flex["children"]
    assert rendered["props"] == ['as:"label"', 'size:"2"']
    assert flex["props"] == ['gap:"2"']
    assert box["props"] == ['name:"accept"', 'size:"2"']
    assert label == {"contents": '"Accept terms and conditions"'}


def test_checkbox_positional_text_is_the_label_text():
    """The first positional argument still sets the label text."""
    rendered = checkbox("Basic Checkbox").render()

    (flex,) = rendered["children"]
    box, label = flex["children"]
    assert box["props"] == ['size:"2"']
    assert label == {"contents": '"Basic Checkbox"'}
