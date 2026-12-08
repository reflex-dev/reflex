"""VERIFIER: emit JS for StringVar.title()/capitalize() on tricky strings; node evaluates them. usage: vtitle.py <venv-substr> <out.js>"""
import json, sys
import reflex as rx
assert sys.argv[1] in rx.__file__, rx.__file__
cases = ["ǆemal", "ßa x", "jean-luc", "ǈ x", "ﬁne art"]
lines = []
for s in cases:
    for m in ("title", "capitalize"):
        js = str(getattr(rx.Var.create(s), m)())
        lines.append(f"try {{ console.log(JSON.stringify([{json.dumps(s)}, {json.dumps(m)}, ({js}), {json.dumps(getattr(s, m)())}])) }} catch (e) {{ console.log('ERR', {json.dumps(s)}, {json.dumps(m)}, String(e)) }}")
open(sys.argv[2], "w").write("\n".join(lines) + "\n")
