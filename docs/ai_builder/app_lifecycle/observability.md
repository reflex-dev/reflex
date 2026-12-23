---
tags: Platform
description: Find runtime errors, compare them with logs and traces, and verify a fix on the published app.
---

# Observability

Use **Observability** in the project sidebar to investigate a problem someone encountered in a published app. For example, a buyer might report that exporting a supplier report failed at 10:15 a.m. Start with the app name, the action, and the time of the failure, including the time zone.

## Find the affected app

**Overview** shows visits over the last 24 hours, open runtime errors, and new runtime errors this week. Select an error to open **Errors** for the app that reported it. If you see **No deployed apps yet**, select **Go to Apps** and check that you're in the project where the app was published.

If you already know the app, open it under **Apps** and choose **Observability**. Apps deployed from the CLI list **Analytics**, **Logs**, and any available **Errors** and **Traces** pages directly in the app navigation.

| Project view | What to check |
| --- | --- |
| Errors | Sort by **Most recent** to find a new failure or **Most frequent** to see which error keeps recurring. |
| Logs | Look for messages from the app around the reported time. Expand a line for details. |
| App traces | Follow a recorded request to see where it failed or spent time. |
| Analytics | Check whether visits changed after a release. Traffic data appears when Reflex serves the app. |

## Investigate a failed export

1. **Find the error**
   In **Errors**, look for the export failure. Check **Times** and **Last seen**. Open the error and note the **File** and **Handler** if available.
2. **Check the logs**
   In **Logs**, compare the same time range. For example, an error mentioning a missing column could explain why exporting failed for just one supplier.
3. **Trace the request**
   If a log entry offers **Open trace**, follow it to inspect the request. Otherwise, use **App traces** for the same app and time.
4. **Reproduce the failure**
   Reproduce the failure in **Preview** with sample data. Include both a supplier with orders and one with no matching orders.

If monitoring is unavailable, an empty error count tells you little about whether the app is working. Check the runtime logs directly. To collect traces, turn on tracing in **Tracing** settings and redeploy. Only requests after that deployment can appear, and sampling can omit some requests. Apps with their own `OTEL_` settings manage tracing through their configured exporter.

## Fix and verify

````md guide-callout note
### Fix in builder can start the agent immediately

When available, **Fix in builder** opens a thread for the error. For an app published from a thread, selecting it starts the agent immediately. If a draft prompt opens instead, review it before sending. The fix still needs to be reviewed and published.
````

Test the export in **Preview**, [save to main](/docs/ai/features/apps-and-threads/#review-and-save), then [publish the fix](/docs/ai/app-lifecycle/deploy-app/). After any required approval, wait for the new version to go live. Repeat the export at the published URL, open the downloaded report, and confirm the error's **Last seen** time did not advance.

If the problem only happens in **Preview**, use **+** → **Terminal** in the thread. For a deployment that failed before the app started, inspect the build logs instead. See [Logs](/docs/hosting/logs/) and [App Management](/docs/hosting/app-management/).
