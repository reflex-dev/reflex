---
tags: AI
description: Connect your apps to Anthropic's Claude models for advanced AI capabilities.
---
# Anthropic Integration

The **Anthropic Integration** allows your app to use [Anthropic’s Claude models](https://claude.com/product/overview) for tasks such as text generation, summarization, reasoning, and other advanced AI capabilities. Once connected, you can call Claude directly from your workflows, UI actions, or automated triggers.


## Step 1: Obtain an Anthropic API Key

1. Go to the [Claude Console](https://platform.claude.com/) and log in or create an account.
2. Open the [API keys](https://platform.claude.com/settings/keys) page.
3. Click **Create key**, give it a descriptive name (e.g., “AI Builder”), and select an expiration.
4. Copy the generated key.

   * **Example:** `sk-ant-api03-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx`


## Step 2: Connect the integration to your project

1. In your project, open **Data & integrations → Explore** and select the **Anthropic** card.
2. Paste your API key into **ANTHROPIC_API_KEY**.
3. Select **Connect** to save the connection. Enable the saved connection in the app that will use it.

Leave **ANTHROPIC_BASE_URL** at its default (`https://api.anthropic.com`) unless you send requests through a proxy or gateway.

Once connected, your app can use Claude for AI-powered features across workflows and components.


## Step 3: Notes

* **Keep your key secure:** Do not hardcode your Anthropic API key in public code repositories.
* **Use environment-specific keys:** Separate dev, staging, and production keys help manage access and security.
* **Secure API access:** The key allows your app to interact with Anthropic endpoints securely and efficiently.


