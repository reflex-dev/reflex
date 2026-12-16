---
tags: DevTools
description: Check repository data, issues, and pull requests in a thread or an app.
---

# GitHub

Check repository data, issues, and pull requests in a thread or an app. To store the app’s own source code in GitHub, see [Connect to GitHub](/docs/ai/features/connect-to-github/).

## Connect GitHub

1. Create a [fine-grained personal access token](https://github.com/settings/personal-access-tokens). Select the resource owner and repositories. For the example below, give **Pull requests** read access. Use a [classic token](https://github.com/settings/tokens) only if the operation requires it.
2. In your project, open **Data & integrations → Explore → GitHub**.
3. Enter the credential in **Token**. Select **Connect**.
4. Open **Your integrations** to find the saved connection.

## Check the connection

Open **Threads** in the same project and ask the agent to use the saved connection. Keep the credential out of the prompt.

```text prompt
List open pull requests for one of the selected repositories. Show the title, author, and a link to each one. Leave the repository unchanged.
```

Compare the list in the reply with the repository’s open pull requests. If a private repository is missing, check the selected resource owner, repository access, and any organization approval required for the token.
