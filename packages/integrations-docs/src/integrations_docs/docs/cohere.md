---
tags: AI
description: Use Cohere to rank search results by how well they answer a question.
---

# Cohere

Use Cohere to rank search results by how well they answer a question.

## Connect Cohere

1. Generate an API key in the [Cohere dashboard](https://dashboard.cohere.com/api-keys).
2. In your project, open **Data & integrations → Explore → Cohere**.
3. Enter the credential in **API key**. Select **Connect**.
4. Open **Your integrations** to find the saved connection. Enable it in the app that will use it.

## Check the connection

Ask the agent in the app’s thread to try a small example. Keep the credential out of the prompt.

```text prompt copy-only
Use Cohere Rerank to order three sample help articles by relevance to a search. Show the titles and scores.
```

In **Preview**, include one article about resetting a password and two about billing. Search for “I forgot my password.” Check that the reset article appears first and that each score stays with the right title.
