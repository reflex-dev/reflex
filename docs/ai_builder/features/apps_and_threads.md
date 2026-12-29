---
tags: Platform
description: Start or resume a conversation in Reflex, ask about company data, and review changes to one or more apps in a thread.
---

# Working with Threads

A thread is a conversation with the agent in Reflex. Start by asking about your [company context](/docs/ai/features/knowledge/), comparing records, or describing something you want to build. The conversation can end with an answer. You can also keep going to create an [automation](/docs/ai/features/workflows/) or work on an app.

## Start or resume a thread

- Select **Threads** in the project sidebar and send a prompt to [start a thread](/docs/platform/first-thread/).
- To ask a follow-up or continue unfinished work, choose it under **Recent threads** in the sidebar or use **Search threads** below the prompt.
- To start a separate change to an existing app, open it under **Apps** and select **Start a change**. This creates a private draft from main. If the app has no draft branches, open an existing thread under **Overview**. If you need access, ask the owner for permission to edit and start threads.

## Open the right workspace

When a thread contains only a conversation, the chat fills the page. The workspace appears once the thread has an app or automation.

For an app with draft branches, each thread has a working copy of the app's main version. Two teammates can use separate threads to work on a search filter and a new report. Each can preview and test their work before saving it to main.

Use **+** (**Open a view**) in the workspace to open **Preview**, **Files**, **Terminal**, **Tests**, or another available view. In a thread working on several apps, choose the app first. An automation has its own preview, runs, and triggers. A stopped app offers **Ask agent to reopen**.

````md guide-frame 486
![Open a view beside Preview lists Files, Terminal, Tests, Plan, and other views for the supplier dashboard.](/docs/platform-guides/editor-navigation.png)

Open a view beside Preview to inspect files, run tests, or check the plan.
````

To inspect files beside the running app, open both views. In **Tab options**, choose **Split to the right** or **Split below**. With two panes open, you can move a tab to the other pane, stack the panes, or place them side by side. Reopen a closed view from **+**. If you close the last tab, choose **Open workspace** to pick a view again.

## Work across apps in one thread

If a change spans apps, name each one in the prompt. For example, ask the agent to add a status field to the intake app and display it in the reporting app. The agent can open another app in your organization that you can edit, or create a new one for the thread. Older threads without draft branches can only edit their original app. Each app has its own branch and sandbox. Its files, preview, and pending changes belong to that app.

Choose each app in **Open a view** to check its result. If an app has stopped, ask the agent to reopen it. Review and save each app that should receive the change, then publish the apps you want to update.

## Review and save

1. Test the change in **Preview**. Open **Files** for a source diff, or **Terminal** for the sandbox's terminal and debug output.
2. Select **Save** in the thread to open **Save to main**. Check which apps are ready and how many settings will change. To review the changed files first, open the app's page and select the change count beside the thread, such as **3 changes**. That review also lists changes to secrets, sign-in, or integrations.
3. If main has changed since the thread started, choose **Update**. The agent brings main's changes into the thread. Test the combined result and review it again.
4. Select **Save** for the app. With two to four apps, you can use **Save ready apps** to save all the ready changes together. With five or more, select the apps to save and check the count on the button.
5. Check the result. In the thread, "Saved. Not live until you publish." means main has the change, and it becomes "Saved and live." once main is published. On the app's page, the review shows **Saved to main**. If the app uses an external repository, follow the pull request or push status shown for that thread. See [Connecting to GitHub](/docs/ai/features/connect-to-github/).

````md guide-frame 372
![Save to main shows In sync with main when there are no pending changes.](/docs/platform-guides/editor-save.png)

In sync with main means there are no pending changes to save.
````

To make a saved version live, open **+** → **Publishing** in the thread or open the app under **Apps** → **Production**. Choose **Publish** for the first release or **Republish** for an update. If the project requires review, choose **Submit for approval** and check the deployment status before sharing the link. See [Deploy App](/docs/ai/app-lifecycle/deploy-app/).

## Revisit earlier work

Threads created before apps could be shared between threads may be archived. When an app has any, its thread list shows **Show archived**. Select **Restore** to restore an archived thread as a branch. To recover an earlier generation within a thread, use a [checkpoint](/docs/ai/features/restore-checkpoint/). To return a deployment to an earlier release, use [deployment history](/docs/hosting/app-management/#history-and-rollback).
