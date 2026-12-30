Added `reflex.utils.prerequisites.get_shared_redis()`, which returns the running event loop's Redis client, built on first use and then shared by every caller on that loop. `get_redis()` still builds a new client with its own connection pool on every call. Don't close the shared client yourself: the app closes it on shutdown, after its lifespan tasks, and `close_shared_redis()` closes it earlier, for example at the end of a worker's own loop.

```python
from reflex.utils.prerequisites import get_shared_redis


async def save_greeting():
    if (redis := get_shared_redis()) is not None:
        await redis.set("my-app:greeting", "hello", ex=60)
```
