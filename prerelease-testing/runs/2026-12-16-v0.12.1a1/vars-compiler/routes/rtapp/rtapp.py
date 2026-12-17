import os
import reflex as rx

assert f"/envs/{os.environ.get('EXPECT_VENV', 'new')}/" in rx.__file__, rx.__file__

SC = os.environ["SCENARIO"]

def mk(label):
    def page():
        return rx.text(label)
    page.__name__ = "p_" + "".join(c if c.isalnum() else "_" for c in label)
    return page

app = rx.App()

ROUTES = {
    "blog_slug_new": ["/blog/[slug]", "/blog/new"],
    "blog_new_first": ["/blog/new", "/blog/[slug]"],
    "a_id_edit": ["/a/[id]", "/a/[id]/edit", "/a"],
    "catchall_static": ["/", "/docs/[[...splat]]", "/docs/intro", "/docs"],
    "root_catchall": ["/", "/[[...splat]]", "/about"],
    "single_catchall": ["/a/[...rest]", "/a/new"],
    "index_index": ["/", "/index"],
    "index_Index": ["/", "/Index"],
    "trailing": ["/about", "/about/"],
    "case_static": ["/About", "/about"],
    "case_dyn": ["/Item/[id]", "/item/[id]"],
    "dyn_names": ["/item/[id]", "/item/[slug]"],
    "dyn_names_deeper": ["/item/[id]", "/item/[slug]/edit"],
    "catchall_vs_dyn": ["/a/[id]", "/a/[[...rest]]"],
    "lang_case": ["/[lang]/About", "/[lang]/about"],
    "lang_ok": ["/[lang]/about", "/[lang]/contact", "/[lang]"],
    "unicode_case": ["/Café", "/café"],
    "sharp_s": ["/straße", "/STRASSE"],
    "dunder": ["/my__page", "/my__Page"],
    "dunder_ok": ["/foo__bar", "/foo", "/foo__bar/[id]"],
    "nested_static_dyn": ["/shop/[cat]/x/[id]", "/shop/[cat]/y/[slug]"],
    "mixed_prefix": ["/a/b", "/A/c", "/a/B/[id]", "/a/b/[id]"],
    "dash_case": ["/my-page", "/My-Page"],
    "same_comp": None,
    "decorator": None,
    "custom404": None,
    "dup_exact": ["/x", "/x"],
}[SC]

if SC == "same_comp":
    p = mk("shared")
    app.add_page(p, route="/x")
    app.add_page(p, route="/y")
    app.add_page(p, route="/")
elif SC == "decorator":
    @rx.page(route="/deco")
    def deco():
        return rx.text("deco")
    app.add_page(mk("other"), route="/Deco2")
    app.add_page(mk("idx"), route="/")
elif SC == "custom404":
    app.add_page(mk("idx"), route="/")
    app.add_custom_404_page(mk("nf"))
    app.add_page(mk("p404"), route="/404x")
else:
    for r in ROUTES:
        app.add_page(mk(r), route=r)
