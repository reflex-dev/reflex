"""Item 1: values of every type through addEvents result streams."""

import sys

from qa_lib import Session, dump

url = sys.argv[1]
s = Session(url)
s.open("/")
out = {}
for kind in ["none", "true", "false", "zero", "int", "bigint", "float", "nan", "inf", "str", "empty_str", "list", "dict",
             "intkeys", "nested", "dataclass", "pydantic", "datetime", "date", "tuple", "set", "bytes", "decimal", "enum",
             "object", "empty_list", "empty_dict", "big", "huge"]:
    out[f"ret:{kind}"] = s.s("ret", {"kind": kind}, timeout_ms=20000)
for kind in ["empty_list", "none", "object"]:
    out[f"yield:{kind}"] = s.s("yield_kind", {"kind": kind})
for h in ["gen_values", "agen_values", "mixed_list", "mixed_return_list", "value_then_event", "events_list", "frontend_event",
          "unawaited", "unawaited_yield", "raises", "yield_then_raise", "bg_values", "bg_return", "bg_raise", "chain", "noop"]:
    out[h] = s.s(h, {})
out["nonexistent_handler"] = s.stream("nope.nothing", {}, timeout_ms=5000)
out["unhandled"] = s.unhandled()
dump(out)
print("CONSOLE:")
for c in s.console:
    print(" ", c)
print("FAILED:", s.failed)
s.close()
