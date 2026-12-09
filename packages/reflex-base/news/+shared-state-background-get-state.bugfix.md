Entering `async with self` in a background task no longer overwrites the private copy of a shared state the client linked after the task got it, which left the state read-only after `_unlink()`.
