pyright now reports `rx.event(OtherState.handler, ...)` and `rx.event(...)(OtherState.handler)`, which raise `TypeError` when the class is created. Decorate the handler's function instead.
