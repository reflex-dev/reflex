from reflex_components_core.el.elements.scripts import Script


def test_script_fetch_priority():
    """A script renders fetch_priority as fetchPriority."""
    script = Script.create(src="/analytics.js", fetch_priority="low")
    assert script.render() == {
        "name": '"script"',
        "props": ['fetchPriority:"low"', 'src:"/analytics.js"'],
        "children": [],
    }
