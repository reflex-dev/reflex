# reflex-components-ui-sdk

Experimental. The primitives of [UI SDK](https://ui-sdk.dev) (`@ui-sdk/core`
and `@ui-sdk/react`) in Reflex: its components, and primitives defined in
Python, styled with `rx.ui`.

```
pip install 'reflex[ui-sdk]'
```

```python
# rxconfig.py
config = rx.Config(
    app_name="shop",
    plugins=[rx.plugins.UIPlugin(), UISDKPlugin()],
)
```

An app installs and bundles UI SDK only for the parts its pages render.
