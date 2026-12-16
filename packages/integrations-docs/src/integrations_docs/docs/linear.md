---
tags: DevTools
description: Read Linear issues and track their status in a project dashboard.
---

# Linear

Read Linear issues and track their status in a project dashboard.

## Connect Linear

1. Open [Linear](https://linear.app/) and go to **Settings → Account → Security & access**. Create a personal API key with read access to the teams you need.
2. In your project, open **Data & integrations → Explore → Linear**. If the form offers two methods, choose **Paste an API key**.
3. Enter the credential in **API key**. Select **Connect**.
4. Open **Your integrations** to find the saved connection.

## Check the connection

Open **Threads** in the same project and ask the agent to use the saved connection. Keep the credential out of the prompt.

```text prompt
Show open issues for one Linear team with the identifier, title, assignee, and state. Keep the list read-only.
```

Compare an issue in the reply with the same identifier in Linear. If one team is missing, check the key owner’s membership and the teams allowed by the key.
