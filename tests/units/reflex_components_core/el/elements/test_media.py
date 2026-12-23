from reflex_components_core.el.elements.media import Img, Source


def test_img_fetch_priority():
    """An image renders fetch_priority as fetchPriority."""
    image = Img.create(src="/hero.webp", fetch_priority="high")
    assert image.render() == {
        "name": '"img"',
        "props": ['fetchPriority:"high"', 'src:"/hero.webp"'],
        "children": [],
    }


def test_source_dimensions():
    """A picture source renders width and height as attributes."""
    source = Source.create(
        media="(min-width: 768px)", src_set="/wide.webp", width=1200, height=581
    )
    assert source.render() == {
        "name": '"source"',
        "props": [
            "height:581",
            'media:"(min-width: 768px)"',
            'srcSet:"/wide.webp"',
            "width:1200",
        ],
        "children": [],
    }


def test_img_dimensions_style_the_image():
    """An image's width and height keep styling the image instead of becoming attributes."""
    image = Img.create(src="/logo.png", width="5em", height="auto")
    assert str(image) == (
        'jsx("img",{css:({ ["width"] : "5em", ["height"] : "auto" }),src:"/logo.png"},)'
    )
