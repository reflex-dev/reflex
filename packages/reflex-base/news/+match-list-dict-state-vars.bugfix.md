Python's `match` statement now matches `[...]` and `{...}` patterns against list and dict state vars. Before, such a pattern never matched, so the handler silently fell through to `case _`.
