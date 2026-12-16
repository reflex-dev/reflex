```python exec
import reflex as rx
```

# Dynamic Routes

Use one page function for many URLs. For example, `/post/[pid]` renders a post page for both `/post/5` and `/post/abc`.

## Regular Dynamic Routes

Wrap a segment name in square brackets. Reflex adds the name to the root state, so any state class can read it. In a component, use `rx.State.pid` to display the segment matched by `[pid]`.

```python
@rx.page(route="/post/[pid]")
def post():
    """A page that updates based on the route."""
    # Displays the dynamic part of the URL, the post ID
    return rx.heading(rx.State.pid, as_="h2")


app = rx.App()
```

````md guide-callout tip
### Check the route

Visit `/post/5` and look for **5** in the heading. Change the URL to `/post/xyz` and the heading should read **xyz**. The value is a string in both cases. The route requires a segment, so `/post/` needs a separate page.
````

### Adding Dynamic Routes

You can also register a page with `app.add_page`. If you use this approach, replace the decorated example above with the following code.

```python
def post():
    return rx.heading(rx.State.pid, as_="h2")


app = rx.App()
app.add_page(post, route="/post/[pid]")
```

## Catch-All Routes

Use `[[...splat]]` at the end of a route to match zero or more segments. Reflex exposes the remaining segments as a list in `rx.State.splat`.

```python
@rx.page(route="/users/[id]/posts/[[...splat]]")
def post():
    return rx.vstack(
        rx.heading("Posts for user ", rx.State.id),
        rx.foreach(rx.State.splat, lambda segment: rx.text(segment)),
    )


app = rx.App()
```

For `/users/2/posts/john/doe`, the heading reads **Posts for user 2** and the page lists **john** and **doe**. Visit `/users/2/posts` to see the heading alone.

### Routes Validation Table

| Route pattern | Example URL | Result |
| --- | --- | --- |
| `/users/posts` | `/users/posts` | Exact match |
| `/products/[category]` | `/products/electronics` | One segment |
| `/users/[username]/posts/[id]` | `/users/john/posts/5` | Two named segments |
| `/users/[[...splat]]` | `/users/john/doe` | Two segments in `splat` |
| `/products/[category]/[[...splat]]` | `/products/electronics` | Empty `splat` |
| `/products/[category]/[[...splat]]` | `/products/electronics/laptops` | One segment in `splat` |
| `/users/[[...splat]]/posts` | — | Invalid. The catch-all must come last. |
| `/products/[category]/[[...splat]]/[[...splat]]` | — | Invalid. Use a single catch-all. |
