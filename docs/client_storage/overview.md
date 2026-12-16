```python exec
import reflex as rx
```

# Client-storage

Keep a preference such as a display name in the browser by assigning a storage type as the default for a `str` state field.

| Storage type | When to use it |
| --- | --- |
| `rx.LocalStorage` | Keep a preference across visits to the same origin. |
| `rx.SessionStorage` | Retain a value across reloads in the current tab. |
| `rx.Cookie` | Send a value with matching HTTP requests. |

To override the storage key, pass `name="my_custom_name"`. See [Browser Storage](/docs/api-reference/browser-storage/) for the available options.

````md guide-callout tip
### Check what persists

Enter values below and reload the page. Open the storage panel in your browser’s developer tools to compare the cookie names and the local storage key.
````

```python demo exec
class ClientStorageState(rx.State):
    my_cookie: str = rx.Cookie("")
    my_local_storage: str = rx.LocalStorage("")
    custom_cookie: str = rx.Cookie(name="CustomNamedCookie", max_age=3600)

    @rx.event
    def set_my_cookie(self, value: str):
        self.my_cookie = value

    @rx.event
    def set_my_local_storage(self, value: str):
        self.my_local_storage = value

    @rx.event
    def set_custom_cookie(self, value: str):
        self.custom_cookie = value


def client_storage_example():
    return rx.vstack(
        rx.hstack(
            rx.text("my_cookie"),
            rx.input(
                value=ClientStorageState.my_cookie,
                on_change=ClientStorageState.set_my_cookie,
            ),
        ),
        rx.hstack(
            rx.text("my_local_storage"),
            rx.input(
                value=ClientStorageState.my_local_storage,
                on_change=ClientStorageState.set_my_local_storage,
            ),
        ),
        rx.hstack(
            rx.text("custom_cookie"),
            rx.input(
                value=ClientStorageState.custom_cookie,
                on_change=ClientStorageState.set_custom_cookie,
            ),
        ),
    )
```
