```python exec
import reflex as rx
```

# Pages

Pages map components to different URLs in your app. This section covers creating pages, handling URL arguments, accessing query parameters, managing page metadata, and handling page load events.

## Adding a Page

You can create a page by defining a function that returns a component.
By default, the function name will be used as the route, but you can also specify a route.

```python
def index():
    return rx.text("Root Page")


def about():
    return rx.text("About Page")


def custom():
    return rx.text("Custom Route")


app = rx.App()

app.add_page(index)
app.add_page(about)
app.add_page(custom, route="/custom-route")
```

In this example we create three pages:

- `index` - The root route, available at `/`
- `about` - available at `/about`
- `custom` - available at `/custom-route`

```md alert
# Index is a special exception where it is available at both `/` and `/index`. All other pages are only available at their specified route.
```

```md video https://youtube.com/embed/ITOZkzjtjUA?start=3853&end=4083
# Video: Pages and URL Routes
```

## Page Decorator

You can also use the `@rx.page` decorator to add a page.

```python
@rx.page(route="/", title="My Beautiful App")
def index():
    return rx.text("A Beautiful App")
```

This is equivalent to calling `app.add_page` with the same arguments.

```md alert warning
# Remember to import the modules defining your decorated pages.

This is necessary for the pages to be registered with the app.

You can directly import the module or import another module that imports the decorated pages.
```

## Declaring compile-time dependencies

With the experimental incremental compiler enabled (`REFLEX_COMPILE_CACHE=1`), Reflex can reuse a previously rendered page. During page evaluation, Reflex records ordinary Python file reads, `Path.exists()` checks, environment lookups through `os.getenv` and `os.environ`, and directory listings (including common glob operations). It checks file presence, environment values and directory fingerprints on each compile, even when the file watcher reports no changes. If only individual pages read a config field or a `REFLEX_*` environment variable, changing its value invalidates those pages. A change to `rxconfig.py` or a setting used by shared output triggers a full compile.

App-wide styles, the theme, document head and app wrappers can affect any page. Changing one invalidates the whole app, even if the value comes from a module that also defines a page. Reflex also checks installed package records, so replacing a wheel can invalidate the cache even if its version stays the same. For direct edits to source code outside the app, add the source directory to `REFLEX_HOT_RELOAD_INCLUDE_PATHS`.

`os.listdir` tracks the names in the order returned. `os.scandir` also tracks entry types. If a page stops a scan early, Reflex evaluates it again on the next compile. Declare a file glob when changes to the contents of unread files should also invalidate the page.

Use `@rx._x.compile_dependencies` on the page function when inputs may be hidden behind a cache, a worker thread or a native extension. Avoid mutating shared globals during page evaluation. An incremental build can skip the page that normally sets a value.

```python
import os
from pathlib import Path

import reflex as rx


@rx.page(route="/posts")
@rx._x.compile_dependencies(files=["posts/**/*.md"], env=["BLOG_LOCALE"])
def posts():
    titles = sorted(path.stem for path in Path("posts").glob("**/*.md"))
    return rx.vstack(
        rx.heading(os.getenv("BLOG_LOCALE", "en")),
        *[rx.text(title) for title in titles],
    )
```

- `files` accepts individual paths and glob patterns. Relative paths start at the project root. A new matching file, a removal, or a content change invalidates the page. Use a glob to track files in a directory.
- `env` lists environment variable names. Reflex compares a digest on each compile. Restart a running development server to pick up changes in its parent shell. Keep secrets out of rendered output.
- Use `@rx._x.compile_dependencies(volatile=True)` on a page function to re-evaluate only that page on every compile.
- Call `rx._x.mark_volatile()` in a shared helper when its output depends on the clock or an external service. Once the call runs, Reflex can recompile every page that imports the helper’s module, even pages that never call the helper. This covers helpers that cache a result and return it to later pages without running the call again.

Use these options for inputs read while building the frontend. Volatile pages still need a compile to update. These declarations do not trigger a compile on a timer or update the page on each visit.

## Navigating Between Pages

### Links

[Links](/docs/library/typography/link/) are accessible elements used primarily for navigation. Use the `href` prop to specify the location for the link to navigate to.

```python demo
rx.link("Reflex Home Page.", href="https://reflex.dev/")
```

```python test
def test_external_link_href(demo):
    expect(demo.get_by_role("link", name="Reflex Home Page.")).to_have_attribute(
        "href", "https://reflex.dev/"
    )
```

You can also provide local links to other pages in your project without writing the full url.

```python demo
rx.link("Example", href="/library/")
```

```python test
def test_internal_link_navigates(demo, page):
    demo.get_by_role("link", name="Example").click()
    expect(page).to_have_url(re.compile(r"/library/$"))
```

To open the link in a new tab, set the `is_external` prop to `True`.

```python demo
rx.link("Open in new tab", href="https://reflex.dev/", is_external=True)
```

```python test
def test_is_external_link_opens_new_tab(demo):
    link = demo.get_by_role("link", name="Open in new tab")
    expect(link).to_have_attribute("href", "https://reflex.dev/")
    expect(link).to_have_attribute("target", "_blank")
```

