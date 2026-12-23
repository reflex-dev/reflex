---
tags: AI
description: Use Gemini to extract structured details from text or an image in your app.
---

# Gemini

Use Gemini to extract structured details from text or an image in your app.

## Connect Gemini

1. Create an API key for your project in [Google AI Studio](https://aistudio.google.com/apikey).
2. In your project, open **Data & integrations → Explore → Gemini**.
3. Enter the credential in **Google API key**. Leave **Base URL** unchanged unless your organization routes requests through a gateway. Select **Connect**.
4. Open **Your integrations** to find the saved connection. Enable it in the app that will use it.

## Check the connection

Ask the agent in the app’s thread to try a small example. Keep the credential out of the prompt.

```text prompt copy-only
Use Gemini to read a sample packing slip and list its order number, item names, and quantities. Mark missing values as unknown.
```

Try a slip with two lines in **Preview**. Compare both quantities with the original. If text works and images fail, check that the selected model accepts images.
