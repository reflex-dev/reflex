"""Does a thread started below threading.Thread (_thread.start_new_thread / start_joinable_thread) inherit contextvars?"""
import _thread
import contextvars
import sys
import threading
import time

V = contextvars.ContextVar("v", default=None)
V.set("parent-value")
out = {}
_thread.start_new_thread(lambda: out.__setitem__("start_new_thread", V.get()), ())
if hasattr(_thread, "start_joinable_thread"):
    _thread.start_joinable_thread(lambda: out.__setitem__("start_joinable_thread", V.get()))
t = threading.Thread(target=lambda: out.__setitem__("threading.Thread", V.get())); t.start(); t.join()
time.sleep(0.3)
print(sys.version.split()[0], "flag", getattr(sys.flags, "thread_inherit_context", None), out)
