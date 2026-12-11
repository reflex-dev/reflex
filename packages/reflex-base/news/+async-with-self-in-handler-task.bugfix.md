A task started by a regular event handler can use `async with self` again while the handler holds the state lock, as on 0.11, instead of deadlocking when the handler awaits that task.
