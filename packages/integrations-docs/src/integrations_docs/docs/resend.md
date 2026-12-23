---
tags: Communication
description: Send transactional email through Resend from your app’s backend.
---

# Resend

Send transactional email through Resend from your app’s backend.

## Connect Resend

1. Create a [Resend API key](https://resend.com/api-keys) with sending access. To email recipients beyond your own account, [verify a sending domain](https://resend.com/docs/dashboard/domains/introduction) and use a sender on that domain.
2. In your project, open **Data & integrations → Explore → Resend**.
3. Enter the credential in **API key**. Select **Connect**.
4. Open **Your integrations** to find the saved connection. Enable it in the app that will use it.

## Check the connection

Ask the agent in the app’s thread to try a small example. Keep the credential out of the prompt.

```text prompt copy-only
Add a test button that sends one email through Resend to my own account address. Show the message ID or the error after I click.
```

In **Preview**, check the recipient and click once. Look up the ID in Resend’s email log. An ID confirms acceptance. Check the delivery status and your inbox to confirm receipt.
