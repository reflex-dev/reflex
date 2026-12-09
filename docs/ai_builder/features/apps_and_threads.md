---
tags: AI Builder
description: Work on an app in a thread, arrange workspace tabs, review changes, and save a version for publishing.
---

# Apps and Threads

An app has a main version. A thread gives you a conversation and a working copy where you can try a change. For example, two teammates can start threads on the same app to work on a search filter and a new report. Each can preview and test their work before saving it to main.

## Open the right workspace

- For a new app, open **Build**, describe it, and send the prompt.
- To continue work in progress, reopen the conversation from the recent threads on **Build**.
- To start from an existing app's main version, open it under **Apps** and select **New thread**. Use the app's thread list to find previous work by name or creator.

Use **+** (**Open a view**) in the workspace to open **Preview**, **Files**, **Terminal**, **Tests**, or another available view. In a thread working on several apps, choose the app first. A workflow has its own preview, runs, and triggers. A stopped app offers **Ask agent to reopen**.

To inspect files beside the running app, open both views. In **Tab options**, choose **Split to the right** or **Split below**. With two panes open, you can move a tab to the other pane, stack the panes, or place them side by side. Closing a tab closes that view. Reopen it from **+**.

## Work across apps in one thread

If a change spans apps, name each one in the prompt. For example, ask the agent to add a status field to the intake app and display it in the reporting app. Where multi-app work is available, the agent can open another app you have access to or create a new one for the thread. Each app has its own branch and sandbox. Its files, preview, and pending changes belong to that app.

Choose each app in **Open a view** to check its result. If an app has stopped, ask the agent to reopen it. Review and save each app that should receive the change, then publish the apps you want to update.

## Review and save

1. Test the change in **Preview**. Open **Files** for a source diff, or **Terminal** for the sandbox's terminal and debug output.
2. Open **Save** in the thread, or open the change count beside the thread on the app's page. Review the changed files and any listed changes to secrets, sign-in, or integrations.
3. If main has changed since the thread started, choose **Update**. The agent brings main's changes into the thread. Test the combined result and review it again.
4. Save the ready changes. A multi-app thread lists changes separately for each app. Check the app names before saving several together.
5. Check the result. **Saved to main** means the version is ready to publish. If the app uses an external repository, follow the pull request or push status shown for that thread. See [Connecting to GitHub](/docs/ai/features/connect-to-github/).

When you want users to receive the saved version, open **Publishing**. See [Deploy App](/docs/ai/app-lifecycle/deploy-app/).

## Revisit earlier work

On the app's thread list, use **Show archived** to find archived conversations. Select **Restore** to restore an archived thread as a branch. To recover an earlier generation within a thread, use a [checkpoint](/docs/ai/features/restore-checkpoint/). To return a deployment to an earlier release, use [deployment history](/docs/hosting/app-management/#history-and-rollback).
