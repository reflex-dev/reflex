---
tags: AI Builder
description: Investigate a deployed app with project-wide error and traffic summaries, logs, traces, and analytics.
---

# Observability

Open **Observability** in the project sidebar after publishing an app. **Overview** brings together visits in the past 24 hours, open errors, and new errors this week. Select a recent error to open **Errors** for the app that reported it. If the project has no deployed apps, start in **Apps** and publish one.

| View | When to use it |
| --- | --- |
| Logs | Find what the running app printed around the time of a failure. |
| Traces | Follow a recorded operation to see where it spent time or failed. |
| Errors | Investigate a recurring error, how often it happened, and when it was last seen. |
| Analytics | Check visits and usage after a release. Traffic appears when the app is served through Reflex Cloud. |

For a failed interaction, select the affected app, open the error, and compare its timestamp with the logs and available traces. If the error offers a Builder fix, review the error context and proposed prompt in the thread before sending it. Test the fix and follow its save and publishing status, including any required approval. Try the original interaction at the deployed URL again.

For an error that only appears in the thread preview, open **Terminal** in the workspace instead. For a failed deployment, inspect the deployment's build logs. See [Logs](/docs/hosting/logs/) and [App Management](/docs/hosting/app-management/).
