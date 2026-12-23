---
title: Start Your First Thread
description: Ask about four sample orders, check the answer against your delivery rule, and use the result to build an app, automate a report, or schedule an agent.
---

# Start your first thread

Use a thread to ask questions about your company’s data. Start with the [four sample orders and delivery rule](/docs/platform/connect-data/) to find out which suppliers missed their target in April.

## Ask about your data

1. **Open Threads**
   In the project where you saved the orders, choose **Threads** in the sidebar.
2. **Attach the sample orders**
   Select **+ → Use project data → `deliveries.csv`**. Check that the attachment says **Project file**.
3. **Send the question**
   Choose **Copy** and paste the question into your thread. If you choose **Copy & open Reflex**, select the same project and attach the file in the new thread. Check for **Project file** before sending.

```text prompt
Which suppliers missed our delivery target in April 2026? Use deliveries.csv and our Delivery target definition. Show the order IDs and explain how you handled open orders. Only answer the question. Leave the data unchanged.
```

````md guide-frame
![An April delivery question with deliveries.csv attached.](/docs/platform-guides/build.png)

Check the filename and the Project file label before sending.
````

## Check the answer

````md guide-callout success
### Only Alder missed the target

PO-102 arrived three days after its promised date. Birch’s PO-103 was within the one-day allowance, and PO-104 is still open.
````

````md guide-results
| Order | Supplier | Result | Reason |
| --- | --- | --- | --- |
| PO-101 | Alder | On time | Arrived April 2, as promised. |
| PO-102 | Alder | Late | Promised April 3, delivered April 6. |
| PO-103 | Birch | On time | Arrived April 5, within the one-day allowance. |
| PO-104 | Birch | Open | No delivery date recorded. |
````

## Choose what happens next

You can stop with the answer or keep working in the same thread. Pick the result you need.

````md guide-tabs Ways to continue the thread
### Ask a follow-up

See how a different rule changes the result.

```text prompt copy-only
What if we removed the one-day allowance? Show which orders would change status. Leave the saved rule unchanged.
```

**Expected result** — PO-103 also counts as late, so both suppliers miss the target. PO-104 stays open.

### Make an app

Give buyers a dashboard they can filter by supplier.

```text prompt copy-only
Build a dashboard using deliveries.csv and the original one-day allowance. Add a supplier filter and separate lists for late and open orders. Show the delivery rule beside the results.
```

In **Preview**, filter by **Birch**. The open list should show PO-104 and the late list should be empty. [Save to main](/docs/ai/features/apps-and-threads/#review-and-save) before you [publish the app](/docs/ai/app-lifecycle/deploy-app/).

For a separate example with editable rows and a chart, try the [employee dashboard tutorial](/docs/ai/overview/tutorial/).

### Automate a recurring check

The sample CSV covers four April orders. For a weekly [automation](/docs/ai/features/workflows/#create-an-automation), [connect your live orders](/docs/ai/features/integration-shortcut/#adding-an-integration) and enable the connection in your app. Ask the agent to show a recent order. Compare its ID, supplier, promised date, and delivery date with the source.

```text prompt copy-only
Create an automation for a Monday report. Use the live orders source and our Delivery target rule. For orders promised last week, show on-time, late and open counts by supplier. Don’t send the report yet.
```

Select [Test run](/docs/ai/features/workflows/#test-an-automation) in the preview. Check the counts against last week’s orders. [Save to main](/docs/ai/features/apps-and-threads/#review-and-save) and [publish the app](/docs/ai/app-lifecycle/deploy-app/) so it can receive scheduled events. Then [set a Monday schedule](/docs/ai/features/workflows/#schedule-triggers) and [attach the automation](/docs/ai/features/workflows/#attach-an-automation-to-a-trigger).

### Schedule an agent

Choose an app you can edit and [connect your live orders](/docs/ai/features/integration-shortcut/#adding-an-integration). Check that the app can read orders from the last two full weeks, including each order’s ID, supplier, promised date, and delivery date.

[Create a weekly schedule](/docs/ai/features/workflows/#schedule-an-agent-thread) for Monday at 9 a.m. in your time zone. Choose **Start a thread** and select the app connected to your live orders.

```text prompt copy-only
Compare each supplier’s on-time delivery rate for orders promised in each of the last two full weeks. Use our Delivery target rule. Divide on-time orders by delivered orders. List open orders separately and show “no deliveries” if there were none. For each supplier whose rate fell, show the orders behind the change and suggest what to investigate.
```

Paste this prompt into the schedule and select **Add**. Each Monday, check the orders the agent cites in the new thread.
````

## Troubleshooting

````md guide-accordion
### Why can’t I find the file?

Check the selected project under **Data & integrations → Your integrations → Uploaded file**. If you’re viewing the file in **Preview**, select **Build with this file** to attach it. For a local copy, use [**+ → Upload**](/docs/ai/files/).

### Why did the agent count a different order?

Check that `deliveries.csv` is attached and **Delivery target** is enabled in [Knowledge](/docs/ai/features/knowledge/). Ask the agent to show the promised date, delivery date, and rule it used for each order.

### How do I get back to my thread?

Choose it from **Recent threads** in your project or use [Search threads](/docs/ai/features/apps-and-threads/#start-or-resume-a-thread) on the Threads page.
````

````md guide-card users
[Onboard your team](/docs/platform/onboard-team/)

Share the dashboard with buyers or invite an analyst to work with the same orders.
````
