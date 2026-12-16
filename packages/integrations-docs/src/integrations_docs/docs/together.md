---
tags: AI
description: Run an open model hosted on Together from a Reflex app.
---

# Together

Run an open model hosted on Together from a Reflex app.

## Connect Together

1. Create an API key in the Together account settings for the project you plan to use.
2. In your project, open **Data & integrations → Explore → Together**.
3. Enter the credential in **API key**. Select **Connect**.
4. Open **Your integrations** to find the saved connection. Enable it in the app that will use it.

## Check the connection

Ask the agent in the app’s thread to try a small example. Keep the credential out of the prompt.

```text prompt copy-only
Use a model available to my Together account to turn a product description into three bullet points. Show the model ID with the result.
```

Try a short product description in **Preview**. If Together rejects the model, compare its exact ID with the models available to your account.
