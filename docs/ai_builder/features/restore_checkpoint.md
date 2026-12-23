# Restore Checkpoint

Restore a checkpoint to return the app source to the state produced by an earlier agent message.

## Restore an earlier state

A checkpoint belongs to a set of file changes in the thread. You need permission to edit the files.

````md guide-callout warning
### Save work you want to keep

Selecting **Revert to this version** immediately replaces the working files. [Download the thread's source](/docs/ai/app-lifecycle/download-app/) first if you might need the later edits.
````

1. Wait for the agent to finish and complete any pending plan review.
2. Find the file changes you want to return to in the conversation. Hover over the changes or expand them. The curved arrow labeled **Revert to this version** appears on changes with a checkpoint.
3. Select the arrow. Wait for **Reverted to checkpoint** and check the result in **Preview**.

The conversation stays visible. For example, if a new search filter broke the chart, open the dashboard after reverting and compare the chart totals with the table.

If restoring the checkpoint would undo changes the thread received from main, Reflex blocks the restore. Ask the agent to undo just your changes instead.

## When to use a checkpoint

- Return to the last working version after a generation breaks an app feature.
- Try a different implementation from a known state.
- Remove a group of recent changes without reverting files one by one.

To restore a published version, use [deployment history](/docs/hosting/app-management/#history-and-rollback). For source history outside the thread, connect the app to [GitHub](/docs/ai/features/connect-to-github/).
