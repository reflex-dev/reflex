---
tags: AI
description: Run a model hosted on Replicate and show the result when the prediction finishes.
---

# Replicate

Run a model hosted on Replicate and show the result when the prediction finishes.

## Connect Replicate

1. Create a token under [Replicate API tokens](https://replicate.com/account/api-tokens).
2. In your project, open **Data & integrations → Explore → Replicate**.
3. Enter the credential in **API token**. Select **Connect**.
4. Open **Your integrations** to find the saved connection. Enable it in the app that will use it.

## Check the connection

Ask the agent in the app’s thread to try a small example. Keep the credential out of the prompt.

```text prompt copy-only
Add a form for one Replicate model. Show the prediction status while it runs, then display the output or the error.
```

In **Preview**, use a sample input from the model’s page. Compare the prediction ID and final status with Replicate. If validation fails, compare the field names and types with the model’s input schema.
