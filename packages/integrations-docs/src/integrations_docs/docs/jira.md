---
tags: DevTools
description: Read assigned issues, priorities, and due dates from Jira Cloud.
---

# Jira

Show the issues an Atlassian account can see. In an app that uses a shared connection, everyone who opens **Assigned to me** sees the token owner’s issues. For private dashboards, each person should create their own token and choose **Only me** for both the connection and the app.

## Find your Jira credentials

1. **Cloud ID** (`JIRA_CLOUD_ID`): open `https://<your-site>.atlassian.net/_edge/tenant_info` and copy the `cloudId` value. See [Find your cloud ID](https://support.atlassian.com/jira/kb/retrieve-my-atlassian-sites-cloud-id/).
2. **API token** (`JIRA_API_TOKEN`): open [Atlassian API tokens](https://id.atlassian.com/manage-profile/security/api-tokens) and click **Create API token with scopes**. Name the token, pick an expiry, choose **Jira**, and select `read:jira-work`. Click **Create**, then **Copy to clipboard**. Atlassian shows the token only once.
3. **Email** (`JIRA_EMAIL`): the email address of the Atlassian account that created the token.

## Connect Jira

1. Open **Data & integrations → Explore → Jira** in your project.
2. Enter **Cloud ID**, **Email**, and **API token**. Choose whether to limit access to **Only me**.
3. Select **Connect** and enable the connection in the app.

## Check assigned issues

Open **Your integrations → Jira** and select your connection. If **Explorer** is available, open **Assigned to me**. Compare the first issue key with Jira. An empty list can mean the token owner has no assignments or lacks access to a project.

If a token expires, [create a new token](https://support.atlassian.com/atlassian-account/docs/manage-api-tokens-for-your-atlassian-account/) and replace it in **Configuration** on the existing connection.
