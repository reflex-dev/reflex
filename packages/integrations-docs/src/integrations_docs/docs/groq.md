---
tags: AI
description: Use a language model hosted by Groq to extract fields from a message.
---

# Groq

Use a language model hosted by Groq to extract fields from a message.

## Connect Groq

1. Create an API key in the [Groq Console](https://console.groq.com/keys).
2. In your project, open **Data & integrations → Explore → Groq**.
3. Enter the credential in **API key**. Select **Connect**.
4. Open **Your integrations** to find the saved connection. Enable it in the app that will use it.

## Check the connection

Ask the agent in the app’s thread to try a small example. Keep the credential out of the prompt.

```text prompt copy-only
Add a form that uses Groq to extract an order number and a requested delivery date from a message. Leave missing fields blank.
```

Try “Please move PO-104 to April 9, 2026” in **Preview**, then try the same request without the date. The second result should have an empty date. For a model error, check the exact model ID in Groq.
