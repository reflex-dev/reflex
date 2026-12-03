Keep Redis-backed state instances valid across locks in the same worker. Reacquiring the lock refreshes the loaded tree in place, including previously loaded siblings.
