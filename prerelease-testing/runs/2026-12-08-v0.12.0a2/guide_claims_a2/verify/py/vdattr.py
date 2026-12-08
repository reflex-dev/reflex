"""VERIFIER: compiled prop name for custom_attrs data-/aria- with underscore. usage: vdattr.py <venv-substr>"""
import sys
import reflex as rx
assert sys.argv[1] in rx.__file__, rx.__file__
c = rx.el.div("x", custom_attrs={"data-url_code": "en", "aria-my_label": "lbl"}, class_name="dhook")
print([p for p in c.render()["props"] if "data" in p or "aria" in p])
