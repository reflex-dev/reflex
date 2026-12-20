---
tags: Platform
description: Send app events to an external service through an incoming webhook without exposing its URL in client-side code or logs.
---

# Send a Webhook

Use an outgoing webhook to send an event from your app to another service. To receive an event from a service such as Stripe and start an automation, create a [webhook trigger](/docs/ai/features/workflows/#webhook-triggers) instead.

## Create and store the webhook

1. Create an incoming webhook in the destination service.
2. Copy its URL.
3. Store the URL in [Secrets](/docs/ai/features/secrets/) with a descriptive name such as `SIGNUP_WEBHOOK_URL`.

````md guide-callout warning
### Keep the webhook URL private

Anyone with the URL may be able to send events. Refer to it by its secret name in chat. Keep its value out of source code, logs, screenshots and the browser.
````

## Describe the event and payload

Give the agent the event, fields and failure behavior.

```text prompt
After a user completes signup, POST their internal user ID, plan name, and
signup timestamp to the URL in SIGNUP_WEBHOOK_URL. Do not include passwords,
tokens, or profile fields. Use the destination's documented JSON format. If delivery fails, keep signup successful and record the error without the URL.
```

Specify whether a failed webhook should block the user action, retry in the background, or only record an error. For important events, request idempotency or another duplicate-delivery safeguard supported by the destination.

## Test the webhook

Use test credentials and non-sensitive sample data for these checks.

- The event sends exactly once under normal conditions.
- The payload matches the destination's expected schema.
- Timeouts and non-success responses are handled without exposing the URL.
- Retries do not create duplicate records or notifications.

## Related

- [Call an External API](/docs/ai/apis/) — send a request and handle the response.
- [Custom Integration](/docs/ai/features/integration-shortcut/#custom-integration) — store reusable context for a service.
- [Testing](/docs/ai/features/automated-testing/) — cover the app behavior that triggers the webhook.