Check out the [link docs](/docs/library/typography/link/) to learn more.

```md video https://youtube.com/embed/ITOZkzjtjUA?start=4083&end=4423
# Video: Link-based Navigation
```

### Redirect

Redirect the user to a new path within the application using `rx.redirect()`.

- `path`: The destination path or URL to which the user should be redirected.
- `external`: If set to True, the redirection will open in a new tab. Defaults to `False`.

```python demo
rx.vstack(
    rx.button("open in tab", on_click=rx.redirect("/api-reference/special-events")),
    rx.button(
        "open in new tab",
        on_click=rx.redirect("https://github.com/reflex-dev/reflex/", is_external=True),
    ),
)
```

```python test
def test_redirect_buttons(demo, page):
    page.context.route("https://github.com/**", lambda route: route.fulfill(body=""))
    with page.expect_popup() as popup_info:
        demo.get_by_role("button", name="open in new tab").click()
    expect(popup_info.value).to_have_url("https://github.com/reflex-dev/reflex/")
    demo.get_by_role("button", name="open in tab").click()
    expect(page).to_have_url(re.compile(r"/api-reference/special-events/?$"))
```

Redirect can also be run from an event handler in State, meaning logic can be added behind it. It is necessary to `return` the `rx.redirect()`.

```python demo exec
class Redirect2ExampleState(rx.State):
    redirect_to_org: bool = False

    @rx.event
    def change_redirect(self):
        self.redirect_to_org = not self.redirect_to_org

    @rx.var
    def url(self) -> str:
        return (
            "https://github.com/reflex-dev/"
            if self.redirect_to_org
            else "https://github.com/reflex-dev/reflex/"
        )

    @rx.event
    def change_page(self):
        return rx.redirect(self.url, is_external=True)


def redirect_example():
    return rx.vstack(
        rx.text(f"{Redirect2ExampleState.url}"),
        rx.button(
            "Change redirect location", on_click=Redirect2ExampleState.change_redirect
        ),
        rx.button(
            "Redirect to new page in State", on_click=Redirect2ExampleState.change_page
        ),
    )
```

```python test
def test_redirect_from_state(demo, page):
    page.context.route("https://github.com/**", lambda route: route.fulfill(body=""))
    expect(demo.get_by_text("https://github.com/reflex-dev/reflex/")).to_be_visible()
    demo.get_by_role("button", name="Change redirect location").click()
    expect(
        demo.get_by_text("https://github.com/reflex-dev/", exact=True)
    ).to_be_visible()
    with page.expect_popup() as popup_info:
        demo.get_by_role("button", name="Redirect to new page in State").click()
    expect(popup_info.value).to_have_url("https://github.com/reflex-dev/")
```

```md video https://youtube.com/embed/ITOZkzjtjUA?start=4423&end=4903
# Video: Redirecting to a New Page
```

## Nested Routes

Pages can also have nested routes.

```python
def nested_page():
    return rx.text("Nested Page")


app = rx.App()
app.add_page(nested_page, route="/nested/page")
```

This component will be available at `/nested/page`.

## Page Metadata

You can add page metadata such as:

- The title to be shown in the browser tab
- The description as shown in search results
- The preview image to be shown when the page is shared on social media
- Any additional metadata

```python
@rx.page(
    title="My Beautiful App",
    description="A beautiful app built with Reflex",
    image="https://web.reflex-assets.dev/other/logo.jpg",
    meta=meta,
)
def index():
    return rx.text("A Beautiful App")


@rx.page(title="About Page")
def about():
    return rx.text("About Page")


meta = [
    {"name": "theme_color", "content": "#FFFFFF"},
    {"char_set": "UTF-8"},
    {"property": "og:url", "content": "url"},
]

app = rx.App()
```

## Getting the Current Page

You can access the current page from the `router` attribute in any state. See the [router docs](/docs/utility-methods/router-attributes/) for all available attributes.

```python
class State(rx.State):
    def some_method(self):
        current_page_route = self.router.route_id
        current_page_url = self.router.url.path
        # ... Your logic here ...
```

The `router.route_id` attribute allows you to obtain the route pattern matched for the current page,
for [dynamic pages](/docs/pages/dynamic-routing/) this will contain the slug rather than the actual value used to load the page.

To get the actual URL path displayed in the browser, use `router.url.path`. For
query parameters and the URL fragment, use `router.url.query_parameters` and
`router.url.fragment` respectively.

In the above example, `current_page_route` will contain the route pattern (e.g., `/posts/[id]`), while `current_page_url`
will contain the actual URL path (e.g., `/posts/123`).

To get the full URL (scheme, host, path, query and fragment), use `router.url` directly — it is a string subclass containing the complete URL.

Example:

```python
class State(rx.State):
    @rx.var
    def current_url(self) -> str:
        return self.router.url


def index():
    return rx.text(State.current_url)


app = rx.App()
app.add_page(index, route="/posts/[id]")
```

In this example, running on `localhost` should display `http://localhost:3000/posts/123/`
