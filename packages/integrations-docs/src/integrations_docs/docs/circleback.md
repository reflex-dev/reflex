---
tags: Communication
description: Find meeting notes, transcripts, and action items in Circleback.
---

# Circleback

Find meeting notes, transcripts, and action items in Circleback. Anyone you share the connection with can read meetings the key owner owns or can access.

## Connect Circleback

1. In [Circleback settings](https://circleback.ai/settings?tab=api-access), open **API keys** and create a key using the account whose meetings you intend to share. Copy the key now. Circleback shows it only once.
2. In your project, open **Data & integrations → Explore → Circleback**.
3. Enter the credential in **API key**. Select **Connect**.
4. Open **Your integrations** to find the saved connection.

## Check the connection

Open **Threads** in the same project and ask the agent to use the saved connection. Keep the key out of prompts and client-side code.

```text prompt
List the three most recent Circleback meetings and show the action items for the most recent one.
```

Compare one meeting in the reply with its notes in Circleback. If it is missing, check whether the key owner can open that meeting. Cache repeated reads if the app reaches the account’s request limit.
