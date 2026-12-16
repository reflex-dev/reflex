---
tags: AI
description: Call a hosted Hugging Face model from your app using an access token.
---

# Hugging Face

Call a hosted Hugging Face model from your app using an access token.

## Connect Hugging Face

1. Create an [access token](https://huggingface.co/settings/tokens) with permission to call your chosen inference provider. Check that the account can access the model.
2. In your project, open **Data & integrations → Explore → Hugging Face**.
3. Enter the credential in **Huggingface API key**. Select **Connect**.
4. Open **Your integrations** to find the saved connection. Enable it in the app that will use it.

## Check the connection

Ask the agent in the app’s thread to try a small example. Keep the credential out of the prompt.

```text prompt
Use a text classification model available to my Hugging Face account. Show the model ID, label, and confidence for each sentence.
```

Compare a positive and a negative example in **Preview**. If the model exists but the request fails, check its access conditions and whether an inference provider serves it.
