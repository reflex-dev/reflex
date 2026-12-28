"""Web fonts are requested before the stylesheet asks for them."""

from reflex_docs.fonts import font_preloads


def test_font_preloads_use_the_bundled_files():
    """Each preload points at the file that the theme's font face loads."""
    links = font_preloads()
    assert [link.render()["props"] for link in links] == [
        [
            'as:"font"',
            'crossOrigin:"anonymous"',
            f"href:{name}",
            'rel:"preload"',
            'type:"font/woff2"',
        ]
        for name in ("interLatin", "geistMonoLatin")
    ]
    assert [
        next(lib for lib in link._get_all_imports() if lib.endswith("?url"))
        for link in links
    ] == [
        "@fontsource-variable/inter/files/inter-latin-opsz-normal.woff2?url",
        "@fontsource-variable/geist-mono/files/geist-mono-latin-wght-normal.woff2?url",
    ]
