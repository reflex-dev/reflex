Register a `.js`, `.ts`, `.jsx` or `.tsx` file with `rx.js.module` and call its exports from event triggers and handlers. The module is bundled with the app and its npm imports are installed. A name the module does not export as a function fails the compile, or, if first used inside an event handler, is reported in the browser; see [JavaScript Modules](https://reflex.dev/docs/api-reference/browser-javascript/#javascript-modules).

```python
import reflex as rx

party = rx.js.module("scripts/party.js")

rx.button("🎉", on_click=party.celebrate(200, "results"))
```
