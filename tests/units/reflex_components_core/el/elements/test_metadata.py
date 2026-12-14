from reflex_components_core.el.elements.metadata import Link


def test_link_fetch_priority():
    """A link renders fetch_priority as fetchPriority."""
    link = Link.create(rel="preload", href="/font.woff2", fetch_priority="high")
    assert link.render() == {
        "name": '"link"',
        "props": ['fetchPriority:"high"', 'href:"/font.woff2"', 'rel:"preload"'],
        "children": [],
    }
