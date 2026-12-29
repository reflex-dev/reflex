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

## Waiting for the Page Load in Browser Tests

The browser's load event fires before `on_load` runs, so a browser test that
waits for it can act on a page whose `on_load` handlers did not run yet, or
that one of them is about to redirect away from. Once they ran and set
`is_hydrated`, and React rendered the page with the result, the root element
names the route it loaded, as path and query below `frontend_path`. On a fresh
load that includes the page's own code, which can arrive after `on_load`
finished:

```html
<html data-reflex-loaded-route="/dashboard?tab=2">
```

The path is the one the browser shows: a host that redirects `/dashboard` to
`/dashboard/` makes it `/dashboard/`, which names the same page.

The attribute goes away as soon as the page leaves the route or starts
another page load. Background `on_load` handlers, and events an `on_load`
handler returns or yields, can still run after it appears: a redirect a test
should wait for belongs in a regular `on_load` handler. An app embedded in
another page leaves the host's root element alone.

With Playwright:

```python
await page.goto(f"{frontend_url}/dashboard?tab=2")
await page.wait_for_selector(
    'html[data-reflex-loaded-route="/dashboard?tab=2"]', state="attached"
)
```
