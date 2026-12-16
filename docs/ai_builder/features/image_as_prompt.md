---
tags: Platform
description: Give the agent focused image, document, and data context with clear instructions about how to use each attachment.
---

# Images and Attachments

Attach screenshots, documents, or sample data when the agent needs visual or file-based context. Open **Threads** and select **+** (**Prompt options**) beside the prompt, then **Upload**. You can also drag a file into the chat or paste an image from the clipboard.

## Use an Image as a Reference

By default, a message can include up to **5 images**, each no larger than **3.75 MB**. Images count toward the **20 attachments** allowed per message. Crop screenshots to the relevant area and make sure the text is legible.

Tell the agent what to copy and what to ignore.

```text prompt
Use the attached screenshot as a reference for the role selector on the members page. Match its spacing and selected state. Keep the existing roles and permissions unchanged.
```

In **Preview**, open the selector, choose a role, and check that the selected state and available options still match the role list.

````md guide-frame 960
![A prompt asks the agent to use a screenshot as a reference for a role selector.](/docs/platform-guides/attach-image.png)

Name the part of the screenshot to use and the screen where it belongs.
````

## Attach Files

To reuse a file from your project, choose **Prompt options** → **Use project data** when starting a thread. Select the uploaded source and file. The app can read all files in that source, and **Preview** uses the latest version. For a one-off example, attach just the relevant sample to the prompt.

````md guide-frame 512
![Use project data lists deliveries.csv and explains access to the other files in the source.](/docs/platform-guides/picker.png)

Check which source contains the file. The app can read every file in that source.
````

Check the upload limits for your file type.

- [Files](/docs/ai/files/) for supported document and data formats.
- [Images](/docs/ai/images/) for supported image formats and app assets.

## Generate a New Image

If the app needs an original visual rather than a reference, ask the agent to generate one. Generated images appear alongside the conversation and app changes. See [Agent Tools](/docs/ai/features/agent-tools/).
