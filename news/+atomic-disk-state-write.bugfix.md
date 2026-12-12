Persist `StateManagerDisk` `.pkl` files atomically via a sibling temporary file and `os.replace()` so interrupted writes cannot corrupt or wipe committed state.
