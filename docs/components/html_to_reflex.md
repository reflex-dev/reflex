# Convert HTML to Reflex

Turn a section of HTML and CSS into a reusable Python component. Start with one element you can check in isolation, such as a navigation bar.

## How to use Reflex Build

1. [Start a new thread](https://build.reflex.dev/builder).
2. Paste the HTML and the CSS rules that apply to it. Describe any behavior that depends on JavaScript.
3. Ask for a Python function that returns Reflex components. Include the expected behavior on narrow screens.
4. Copy the function and its imports into your app. Render it on a page and compare it with the original at both phone and desktop widths.

````md guide-callout tip
### Check the interactions

Try each link, button, and form field. Connect actions that need Python state to your own event handlers.
````

## Convert Figma file to Reflex

See the [Figma walkthrough](https://www.notion.so/reflex-dev/Convert-HTML-to-Reflex-fe22d0641dcd4d5c91c8404ca41c7e77) for instructions on converting a design into Reflex code.
