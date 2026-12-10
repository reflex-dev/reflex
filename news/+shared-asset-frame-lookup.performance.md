`rx.asset(shared=True)` finds its calling module without `inspect.stack()`, which read the source of every frame on the stack on each call.
