---
tags: AI
description: Use Perplexity to answer questions with sources from the web.
---

# Perplexity

Use Perplexity to answer questions with sources from the web.

## Connect Perplexity

1. Create a key in your [Perplexity project](https://console.perplexity.ai/project/keys). Copy it before leaving the page. Perplexity shows the full key only once.
2. In your project, open **Data & integrations → Explore → Perplexity**.
3. Enter the credential in **API key**. Select **Connect**.
4. Open **Your integrations** to find the saved connection. Enable it in the app that will use it.

## Check the connection

Ask the agent in the app’s thread to try a small example. Keep the credential out of the prompt.

```text prompt copy-only
Add a search box that asks Perplexity a question and displays the answer with clickable sources returned by the API.
```

In **Preview**, ask “Where does Python publish its release notes?” Open the returned links and confirm they support the answer. If links are missing, check whether the app renders the citations in the response.
