---
tags: Platform
description: Build automations that run in the background, start them from webhooks and schedules, test them in the preview, and fix events that fail.
---

# Automations and Triggers

An **automation** runs a series of steps in the background. A **trigger** starts it when a service sends an event to a webhook or when a schedule fires. For example, an automation could send a receipt when Stripe reports a paid invoice or post a summary to Slack every weekday at 9 a.m.

Open **Threads** in the project sidebar to describe an automation, then test it with a sample event. If you want an agent to investigate a question each time it runs, [schedule an agent thread](#schedule-an-agent-thread).

The agent writes the steps in your app using the open source [reflex-workflow](/docs/workflows/overview/) library. You can review and edit the code yourself.

````md guide-callout note
### Automations may not be enabled for your organization yet

If the [project's automations page](https://build.reflex.dev/workflows) says this feature is disabled, check with your administrator or [contact Reflex](https://reflex.dev/pricing/).
````

## How the pieces fit

- An **automation** is code in one of your apps. It has steps, and each step's result is saved, so a run picks up where it left off after a restart or a failure.
- An **entry point** reads an incoming event and starts a run. An automation needs at least one entry point before a trigger can start it.
- A **trigger** belongs to the project and can start automations in several apps.
- An **event** is one request a trigger receives, or one time a schedule fires. Each event is evaluated against the enabled destinations and their filters.
- A **link** connects a trigger to an automation. Each link has its own switch and its own filter.
- A **run** is one execution of an automation, started by one event.
- A **run key** identifies one event at one entry point. The app stores it with the run, so the same event never starts a second run.

````md guide-callout warning
### A step can run more than once

A step that is interrupted before its result is saved runs again from the beginning, so it can repeat an outside action such as sending an email. See [Make steps safe to repeat](/docs/workflows/steps/#make-steps-safe-to-repeat).
````

## Create an automation

You need permission to start threads in the project and edit the app that runs the automation. If you build the automation in a new app, you also need permission to create apps. See [Roles and permissions](/docs/ai/organization/roles-and-permissions/).

````md guide-tabs Where to start an automation
### Ask the agent

Open **Threads** and start a conversation. Describe what starts the automation, what it should do, and what should happen when a step fails.

```text prompt
When Stripe sends an invoice.paid event, look up the customer by email, mark their account as paid, and send them a receipt with Resend. If the customer doesn't exist, don't retry.
```

The agent creates the automation and an entry point for the event. Look for a card under the agent's reply offering to connect a trigger. Use it to attach one of the project's triggers, or create a new one in place. If you create a trigger there and Reflex makes its signing secret, the card shows it. For senders that issue their own secret, such as Stripe and Slack, paste the sender's secret into the trigger instead. See [Secrets](#secrets).

### Start from the project

Under **Workspace** in the sidebar, open the [project's automations](https://build.reflex.dev/workflows). Use the create button to open a new thread, then describe what should happen.
````

## The Automations page

This page lists automations defined in your project's apps. In list view, **Last start** shows the latest start acknowledged from a trigger or a manual production request. Check **Runs** to see how a run finished.

| Status | Meaning |
| --- | --- |
| **Ready** | Nothing has gone wrong, and it hasn't run yet. |
| **Last run started** | A run started and there are no outstanding delivery errors. |
| **Failed** | One or more events were rejected or failed. Hover for the newest reason, and click to see the events. |
| **Delayed** | One or more events are still waiting or retrying. |
| **Paused** | Every trigger attached to it is paused, or its link to that trigger is turned off. |
| **Not published** | The app has no deployment. Deploy the app to start taking events. |

Open an automation to see its tabs:

- **Preview** shows the automation's steps as a canvas of blocks, one per step.
- **Runs** lists the events its triggers delivered, and the runs they started.
- **Triggers** lists the triggers that start it. Add or remove them here.
- **Publishing** shows where the app is deployed.
- **Settings** shows who made it and lets you rename or delete it.

Renaming or deleting an automation opens a thread so the agent can update its code. Deleting an automation stops its triggers from reaching it. Its past runs are kept.

In a thread, each automation opens in its own tab next to the app preview, with the same canvas, **Runs**, and **Triggers**.

## Add a step from the canvas

In your thread, open the automation's tab and select **Add block**. It appears only while you hold the thread's edit lock. Search for a trigger, an integration action, or a logic block. Selecting a block prepares a request in the chat composer. Describe where it belongs and send the request. After the agent finishes, select the block on the canvas to inspect its inputs, paths, and downstream steps. Run a test to check which path the automation takes.

## Schedule an agent thread

Use a scheduled thread when you want the agent to investigate a question each time it runs. Each occurrence starts a full agent run in a new thread on the selected app, using your access.

- **For a fixed interval**, ask the agent in an app thread to repeat your prompt, for example every 24 hours. On the **Start a thread on a schedule** card, review the interval in minutes and the prompt, then select **Create schedule**.
- **For a particular day and local time**, create a [schedule trigger](#schedule-triggers). On that trigger, choose **Start a thread**, select the **App**, enter your **Prompt**, and select **Add**. For example, use the [supplier review prompt](/docs/platform/first-thread/#schedule-an-agent) each Monday.

You need permission to edit the app. If only project admins can read [event payloads](#who-can-see-event-payloads), only they can set up threads from triggers. Schedules that start agent threads must follow the [organization’s schedule interval](#schedule-triggers) and must be at least five minutes apart. For example, if the organization allows one-minute triggers, a schedule that starts agent threads still needs a five-minute interval or longer.

To pause or delete a schedule, open **Data & integrations → Your integrations → Triggers**, choose the schedule and open **Settings**.

## Triggers

In **Data & integrations**, open **Explore** and filter by **Triggers**. Select a sender or **Schedule**, fill in its settings, and select **Create trigger**. You can also select **New trigger** from the project's trigger list or start from an automation's **Triggers** tab.

To see existing triggers, open **Your integrations** and filter by **Triggers**. Select a trigger to review its destinations, events, and settings.

### Webhook triggers

A webhook trigger gives you a URL. Paste it into the service that sends events. Pick the sender so Reflex checks each request the way that service signs it:

- **Stripe**, **GitHub**, **Slack**, **Shopify**, **Twilio**, **Zoom**, **X**, **Microsoft Graph**, and **Nooks**
- **Standard Webhooks**, for any service that follows the [Standard Webhooks](https://www.standardwebhooks.com/) spec
- **Bearer token**, where the sender puts a token in the `Authorization` header
- **Custom HMAC**, where you set the signature header, algorithm, encoding, and what is signed
- **Basic auth**

Requests that fail the check are refused and start nothing.

#### Secrets

For most senders, Reflex makes a signing secret for the trigger.

````md guide-callout warning
### The signing secret is shown once

Copy it into the sender right after you create the trigger. If you lose it, use **Rotate secret** to make a new one.
````

**Rotate secret** is in the trigger's **Settings**. After you rotate, the old secret keeps working for 24 hours, so you have time to update the sender.

Some senders issue their own secret, including Stripe, Slack, and Nooks. For those, paste the sender's secret into the trigger. Until you do, every request is refused, and the trigger shows **Paste the sender's secret**. When the sender changes its secret, paste the new one. The previous one keeps working for 24 hours.

#### URLs and environments

Each trigger has a URL for production and a separate **Preview endpoint**:

- Events sent to the **production** URL go to your deployed app.
- Events sent to the **preview** URL go to the thread preview. That is the sandbox of the app's most recently active thread. Point a test sender here to try an automation before you deploy it.
- If your app has other deployment environments (stages), each gets a URL of its own.

The preview uses the trigger's secret unless you give it its own with **Give the preview its own secret**. If you replace the preview's own secret, the old one stops working at once. It has no 24-hour grace.

If you send Twilio events, paste the URL exactly as the trigger shows it. Twilio signs the URL itself.

### Zoom bookings

To run an automation when someone books or cancels on a Zoom Scheduler page, choose **Zoom bookings**. Connect the Zoom account with permission to read meetings and receive bookings. Reflex receives these events through the connected account, so you can skip webhook URLs and signing secrets.

### Schedule triggers

A schedule trigger runs on a timetable without a URL or signing secret. In **New trigger**, enter a name and choose **Schedule** under **Trigger type**.

For the weekly supplier report, set **Repeat** to **Every week**, **On** to **Monday**, and **At** to **9:00 AM**. Enter `America/Los_Angeles` for **Timezone** to keep the report at 9 a.m. Pacific through daylight saving changes. The default timezone is UTC.

For other schedules, select a repeat interval or enter a **Cron expression**. For example, `0 9 * * 1-5` runs at 9 a.m. every weekday.

````md guide-frame 540
![Schedule a weekly supplier review for Mondays at 9 AM in America/Los_Angeles.](/docs/platform-guides/schedule.png)

Choose Monday at 9 a.m. in America/Los_Angeles to keep the review on Pacific time.
````

Select **Create trigger**, then [attach an automation](#attach-an-automation-to-a-trigger) or [start a thread](#schedule-an-agent-thread). A schedule without a destination runs no steps.

By default a schedule fires at most once every 15 minutes, so **Every few minutes** needs an interval of 15 or more. Organization admins can lower this limit in the organization's **Policies & limits**, under **Schedule triggers**. The minimum for [schedules that start agent threads](#schedule-an-agent-thread) is always at least five minutes. A scheduled run can wake the app and its database, which are billed while they run.

Use **Run now** to fire one occurrence right away. It doesn't change the next scheduled time.

If the platform was down when occurrences were due, they fire once when it comes back, not once each. While a schedule is paused, nothing fires. Occurrences missed while paused are skipped.

### Attach an automation to a trigger

A trigger only starts automations you attach to it. Attach them from either side:

- On an automation's **Triggers** tab, click **Add trigger**. Pick triggers the project already has, or create a new one. If the automation has several entry points, pick which one the trigger starts.
- On the trigger's page, open the tab that lists its destinations. Choose the option to attach an automation, select the entry points, and confirm with **Attach**.

Each link has a switch. Turn it off to keep the link without starting the automation.

You can also choose **Which events start it**. Pick event types, such as `invoice.paid`. A type also takes the types under it, so `issues` takes `issues.opened`.

You can add up to five conditions on the payload. All conditions must hold. Each condition names a field by its JSON pointer path, which starts with `/` and separates each level with another `/`. For example, `/data/object/customer_email` is the customer's email in a Stripe event, and `/repository/full_name` is the repository in a GitHub event. Each condition uses one operator:

| Operator | Holds when the field |
| --- | --- |
| `eq` | equals the value |
| `neq` | doesn't equal the value, or is missing |
| `in` | equals one of a list of values |
| `prefix` | is text that starts with the value |
| `exists` | is present |

An event the filter turns away is recorded as **Filtered** and never wakes the app.

After you change a filter, use **Rerun filtered** to check the last 24 hours of filtered events against the new filter.

### Send an event to a URL or start a thread

On the trigger's page, open the tab listing its destinations. Where available, **Send to URL** sends an HTTP POST with the event to the receiver you configure. Only project admins can add one. Enter the destination, choose its authentication, and supply any required headers. If Reflex generates a signing secret, copy it into the receiver when shown. Inspect deliveries after sending a test event. Timeouts and server errors can result in another delivery, so the receiver should handle repeated events.

**Start a thread** lets you choose an app and the prompt to run for each accepted event. The agent receives the event as data and works on its own app branch with your access. Choose this option for a task that needs the agent to interpret the event. To run deployed code, attach the automation directly.

### Pause or delete a trigger

In the trigger's **Settings**:

- **Pause trigger** refuses events until you resume it, and keeps the URL. Senders get a `410` response. A paused schedule does not fire.
- **Delete trigger** removes it for good. Senders get a `404` response, so the trigger can no longer start automations.

### Who can see event payloads

By default, only project admins can read an event's payload and headers. Everyone else sees when it arrived and what it started. An admin can let every viewer read payloads with the **Event payloads** switch on the Triggers page. Every payload read is recorded in the project's audit log.

## Test an automation

You can test an automation in the thread's preview before you deploy it. Open the automation's tab and click **Test run**.

**Manual** is picked first. It starts the run at the step selected on the canvas, or at the first step, with generated sample data. Click **Run test**.

To test the path from a trigger instead:

1. Pick a trigger that is attached to the automation.
2. Pick an entry point, if the trigger is attached to more than one.
3. Pick an event. **Sample event** is filled in from the fields the entry point's event declares. You can also pick an event the trigger already received, to send it again.
4. Click **Send test event**.

The run goes to the preview, and the canvas follows it. Each block shows where its step stands: waiting, running, retrying, done, or failed. A card under the canvas says what the run is doing, and why it stopped if it did.

A schedule trigger is tested with **Run now** on the trigger instead. A paused trigger, or a link that is turned off, can't take a test event.

You can also send an event from the trigger's page. Use **Send test event** on a webhook trigger, or **Run now** on a schedule. To send a received event to the preview again, open its actions and pick **Try in preview**.

## Runs and events

### An automation's runs

An automation's **Runs** tab has one row per event a trigger delivered to it. Open a row to see:

- When the event was received, which entry point took it, and what happened.
- The app's answer, the sender's event ID, and the run key.
- The payload and headers, if you are allowed to see them.

In the thread, the runs panel under the canvas shows each run's state, its current step, when it next wakes, and what it is waiting for. Open a run to see **Step timing**: when each step ran, and for how long. Step timing needs an attempt history table in the app. It records each step attempt whose result was saved; an attempt whose result was discarded, for example because its worker stopped first, leaves no row. To add one, ask the agent:

```text prompt copy-only
Add an attempt history table to the app so each saved automation step attempt is recorded.
```

### A trigger's events

A trigger's **Events** tab lists every event it received in the last 30 days. Events are deleted after 30 days. Each event shows an outcome for each automation it reached:

| Outcome | Meaning |
| --- | --- |
| **Started** | The app accepted the event and started a run. |
| **Duplicate** | The app had already started a run for this event. Nothing new ran. This is normal when an event is sent twice. |
| **Skipped** | The event wasn't delivered. Either the app chose not to start a run for it, or there was nowhere to send it, such as no running preview. The reason says which. |
| **Filtered** | The link's filter turned the event away. The app was not woken. |
| **Invalid** | The app rejected the event, or the request to it was refused. This is final and is not retried. The reason says why. |
| **Pending** | The event is on its way, or waiting for the app to start. |
| **Retrying** | Delivery failed for now, and will be tried again. |
| **Failed** | Delivery kept failing until Reflex gave up. |
| **Not routed** | No automation was attached to the trigger when the event arrived. |

The trigger list shows whether a trigger is receiving events, waiting, missing a destination, or needs attention.

### Retries

The app answers each event with one of five answers, and each answer becomes the outcome you see: `STARTED` shows as **Started**, `DUPLICATE` as **Duplicate**, `SKIPPED` as **Skipped**, `INVALID` as **Invalid**, and `ERROR` as **Retrying**, then **Failed** after 24 hours.

Reflex retries a delivery, with growing gaps between tries, when:

- The app answers `ERROR`.
- The app returns a `5xx` or `429` response.
- The request times out, or the app can't be reached.

It keeps trying for 24 hours from when the event arrived. Then the event is **Failed**.

`STARTED`, `DUPLICATE`, `SKIPPED`, and `INVALID` answers are final. They are never retried on their own.

A sleeping app is woken by the event. An app that someone paused or stopped is different: its status on the app's page reads **Paused** or **Stopped**, and an event does not start it. Its events wait for the app to be started again, for up to 15 minutes, and then fail. This 15-minute wait is separate from the 24-hour retry window.

### Send an event again

From **Events** on the trigger, open the event and select **Resend** beside the destination. From the automation's **Runs** tab, use **Retry**. You can resend events that ended **Failed**, **Invalid**, **Skipped**, or **Filtered**. An event that is still in progress can't be resent until it settles.

A resent event uses the same run key. If the app already started a run for it, the answer is **Duplicate**.

### Sending limits

Each trigger takes up to 1,200 requests per minute, across all its URLs. Past that, senders get a `429` response. Test events, schedule occurrences, and **Run now** don't count toward the limit.

## Troubleshooting

````md guide-accordion
### The automation isn't in the trigger's list

Both the trigger's list and the agent's card show only automations that have an **entry point**. An automation with no entry point can only be started by its app's own code. Its **Triggers** tab says so.

Ask the agent to add one:

```text prompt copy-only
Add a trigger entry point to the OrderSync automation that starts it from a Shopify orders/create event.
```

Also check the automation isn't already attached. Automations that are already attached are not listed.

### The automation doesn't appear on the Automations page

The page reads automations from your apps' code. It updates when the agent finishes, when you save a file in the editor, and when you pull or switch a branch. If you just added an automation by hand, save the file and reopen the page.

### Every request is refused

- If the trigger shows **Paste the sender's secret**, the sender issues its own secret. Paste it into the trigger's **Settings**.
- Check that the sender uses the secret from the right trigger. If you rotated it more than 24 hours ago, the old secret no longer works.
- Check that the sender is pointed at the right URL. Production and preview URLs are different, and the preview may have its own secret.
- For Twilio, paste the URL exactly as the trigger shows it.
- A request that fails the secret or signature check gets `401`. Check the secret and the sender you picked for the trigger.
- A paused trigger answers `410`. Resume it in the trigger's **Settings**.
- A deleted trigger answers `404`. Create a new trigger and paste its URL into the sender.
- More than 1,200 requests in a minute get `429`. See [Sending limits](#sending-limits).
- A payload over 1 MB gets `413`. Have the sender send less, or send only an ID and have the automation fetch the rest.

### Events show Invalid

Open the event and read the reason. Common ones:

- **the app answered INVALID: …** The app rejected the event. The reason names the fields that failed and how, for example `email: missing; age: int_parsing`. Field values are never shown. The payload doesn't match the event model the entry point expects. Compare the payload to the model, then fix the sender or ask the agent to change the model. Only people who can read payloads see the full reason.
- **the app declares no entry point named '…'** The entry point was renamed or removed after the trigger was attached. Attach the trigger to the new entry point, or restore the old name.
- **the production deployment no longer declares the entry point '…': attach one it declares, or deploy code that declares it** The deployed app dropped the entry point. Deploy a version that has it, or attach the trigger to an entry point the app declares. For a stage, the message names the stage instead of `production`.
- **the app refused the signature: its REFLEX_TRIGGER_PUBLIC_KEY or REFLEX_TRIGGER_MLDSA_PUBLIC_KEY does not match (redeploy, or restart the preview)** The app's trigger key doesn't match. Redeploy the app, or restart the preview.
- **the app has no /_triggers route (or the preview does not route it to the backend)** The app doesn't receive trigger events. Ask the agent to add an entry point, which sets up what receives them, and redeploy.

After you fix the cause, resend the event.

### Events keep retrying, then fail

Reflex retries only answers that might succeed later. If your app answers `ERROR` for a problem that will never go away, such as a missing customer or a bad payload, every event retries for 24 hours and then fails.

Have the app answer `INVALID` with a reason for permanent problems, and `ERROR` only for temporary ones, such as a downstream service being down. Tell the agent which failures should not be retried:

```text prompt copy-only
If the customer in the event doesn't exist, reject the event as invalid instead of retrying.
```

Also check whether the app returns `5xx` errors or times out. These are retried too. The app's logs show why.

### Events show Skipped or wait for the preview

A preview event goes only to the sandbox of the app's most recently active thread. If that sandbox can't start, the event is **Skipped** with the reason. Open the app in the workspace and try again.

A production event for an app with no deployment falls back to the preview, if the trigger has no separate preview secret. Unlike a preview event, it does not start the sandbox: it is delivered only while the sandbox is already running, and is **Skipped** otherwise. Deploy the app to take production events. The Automations page shows **Not published** until you do.

### Events show Duplicate

**Duplicate** means the app already started a run for this event. Senders often send the same event more than once. This is expected, and the run isn't repeated.

If a test run says **No run started: the app answered Duplicate** but you see no run, the app stores the run key in a different form. The app must store the key it is sent, `{event.key}:{event.entry_point}`, exactly as it is. It must not hash or rebuild it. Ask the agent to fix the automation's key column.

### Events show Filtered

The link's **Which events start it** filter turned the event away. Check the event type and conditions. If the payload has no value at a condition's path, only a `neq` condition passes. After you change the filter, use **Rerun filtered**.

### A test run doesn't show steps

- **Waiting for the preview to start…** The sandbox is starting. Wait a moment.
- **The canvas can't find the run.** Check whether the app stores its run key in another form. See [Events show Duplicate](#events-show-duplicate).
- Only the step the run is on is marked. The app keeps no attempt history. Ask the agent: "Add an attempt history table to the app so each saved automation step attempt is recorded." See [Keep an attempt history](/docs/workflows/inspecting-runs/#keep-an-attempt-history).
- **The automation changed during the run.** You or the agent edited its code. Open **Runs** to see it, or start a new test run.
- **No linked trigger is available to send this event.** Attach a trigger to the automation, or test it with **Manual**.
- **A schedule is tried with Run now on the trigger.** Open the schedule trigger and click **Run now**.
- **The trigger is paused.** Resume the trigger in its **Settings**, or pick another one.
- **This trigger's link to the entry point is off.** Turn the link's switch back on, on the automation's **Triggers** tab.

### A schedule fires at the wrong time

Schedules read their time in the timezone you picked, which defaults to **UTC**. Open the trigger's settings and set the timezone where the time should apply, for example `America/New_York`.

If saving a schedule fails with **a schedule may fire at most once every 15 minutes: each occurrence wakes the app and its database**, it fires more often than your organization allows. Ask an organization admin to lower the limit, or fire less often.

If a schedule shows **Stopped firing**, open the trigger to see its last error.

### The Automations page shows Paused

Every trigger attached to the automation is paused or has its link turned off. Resume a trigger, or turn its link back on.
````

## Related

- [Python library overview](/docs/workflows/overview/) explains how automations run.
- [Python definitions](/docs/workflows/defining-workflows/) and [steps](/docs/workflows/steps/) show how the agent organizes the code.
- [Schedules](/docs/workflows/schedules/): schedules an app runs from its own code.
- [Inspecting runs](/docs/workflows/inspecting-runs/): read run state and keep an attempt history.
- [Webhooks](/docs/ai/webhooks/): send events out of your app to another service.
- [Secrets](/docs/ai/features/secrets/): store the API keys your automation steps use.
