---
tags: Data Infrastructure
description: Read Stripe customers and subscriptions or add payments to an app.
---

# Stripe

Read Stripe customers and subscriptions or add payments to an app. Use test data while you build.

## Connect Stripe

1. Open [Stripe API keys](https://dashboard.stripe.com/apikeys) in test mode. Create a restricted key (`rk_test_`) with read access to **Customers** for this example. If you need a test secret key (`sk_test_`), keep it on the server. A publishable key cannot authenticate server requests.
2. In your project, open **Data & integrations → Explore → Stripe**.
3. Enter the credential in **API key**. Select **Connect**.
4. Open **Your integrations** to find the saved connection.

## Check the connection

Open **Threads** in the same project and ask the agent to use the saved connection. Keep the credential out of the prompt.

```text prompt
List the last five Stripe test customers and show their IDs. Do not create customers or charge anyone.
```

Compare one ID in the reply with the same customer in the Stripe test dashboard. If the list is empty, check that the test customer and the key belong to the same account and mode.
