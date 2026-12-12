# reflex-ui

The javascript `rx.ui` components are compiled against. `rx.plugins.UIPlugin`
copies this directory into an app's `.web/reflex-ui/` from the
`reflex-components-ui` package on every compile, so an edit made here in an app
is overwritten.

- `base.css` is imported first by the app's stylesheet: it orders the cascade
  layers, switches the color scheme, and holds the selection color of a theme
  and the font faces the typography tokens name.
- `class-name.js` joins the class names of compiled styles where StyleX
  cannot fold them into a string: on an element that carries a theme.
- `scoped-id.js` gives an rx.ui component the ids, names and values it needs
  one of for each time it is rendered (the id of a field's control and the
  label that points at it, the name of a group's radio buttons, the value of
  an accordion item, the ids of a theme panel), from React's `useId`, through
  a context: each instance a page renders, each row of a list included, has
  its own. It sets those props and does nothing else; it is the one module
  here that renders an element.
- `colors/`, `tokens/` and `themes/` are the design tokens and the themes, as
  StyleX modules: a module adds its CSS when a page imports it.
- `behaviors/theme-panel.js` is the script of the theme panel: it swaps the
  classes of an option on the theme element around the panel. What a
  component does in the browser is UI SDK's, which a page imports with the
  component.
- `vite-plugin-stylex.js` is the plugin `vite.config.js` loads to compile the
  styles.

The source, its tests and its rules live in
[`packages/reflex-components-ui/js`](https://github.com/reflex-dev/reflex/tree/main/packages/reflex-components-ui/js).
