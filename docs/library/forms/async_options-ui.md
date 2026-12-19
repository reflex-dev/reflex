---
components: []
---
```python exec
import reflex as rx
```

# Async Options

`rx.ui.async_options` loads the options of a [combobox](/library/forms/combobox/), an [autocomplete](/library/forms/autocomplete/) or a [command list](/library/forms/command/) as the user types. Pass what it returns in place of the list's items, or as `options=` on the list's root. The list then gets its items and its status, filters nothing itself, and loads more as the text changes and when the user reaches the end of the list. The options come from one of two sources.

## From an API Route

Give it a URL that answers with JSON. UI SDK's `useAsyncOptions` loads it in the browser. It waits for typing to pause, cancels a request a newer one replaces, keeps the previous results while loading, and asks for the next page at the end of the list. A path is resolved against the backend, so it reaches an [API route](/api-routes/overview/) of the app. The request carries `query` and `page`, and a request to the app's own backend carries the browser's session, as the app's uploads do, so a route that checks the session serves it. A whole URL of another origin gets no credentials. The response is a list of options, or `{"items": [...], "hasMore": true}` for one page of several. An option is a string, or a dict with a `value` and a `label`.

```python
from fastapi import FastAPI

import reflex as rx

MOVIES = ["Alien", "Amelie", "Arrival", "Inception", "Interstellar", "Parasite"]

api = FastAPI()


@api.get("/api/movies")
def movies(query: str = "", page: int = 0):
    found = [title for title in MOVIES if query.lower() in title.lower()]
    return {
        "items": [
            {"value": title.lower(), "label": title}
            for title in found[page * 3 : page * 3 + 3]
        ],
        "hasMore": len(found) > page * 3 + 3,
    }


def index():
    return rx.ui.combobox(
        rx.ui.async_options("/api/movies", debounce=300, immediate=True),
        label="Movie",
    )


app = rx.App(api_transformer=api)
app.add_page(index)
```

| Argument | Does | Default |
| --- | --- | --- |
| `url` | The URL that answers with the options: a path of the backend, or a whole URL. | |
| `load` | In place of a URL, a JavaScript function of the text and `{signal, page}` that returns a Promise of the options. | |
| `debounce` | How long typing must pause, in milliseconds. | `200` |
| `query` | The text loaded first. Give the root the same `default_query`. | `""` |
| `immediate` | Whether the options load as soon as the page does. On a first visit that load can run before the session is set up, so a route that checks the session refuses it until the user types. | `False` |
| `min_length` | How many characters the text needs before anything loads. | `0` |

The options' `items` and `status` are Vars, and `set_query` and `load_more` are functions an event trigger takes. Use them on the list they load, which is the only element that holds them.

## From State

Give it the Var of the options in state and the event handler that loads them. The handler gets the text, debounced when you set `debounce`:

```python demo exec
class UICityState(rx.State):
    cities: list[str] = []

    @rx.event
    def search(self, query: str):
        self.cities = [
            city
            for city in ["Paris", "Prague", "Porto", "Berlin", "Bern", "Bergen"]
            if query and query.lower() in city.lower()
        ]


def ui_async_options_example():
    return rx.ui.combobox(
        rx.ui.async_options(
            items=UICityState.cities, on_query=UICityState.search, debounce=200
        ),
        label="City",
        placeholder="Type a city",
        max_width="300px",
    )
```

```python test
def test_ui_async_options_from_state(demo, page):
    field = demo.get_by_role("combobox", name="City")
    expect(field).to_have_attribute("placeholder", "Type a city")
    field.press_sequentially("ber")
    expect(page.get_by_role("option")).to_have_text(["Berlin", "Bern", "Bergen"])
    field.fill("")
    expect(page.get_by_role("option")).to_have_count(0)
    field.press_sequentially("por")
    expect(page.get_by_role("option")).to_have_text(["Porto"])
    page.get_by_role("option", name="Porto").click()
    expect(field).to_have_value("Porto")
```

| Argument | Does |
| --- | --- |
| `items` | The Var of the options. |
| `status` | The Var of the status: `"idle"`, `"loading"` or `"error"`, for the list's status and empty parts. |
| `on_query` | The event handler that loads the options for the text. With `debounce`, an event handler such as `State.search`. |
| `on_load_more` | The event handler that loads the next page. |
| `debounce` | How long typing must pause before `on_query` fires, in milliseconds. |
