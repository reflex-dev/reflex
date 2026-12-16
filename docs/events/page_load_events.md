```python exec
import reflex as rx
```

# Page Load Events

Set `on_load` on a page to run a handler when someone navigates to it. Use this to fetch the page’s data without repeating the request on every state update.

In this example, supply your own `fetch_data` function to load the records.

```python
class State(rx.State):
    data: Dict[str, Any]

    @rx.event
    def get_data(self):
        # Fetch data
        self.data = fetch_data()


@rx.page(on_load=State.get_data)
def index():
    return rx.text("A Beautiful App")
```

You can also redirect visitors to a login page. Apply the handler to each page that requires sign-in and check permissions separately wherever the backend reads or changes protected data.

```python
class State(rx.State):
    authenticated: bool

    @rx.event
    def check_auth(self):
        # Check if user is authenticated
        self.authenticated = check_auth()
        if not self.authenticated:
            return rx.redirect("/login")


@rx.page(on_load=State.check_auth)
def index():
    return rx.text("A Beautiful App")
```

## Cancellation

Unfinished `on_load` event chains are cancelled when the client disconnects,
navigates to another page or reconnects. This includes events returned or yielded
by the page-load handler. A reconnect starts the new page's load events again.
Independent background events started outside the page-load chain continue
running after a disconnect.

Use `try`/`finally` to release resources when an async handler is cancelled. Avoid
suppressing `asyncio.CancelledError`, which prevents the handler from stopping.

## Handling Loading and Errors

Avoid heavy synchronous work directly in an `on_load` handler — the page renders before the handler finishes, so a slow handler leaves the user staring at stale or empty data with no feedback. Instead:

- Use an async handler for network or database calls so the event loop is not blocked.
- Set a loading flag and `yield` to send it to the frontend immediately, then render a spinner or placeholder with `rx.cond`.
- Wrap the work in `try`/`except` so a failure surfaces as an error message instead of a page that never finishes loading.

```python
class DataState(rx.State):
    data: dict = {}
    loading: bool = False
    error: str = ""

    @rx.event
    async def load_initial_data(self):
        self.loading = True
        yield  # Send the loading state to the frontend immediately.
        try:
            self.data = await fetch_data()
        except Exception as e:
            self.error = str(e)
        finally:
            self.loading = False


@rx.page(on_load=DataState.load_initial_data)
def index():
    return rx.cond(
        DataState.loading,
        rx.spinner(),
        rx.cond(
            DataState.error != "",
            rx.text(f"Error: {DataState.error}"),
            rx.text(f"Data loaded: {DataState.data}"),
        ),
    )
```
