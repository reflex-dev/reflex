Fix directory cleanup leaving `.web` subdirectories unreadable (`0200`) when file removal fails, preventing `PermissionError` on subsequent `reflex init` and `reflex run` commands.
