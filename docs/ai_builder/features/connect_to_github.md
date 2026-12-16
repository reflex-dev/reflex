---
tags: DevTools
description: Connect an app to a GitHub repository and check whether saving a thread opens a pull request or pushes to a branch.
---

# Connecting to GitHub

## Connect an app's main version

Connect a repository to keep an app's main version in sync with a branch. You need permission to edit the app and push project code. The connection applies to every thread on that app.

1. Under **Apps**, open the app and choose **Settings**.
2. Find **Git repository** and select **Connect GitHub** if prompted.
3. Choose a repository. Under **Branch main follows**, select the destination branch.
4. Check the repository and branch before selecting **Connect**. Connecting can push the app's main version to that branch.

````md guide-frame 960
![Git repository in app settings, with Connect GitHub and the URL and token option.](/docs/platform-guides/settings.png)

Use Connect GitHub or enter a repository URL and token.
````

To authenticate with a token, choose **Use a URL and token instead**. Supply the repository's HTTPS URL, a token with repository write access, and the branch. Enter a username if the server requires it. A branch that does not exist is created from the app's main version. For GitHub, grant **Contents** read/write access to the selected repository. To save threads through pull requests, also grant **Pull requests** read/write access.

After connecting, verify the repository name and branch. Check **Saving a thread** to see how your changes will reach the repository. GitHub, GitLab, Forgejo, and Gitea can open pull or merge requests when the credential allows it and the repository accepts merge commits. Other configurations, including Bitbucket, Azure DevOps, and plain Git, push directly to the selected branch. If a pull request is opened, follow it from the thread and finish the review in the repository. Use **Replace token** to rotate a credential for the same repository while retaining the thread's save history.

You can also open **Git** in the thread's **Files** view, choose the repository and branch, and select **Connect with GitHub App**. This connects the app the thread started with. Save changes to main to send them to the repository. If Reflex flags an older connection that no longer syncs, check the destination before replacing it.

To start a thread by cloning existing code, see [Project Repositories](/docs/ai/features/connect-to-git-providers/).

## Sync from the editor

For a thread that edits main directly, the editor may offer separate push and pull controls. To create a repository there, select **Connect to GitHub**, authorize the GitHub App, enter a **Project name**, review the visibility and branch, and select **Create GitHub repository**. The following sections describe that editor connection.

To check the connection, compare the branch shown in the editor with the one you expect on GitHub. After your next push, open that branch on GitHub and confirm the latest commit contains the files you changed.

## How the Connection Works

Reflex connects to GitHub through the `reflex-build` GitHub App using OAuth. The first time you connect, GitHub prompts you to install the app and authorize access. It then links your GitHub account to Reflex, which stores an encrypted access token and uses it to create repositories and push commits for you.

Pushes, pulls, and reverts use short-lived GitHub App installation tokens that Reflex requests as needed. Your personal OAuth token identifies you and refreshes access. Both are encrypted at rest.

## Team and Multi-User Access

**Each editor user authorizes their own GitHub account.** This authorization is separate from the app-wide repository setting described above. If one teammate connects GitHub, another teammate who wants to push or pull has to run the same connect flow and authorize the `reflex-build` app with their own account.

Commits are attributed to the GitHub user who made them, and each person's access to a repository follows their own GitHub permissions.

The GitHub App installation is separate from per-user authorization. An organization owner can install the `reflex-build` app once and choose which repositories it may access, which controls what is reachable from Reflex. Each user still authorizes the app once to link their own account before they can push or pull.

## Where Repositories Are Created

When you select **Create GitHub repository** in the editor, the GitHub App installation determines where the new repository is created.

- If the `reflex-build` app is installed on a **GitHub organization**, the repository is created inside that organization.
- Otherwise, the repository is created under your **personal GitHub account**.

Check the repository visibility before creating it. Your plan determines whether private repositories are available.

## Pushing and Pulling Changes

The editor's GitHub menu offers three actions.

- **Push current changes** commits your edits and pushes them to GitHub.
- **Pull latest changes** fetches commits from GitHub and updates the files in the editor.
- **Switch branch** checks out another branch and syncs its files into the editor.

You can also clone the repository, edit it locally, and push your changes back.

Before switching branches or pulling remote work:

1. Finish or review the active generation.
2. Save any manual edits.
3. Check the current branch and pending changes in the Git controls.
4. Pull the latest remote changes before starting another overlapping task.

If a teammate is changing the same app, coordinate the affected work and avoid overlapping generations. See [Generation Controls & Collaboration](/docs/ai/features/generation-controls/).

## GitHub Commit History

Use commit history to review changes and return the app to an earlier version when needed. Check the affected files before reverting so you do not discard newer work that should be preserved.

## Other Git Providers

To connect a repository hosted somewhere other than GitHub, such as GitLab, Bitbucket, or a self-hosted Git server, use the generic Git connection instead. See [Connecting to Git Providers](/docs/ai/features/connect-to-git-providers/) for details.

## Requirements

Git integration is available on plans that include the Git connection feature. If your plan does not include it, connecting will prompt you to upgrade.
