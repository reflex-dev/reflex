---
meta_description: Use exported Figma frames as visual references in a thread or save shared styles as a project design system.
---

# Figma References

Use a frame exported from Figma as a visual reference in a thread. Exporting a frame as an image captures its appearance. Describe the interactions, responsive layout, and data separately.

## Use a frame in a thread

1. **Export each state**
   Save each frame as a PNG or JPEG. Include a separate image for any empty, loading, or error state you want to show.
2. **Describe what should change**
   [Attach the images](/docs/ai/images/) in a thread and explain how the app should behave.

```text prompt
Use the attached orders frame as a reference. Keep its table spacing and
status labels. On phones, stack the rows as cards. When I select an order,
open its details and show the promised and actual delivery dates.
```

Compare **Preview** with the original frame at the same width. Narrow the preview and check that you can open order details from a card.

````md guide-callout tip
### Reuse the styles across apps

Open **Design systems** in the project sidebar, select **Create design system**, then **Upload a brand file**. Upload a reference image and review the palette, typography, and written guidelines before saving.
````

## Choose your next step

- [How Threads Work](/docs/ai/overview/what-is-reflex-build/) — start a thread and work with the agent.
- [Design systems](/docs/ai/features/design-systems/) — configure the visual direction of an app.
- [Platform overview](/docs/platform/) — connect data, invite your team and publish an app.
