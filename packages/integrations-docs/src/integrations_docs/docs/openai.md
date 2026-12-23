---
tags: AI
description: Use an OpenAI model in your app to classify messages or draft replies.
---

# OpenAI

Use an OpenAI model in your app to classify messages or draft replies. The app makes requests using the OpenAI project that owns the key.

## Connect OpenAI

1. In [OpenAI API keys](https://platform.openai.com/api-keys), select the project and create a secret key. Copy it before closing the dialog.
2. In your project, open **Data & integrations → Explore → OpenAI**. If the form offers two methods, choose **Paste an API key**.
3. Enter the credential in **API key**. Leave **Base URL** unchanged unless your organization routes requests through a gateway. Select **Connect**.
4. Open **Your integrations** to find the saved connection. Enable it in the app that will use it.

## Check the connection

Ask the agent in the app’s thread to try a small example. Keep the credential out of the prompt.

```text prompt copy-only
Add a text box and a Classify button. Use OpenAI on the server to return exactly one label per message, either billing, delivery, or other.
```

In **Preview**, try “My invoice has the wrong tax rate.” Look for **billing**. If the request fails, check the project’s model access and usage limits.
