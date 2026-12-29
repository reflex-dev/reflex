```python exec
import reflex as rx
```

# Page Load Events

You can also specify a function to run when the page loads. This can be useful for fetching data once vs on every render or state change.
In this example, we fetch data when the page loads:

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

Another example would be checking if the user is authenticated when the page loads. If the user is not authenticated, we redirect them to the login page. If they are authenticated, we don't do anything, letting them access the page. This `on_load` event would be placed on every page that requires authentication to access.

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

## Checking Whether the Page Load Is Still Running

`is_hydrated` turns true once the page's regular `on_load` handlers ran, while
background `on_load` handlers and the events `on_load` handlers return or yield
can still be running. An event that arrives meanwhile, such as the first tick of
a timer or an event a component sends when it mounts, would act on state the page
load has yet to set up. `self.page_load_running()` tells it so:

```python
class ListState(rx.State):
    rows: list[str] = []

    @rx.event(background=True)
    async def load_rows(self):
        # Applies the filters in the URL, then queries the rows.
        ...

    @rx.event
    def refresh(self):
        if self.page_load_running():
            # The page load queries the rows itself.
            return None
        return ListState.load_rows


@rx.page(on_load=ListState.load_rows)
def index():
    # Calls on_change when it mounts and then every 10 seconds.
    return rx.moment(interval=10_000, on_change=ListState.refresh)
```

The page load runs from a (re)connect's hydration, or from a navigation, until
the last event of its `on_load` chain is done, and ends early when it is
cancelled as described above. A background `on_load` handler that keeps running,
for example one that polls until the user leaves the page, keeps the page load
running as long as the handler does.

An event of the page load itself, an `on_load` handler or an event one returns
or yields, gets `False`, also inside an `app.modify_state` block it opens: a
handler that the page load and a timer both run never skips its own work.

Page loads are tracked by the backend instance that runs them. The events a
client sends, and the events they chain, run on the instance the client is
connected to; an event enqueued for the client on another instance, and code
outside an event, get `False`.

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
