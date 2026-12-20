---
tags: Data Infrastructure
description: Read contacts, companies, deals, and pipelines from a HubSpot account.
---

# HubSpot

Read contacts, companies, deals, and pipelines from a HubSpot account.

## Connect HubSpot

1. In [HubSpot](https://app.hubspot.com/), open **Settings → Integrations → Service Keys**. Create a service key, add the scopes you need, and copy it. For this example, use `crm.objects.contacts.read`. An existing legacy private app’s access token also works.
2. In your project, open **Data & integrations → Explore → HubSpot**. If the form offers two methods, choose **Paste an API key**.
3. Enter the credential in **Access token**. Select **Connect**.
4. Open **Your integrations** to find the saved connection.

## Check the connection

Open **Threads** in the same project and ask the agent to use the saved connection. Keep credentials out of prompts and project code. Never commit them to a repository.

```text prompt
Look up a HubSpot contact by email. Show the contact ID and name, with a clear message if there is no match. Do not change any contacts.
```

Give the agent the email address of a test contact. Compare its ID with the record in HubSpot, then try an address that has no match. If the lookup is denied, check the contact read scope.
