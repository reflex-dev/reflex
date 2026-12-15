---
tags: AI
description: Connect to OpenAI's powerful language models for text generation, analysis, and more.
---
# OpenAI Integration

The **OpenAI Integration** allows your app to use OpenAI APIs for features such as text generation, embeddings, and other AI-powered functionality.

## Step 1: Obtain an OpenAI API Key

1. Go to the [OpenAI Platform](https://platform.openai.com/).
2. Open the [API keys](https://platform.openai.com/settings/organization/api-keys) page in your organization settings.
3. Click **Create new secret key**.
4. Copy the generated key.
   - Example: `sk-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx`


## Step 2: Connect the integration to your project

1. In your project, open **Data & integrations → Explore** and select the **OpenAI** card.
2. Paste your API key into **API key**.
3. Select **Connect** to save the connection. Enable the saved connection in the app that will use it.

If the card offers a **Connect account** tab, you can sign in with OpenAI there instead. To paste a key, choose **Paste an API key** first.

Leave **Base URL** at its default (`https://api.openai.com/v1`) unless you send requests through a proxy or gateway.

---

## Step 3: Notes

- Keep your OpenAI key secure; do **not** hardcode it in public code repositories.
- Use environment-specific secrets if you have separate development, staging, and production environments.
- The key allows your app to interact with OpenAI endpoints securely and efficiently.
