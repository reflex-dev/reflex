```python exec
import reflex as rx
```

# Assets

Static files such as images and stylesheets can be placed in `assets/` folder of the project. These files can be referenced within your app.

```md alert
# Assets are copied during the build process.

Any files placed within the `assets/` folder at runtime will not be available to the app
when running in production mode. The `assets/` folder should only be used for static files.
```

## Referencing Assets

There are two ways to reference assets in your Reflex app:

### 1. Direct Path Reference

To reference an image in the `assets/` folder, pass the relative path as a prop.

For example, you can store your logo in your assets folder:

```bash
assets
└── Reflex.svg
```

Then you can display it using a `rx.image` component:

```python demo
rx.image(
    src="https://web.reflex-assets.dev/other/Reflex.svg", alt="Reflex logo", width="5em"
)
```

```python test
def test_remote_image(demo):
    logo = demo.get_by_role("img", name="Reflex logo")
    expect(logo).to_have_attribute(
        "src", "https://web.reflex-assets.dev/other/Reflex.svg"
    )
    expect(logo).to_have_css("width", "80px")
```

```md alert
# Always prefix the asset path with a forward slash `/` to reference the asset from the root of the project, or it may not display correctly on non-root pages.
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

```python test
def test_local_asset_image_loads(demo):
    logo = demo.get_by_role("img", name="Reflex logo")
    expect(logo).to_have_attribute("src", re.compile(r"^/docs/Reflex\.svg(\?v=\w+)?$"))
    expect(logo).to_have_js_property("complete", True)
    assert logo.evaluate("img => img.naturalWidth") > 0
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
