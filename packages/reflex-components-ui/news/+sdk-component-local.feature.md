Wrap a UI SDK primitive of the app's own: `rx.ui.SDKComponent.local("js/knob.jsx")` links the module, with the scripts, styles and JSON beside it so its relative imports resolve, and names it as the component's `library`. A wrapper installs `@ui-sdk/react` at the version rx.ui pins, and its style table applies under every look. See [A Primitive of Your Own](/docs/rx-ui/wrapping-ui-sdk/#a-primitive-of-your-own).

```python
class Knob(rx.ui.SDKComponent):
    library = rx.ui.SDKComponent.local("js/knob.jsx")
    tag = "Knob"
```
