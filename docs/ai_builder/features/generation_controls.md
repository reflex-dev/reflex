---
tags: Platform
description: Set reasoning effort, queue a follow-up, and coordinate changes with a teammate.
---

# Generation Controls & Collaboration

Use the controls beside the prompt to decide how the agent should approach a task. While it works, you can queue a correction, review progress, or continue a different change in a separate thread.

## Set effort and task length

Select the effort control beside the prompt. It shows **Auto** by default. **Auto** lets the agent choose for each task. **Low** costs less for a straightforward edit, **Medium** balances effort and cost, and **High** devotes more reasoning to complex work. Under **Plan first**, choose **Always** to require a plan before implementation, **Never** to start work immediately, or **Auto** to let the agent decide. See [Planning](/docs/ai/features/planning/).

Where task length is available, **Short** completes the request and waits for you. Use **Long** for a larger project that the agent should continue working on independently. Give it a concrete goal and a way to check completion before starting.

## Queue Follow-Up Instructions

You do not have to wait for the current generation to finish before adding context. Send another message while the agent is working to queue a follow-up instruction. The queue shows which instructions are waiting. Use **Edit in the composer** to revise a queued message, **Remove from queue** to discard it, or **Send now** to interrupt the agent with it.

For example, queue a constraint while the agent builds a table.

```text prompt copy-only
Keep the current desktop layout. Make the new table responsive below 768 px and do not change the existing filters.
```

When the agent finishes, use **Cycle device view** in **Preview** to check the table at a narrower width. Try the same filter on desktop and mobile and compare the results.

## Follow Generation Progress

Follow the agent’s activity in the thread. When an app is open, the workspace shows details including planning, web searches, workspace operations, tests, and generated screenshots. A screenshot includes the page route it represents, which helps distinguish results from multi-page apps.

For an app, you can continue browsing **Preview** and **Plan** while the work runs. Review the latest result before sending another broad request so you do not accidentally reverse a useful change.

## Answer a request from the agent

When the agent asks a question, reply in the thread. For a permission request, read the proposed operation and confirm the target before allowing or denying it. For example, pinning an uploaded file for local use copies its data into the app repository. See [Data Explorer](/docs/ai/features/data-explorer/#upload-a-reusable-file).

The notification bell has **All** and **Unread** views for notices such as invitations, role changes, and approvals. Open the relevant notice to follow up on the request.

## Work with Teammates

While another session holds the thread's edit lock, you can follow its progress. If the app supports drafts and you can edit the app and create threads, open the app in **Apps** and select **Start a change** to create a thread from main. See [Apps and Threads](/docs/ai/features/apps-and-threads/). To work in the locked thread, wait for the active generation to finish and the edit lock to clear. Before starting a large generation:

1. Check whether someone else is editing the affected area.
2. Keep each request focused on one task.
3. State what must remain unchanged.
4. Review the latest preview and test results before beginning another overlapping generation.

Project roles determine who can open, edit, and administer an app. See [Roles & Permissions](/docs/ai/organization/roles-and-permissions/).

## Related

- [Planning](/docs/ai/features/planning/) — review and adjust work before or during generation.
- [Code and Review](/docs/ai/features/editor-modes/) — inspect source changes or send annotated visual feedback.
- [Code Workspace](/docs/ai/features/file-tree/) — inspect, compare, lock, or edit generated files.
- [Restore Checkpoint](/docs/ai/features/restore-checkpoint/) — return the app to an earlier generated state.
