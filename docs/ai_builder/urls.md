---
tags: Platform
description: Use a public URL as visual reference material or extract specific public content for a Reflex app.
---

# URLs

Paste a public URL into a thread when the agent needs a page as a visual reference or a source of content. State which result you want instead of sending the URL by itself.

## Use a page as a visual reference

Replace the URL with the public page you want to reference. Describe which details to reuse and which to keep.

```text prompt
Use https://example.com/pricing as a layout reference for the pricing page. Match its
section order and card hierarchy, but keep our current colors and copy.
```

The agent captures the public page and uses it as context. Review the result for copied trademarks, content, or assets before publishing.

## Extract public content

Replace the example URL with a product listing. Specify which fields to extract and how to present them.

```text prompt
Extract the product names, prices, and detail-page links from https://example.com/products.
Return a table and flag any item without a price.
```

````md guide-callout note
### Pages that require sign-in

The agent can only reach public pages. Your signed-in browser session stays private. For a private page, attach an approved screenshot or file and confirm that you have permission to reuse its contents.
````

## Related

- [Images and Attachments](/docs/ai/features/image-as-prompt/) — provide a screenshot when the page cannot be accessed directly.
- [Files](/docs/ai/files/) — attach approved source material directly to the prompt.
