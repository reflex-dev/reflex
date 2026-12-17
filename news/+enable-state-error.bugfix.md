The compile error for a state read in an app created with `rx.App(enable_state=False)` now says to remove `enable_state=False`, instead of asking for an `rx.State` subclass the app already defines.
