---
tags: DevTools
description: Connect your apps to Jira Cloud to read issues, such as a personal Assigned to me dashboard.
---

# Jira Integration

The **Jira Integration** allows your app to connect to [Jira Cloud](https://www.atlassian.com/software/jira) to read the issues an Atlassian account can see. Once connected, your app can build dashboards and reports on those issues, such as a personal **Assigned to me** list.

## What You Can Do

With Jira, your app can:
- Read the issues the connected Atlassian account can browse.
- Show the account's assigned issues with their priorities and due dates.

## Step 1: Get Your Jira Credentials

1. **Cloud ID** (`JIRA_CLOUD_ID`): open `https://<your-site>.atlassian.net/_edge/tenant_info` and copy the `cloudId` value. See [Find your cloud ID](https://support.atlassian.com/jira/kb/retrieve-my-atlassian-sites-cloud-id/).
2. **API token** (`JIRA_API_TOKEN`): open [Atlassian API tokens](https://id.atlassian.com/manage-profile/security/api-tokens) and click **Create API token with scopes**. Name the token, pick an expiry (up to 365 days), choose **Jira**, and select `read:jira-work`. Click **Create**, then **Copy to clipboard**. Atlassian shows the token only once.
3. **Email** (`JIRA_EMAIL`): the email address of the Atlassian account that created the token.

> 💡 The token's owner must be able to browse the Jira projects the app reads.

## Step 2: Connect the integration to your project

1. In your project, open **Data & integrations → Explore** and select the **Jira** card.
2. Paste the values from Step 1 into **Cloud ID**, **Email**, and **API token**.
3. For a private dashboard, check **Only me**.
4. Select **Connect** to save the connection. Enable the saved connection in the app that will use it.

Once connected, your app can read the issues the token's owner can see.

## Step 3: Notes

* **Whose issues the app sees:** requests run as the token's owner, so every viewer of an app using this connection sees that person's issues. For a private dashboard, also set the app to **Only me** in its settings. Each person who wants their own dashboard uses their own token.
* **Check the connection:** open **Data & integrations → Your integrations**, select the Jira connection, and choose **Explorer → Assigned to me**. An empty list usually means no issues are assigned to the account.
* **Replace an expired token:** paste a new token under **Configuration** on the same connection, and attached apps keep working. See [Manage API tokens](https://support.atlassian.com/atlassian-account/docs/manage-api-tokens-for-your-atlassian-account/).
* **Keep your token secure:** never expose your API token in client-side code.
