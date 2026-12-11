`TokenManager.link_token_to_sid` now receives a `page` keyword argument, the page load the socket connects from. A custom `TokenManager` subclass that overrides it must accept `page`, or connects fail with a `TypeError`:

```python
async def link_token_to_sid(self, token, sid, *, page="", token_factory=...):
```
