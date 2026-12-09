---
tags: Communication
description: Send transactional and automated emails directly from your AI-generated applications using Resend.
---
# Resend Integration

The **Resend Integration** allows your AI-generated apps to send emails directly from workflows, user actions, or automated triggers — perfect for notifications, confirmations, or any email-based communication your app needs.


## What You Can Do

With the Resend Integration, your app can:
- Send automated transactional emails
- Notify users of important events (signups, job completions, etc.)
- Integrate email sending into AI workflows
- Use dynamic variables in your message body (e.g. user name, order ID)

## Step 1: Get Your Resend API Key

1. Go to [Resend](https://resend.com/).
2. Log in or create a free account.
3. Navigate to **API Keys** from the dashboard sidebar.
4. Click **Create API Key**, give it a name (e.g. “AI Builder”), and copy it.
   - Example: `re_xxxxxxxxxxxxxxxxxxxxxxxxxxxx`
5. To email anyone other than yourself, [add and verify a domain](https://resend.com/docs/dashboard/domains/introduction) and send from an address on it. Without one, Resend only delivers test emails to your own account's address.

## Step 2: Connect the integration to your project

1. In your project, open **Data & integrations → Explore** and select the **Resend** card.
2. Paste your API key into **RESEND_API_KEY**.
3. Select **Connect** to save the connection. Enable the saved connection in the app that will use it.
