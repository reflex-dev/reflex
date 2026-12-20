---
tags: Platform
description: Attach images as visual context, add image assets to an app, or ask the agent to generate an original visual.
---

# Images

## Attach an Image as Context

Open **+** beside the prompt and choose **Upload**, drag an image into chat, or paste one from the clipboard. Describe the part of the image that matters and whether it is a visual reference, content to extract, or an existing asset to preserve.

The agent can interpret `.png`, `.jpg`, `.jpeg`, and `.webp` images as visual prompt context.

````md guide-frame
![A screenshot attached to a prompt about a project access form.](/docs/platform-guides/attach-image.png)

Check the attachment thumbnail before sending your prompt.
````

By default, you can attach up to **5 images per message**, each up to **3.75 MB**. Images count toward the [20-attachment limit](/docs/ai/files/). Compress or resize larger reference images before attaching them. Other image formats can be added to the app as files, but they are not interpreted as visual prompt context.

See [Images and Attachments](/docs/ai/features/image-as-prompt/) for prompting guidance.

## Add an Image to the App

Attach the original file and tell the agent where to display it.

```text prompt
Save the attached logo as an app asset. Put it in the top-left corner of the header. Preserve its colors and aspect ratio, including on mobile.
```

Verify the result in **Preview**, including its crop, aspect ratio, loading behavior, and mobile layout.

## Generate an Image

Ask the agent to create an original image without leaving Reflex. Describe the intended size, composition, style, colors, and any space required for overlaid text. Generated images appear alongside the conversation and app changes.

See [Agent Tools](/docs/ai/features/agent-tools/) for examples and review guidance.
