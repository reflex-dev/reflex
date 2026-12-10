`REFLEX_REDIS_MAX_CONNECTIONS` now defaults to 50 instead of an unbounded pool, which redis-py 8 caps at 100 and then raises.
