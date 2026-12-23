---
tags: DevTools
description: Connect a project repository from GitHub, GitLab, Bitbucket, Azure DevOps, or another Git server.
---

# Project Repositories

Connect a Git repository at the project level so Reflex can clone the code before the agent starts working. The Repositories page supports GitHub, GitLab, Bitbucket, Azure DevOps, self-hosted Git servers, and other HTTPS Git remotes.

To start a thread from an existing repository, you need its HTTPS URL and a personal access token. To connect an existing app’s main version to a remote branch or use the editor’s GitHub integration, see [Connecting to GitHub](/docs/ai/features/connect-to-github/).

## Before You Connect

````md guide-frame 960
![Repositories shows how to create a GitHub token and where to connect a repository.](/docs/platform-guides/repos.png)

Check the destination project before connecting a repository.
````

Create a credential supported by your Git provider and grant it only the repository access required by this connection. The Repositories page provides provider-specific instructions. For example, use a fine-grained GitHub token limited to the selected repository with **Contents: Read and write**.

Use the repository's HTTPS clone URL:

```text
https://gitlab.com/example/team-app.git
```

## Connect the Repository

1. Open the project switcher at the top of the sidebar, choose **Developer tools**, then select **Repositories**.
2. Select the provider tab and follow its token instructions. If a repository is already connected, open **How to** to see the provider tabs.
3. Select **Connect repository**.
4. Enter the repository URL and personal access token.
5. Submit the form and check for **Repository connected**.

Open **Threads**, select **+** beside the prompt, then choose **Connect to Git**. Pick the configured repository and branch. Reflex clones that branch before the agent starts, so the first prompt can work from the existing files.

To remove a connection, open the repository’s menu and select **Disconnect**. Review the affected apps before confirming. Disconnecting removes the saved credentials for everyone in the project and leaves the remote repository intact.

## Security

- Prefer a dedicated, least-privilege credential over a broad account token.
- Restrict the token to the required repository and permissions.
- Rotate or revoke the token when access changes.
- Do not paste the token into a prompt or commit it to the repository.

Repository connections are controlled by project permissions. If **Connect repository** is unavailable, ask a project admin to check your role and plan.
