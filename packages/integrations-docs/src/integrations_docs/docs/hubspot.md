---
tags: Data Infrastructure
description: Connect your apps to HubSpot to manage contacts, companies, deals, and marketing workflows.
---
# HubSpot Integration

The **HubSpot Integration** allows your app to use [HubSpot](https://www.hubspot.com/) as a CRM and marketing automation platform. Once connected, your app can sync leads, manage contacts, update pipelines, and trigger workflows directly from user actions or automated events.

## Step 1: Obtain a HubSpot Access Token

1. Log in to your [HubSpot account](https://app.hubspot.com/).  
2. Go to **Development → Keys → Service Keys** (also linked from **Settings → Integrations → Service Keys**).  
3. Click **Create service key** and give it a name. Click **Add new scope**, check the scopes your app needs (e.g., `crm.objects.contacts.read`, `crm.objects.contacts.write`), click **Update**, then **Create** and confirm.  

   ![Creating a HubSpot service key](https://raw.githubusercontent.com/reflex-dev/integrations-docs/refs/heads/main/images/docs/hubspot_service_key.webp)

4. Open the new key and click **Copy** (or **Show** to see it).
   * **Example:** `pat-na1-xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx`

> 💡 HubSpot no longer allows creating new legacy private apps, but you can still use the access token of an existing one.

## Step 2: Connect the integration to your project

1. In your project, open **Data & integrations → Explore** and select the **HubSpot** card.
2. Paste your access token into **Access token**.
3. Select **Connect** to save the connection. Enable the saved connection in the app that will use it.

If the card offers a **Connect account** tab, you can sign in with HubSpot there instead. To paste a key, choose **Paste an API key** first.

Once connected, your app can sync and manage HubSpot data directly from workflows and UI actions.

## Step 3: Notes

* **Keep your token secure:** Do not hardcode your HubSpot token in public code repositories.  
* **Use environment-specific tokens:** Separate dev, staging, and production tokens to manage access.  
* **Secure API access:** The token allows your app to interact with HubSpot endpoints securely and efficiently.

