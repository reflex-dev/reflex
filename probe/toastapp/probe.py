import logging; logging.disable(logging.WARNING)
import sys; sys.path.insert(0, ".")
import reflex as rx
import notices
from notices import SAVED, BY_KIND, warn, Notifier
from reflex.compiler.compiler import _references_toast

notifier = Notifier()

def h_const(self):
    return SAVED
def h_const_attr(self):
    return notices.SAVED
def h_dict(self, kind):
    return BY_KIND[kind]("done")
def h_partial(self):
    return warn("careful")
def h_instance_attr(self):
    return notifier.send("hello")
def h_direct(self):
    return rx.toast("hi")
def h_alias(self):
    t = rx
    return getattr(t, "to" + "ast")("x")

for fn in (h_direct, h_const, h_const_attr, h_dict, h_partial, h_instance_attr, h_alias):
    print(f"{fn.__name__:18s} toaster bundled: {_references_toast([fn])}")
