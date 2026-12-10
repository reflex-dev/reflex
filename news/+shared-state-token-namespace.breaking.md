`rx.SharedState` now stores linked states apart from client states, so `_link_to` never reaches a client's own state and a client can no longer open a shared state by connecting with its token. Link tokens may now contain underscores, and a token longer than 256 characters is stored under its first 256 characters and a hash. To change a shared state from server code, use `MySharedState.shared_state_token(token)` instead of `rx.BaseStateToken(ident=token, cls=MySharedState)`:

```python
async with app.modify_state(
    MySharedState.shared_state_token(room), session_token=SessionToken.SYSTEM
) as root_state:
    ...
```

Shared states saved by earlier versions are not carried over.
