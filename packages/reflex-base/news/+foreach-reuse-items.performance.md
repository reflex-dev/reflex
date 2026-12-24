`rx.foreach` renders only the items that changed, so updating one row of a long list no longer renders every row. Give items a stable `key` to get the same after insertions and removals.
