```python exec
import reflex as rx
```

# Assets

Put files that ship with your app in `assets/` at the project root. For example, `assets/Reflex.svg` is available at `/Reflex.svg` when the app runs at the site root.

````md guide-callout note
### Assets are copied during the build process.

A production build won’t include files added later. Use the [upload directory](/docs/assets/upload-and-download-files/) for files your app receives at runtime.
````

## Referencing Assets

There are two ways to reference assets in your Reflex app:

### 1. Direct Path Reference

For an image at `assets/Reflex.svg`, start the URL with `/` so it works on nested pages such as `/about/team`.

```python demo
rx.image(src="/Reflex.svg", alt="Reflex logo", width="5em")
```

If your app sets `frontend_path` (for example, `frontend_path="/app"`), literal asset paths are not prefixed automatically. Use `rx.asset("Reflex.svg")` instead, or include the prefix yourself:

```python
rx.image(src=rx.asset("Reflex.svg"))
rx.image(src="/app/Reflex.svg")
```

### 2. Using rx.asset Function

The `rx.asset` function provides a more flexible way to reference assets in your app. It supports both local assets (in the app's `assets/` directory) and shared assets (placed next to your Python files).

`rx.asset` appends a short content hash query parameter to the generated URL. For example, `rx.asset("logo.svg")` returns a URL like `/logo.svg?v=a1b2c3d4`, so browsers fetch a new version only when the file content changes.

#### Local Assets

Local assets are stored in the app's `assets/` directory and are referenced using `rx.asset`:

```python demo
rx.image(src=rx.asset("Reflex.svg"), alt="Reflex logo", width="5em")
```

#### Shared Assets

Shared assets are placed next to your Python file and are linked to the app's external assets directory. This is useful for creating reusable components with their own assets:

```python box
# my_component.py
import reflex as rx


# my_script.js is located in the same directory as this Python file
def my_component():
    return rx.box(
        rx.script(src=rx.asset("my_script.js", shared=True)),
        "Component with custom script",
    )
```

You can also specify a subfolder for shared assets:

```python box
# my_component.py
import reflex as rx


# image.png is located in a subfolder next to this Python file
def my_component_with_image():
    return rx.image(
        src=rx.asset("image.png", shared=True, subfolder="images"),
        alt="Example image asset",
    )
```

```md alert
# Shared assets are linked to your app via symlinks.

When using `shared=True`, the asset is symlinked from its original location to your app's external assets directory. This allows you to keep assets alongside their related code.

Where a symlink cannot be created, such as on Windows without Developer Mode, the asset is copied from its original location straight into the app's build instead, and nothing is placed in `assets/external/` for it.
```

## Favicon

The favicon is the small icon that appears in the browser tab.

You can add a `favicon.ico` file to the `assets/` folder to change the favicon.
