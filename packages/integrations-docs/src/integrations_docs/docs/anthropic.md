---
tags: AI
description: Use Claude to turn a support ticket into a summary and a suggested next step.
---

# Anthropic

Use Claude to turn a support ticket into a summary and a suggested next step.

## Connect Anthropic

1. Create a key in the [Claude Console](https://platform.claude.com/settings/keys) for the workspace that should pay for requests.
2. In your project, open **Data & integrations → Explore → Anthropic**.
3. Enter the credential in **API key**. Leave **Base URL** unchanged unless your organization routes requests through a gateway. Select **Connect**.
4. Open **Your integrations** to find the saved connection. Enable it in the app that will use it.

## Check the connection

Ask the agent in the app’s thread to try a small example. Keep the credential out of the prompt.

```text prompt copy-only
Add a ticket summary button that calls Claude on the server. Return a one-sentence summary and one follow-up question.
```

In **Preview**, enter “The export hangs at 90% on my laptop.” Check that the summary keeps the percentage and asks for a missing detail.

If the error mentions model access, choose a model available to the workspace that owns the key. If Claude declines the request, rephrase it to clarify the task.
