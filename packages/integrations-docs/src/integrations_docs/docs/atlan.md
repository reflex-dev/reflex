---
tags: Data Infrastructure
description: Connect your apps to Atlan to search the data catalog and read lineage, owners, tags, and glossary terms.
---
# Atlan Integration

The **Atlan Integration** allows your app to connect to [Atlan](https://atlan.com/) to search your data catalog and read what it knows about each asset: lineage, owners, tags, and glossary terms. Once connected, your app can build catalog search pages, data quality dashboards, or lineage views on top of your Atlan workspace.

## What You Can Do

With Atlan, your app can:
- **Search assets** such as tables, columns, dashboards, and queries by name, type, tag, or owner.
- **Read lineage** to show what feeds an asset and what depends on it.
- **Show ownership and certification** so people know which data to trust.
- **Browse glossaries** and the terms linked to each asset.
- **Update metadata** such as descriptions, owners, and tags, when the token allows it.

## Step 1: Create an Atlan API Token

1. In Atlan, open the **Admin** center and select **API tokens**. You need to be an Atlan admin.
2. Click **Generate API token**, give it a name, and attach the personas whose access the app should have.
3. Copy the token now: Atlan shows it only once.

You also need the address you open Atlan at, such as `https://your-tenant.atlan.com`.

> 💡 A token reads and writes only what the personas attached to it allow. An empty search result can mean the token has no access, not that there are no assets.

## Step 2: Connect the integration to your project

1. In the project sidebar, open **Data & integrations → Explore**. Select the **Atlan** card.
2. Paste your Atlan address into **Base URL** and the token into **API key**.
3. Select **Connect** to save the connection. Enable the saved connection in the app that will use it.

If the **Atlan** card is missing, ask your administrator whether your deployment supports Atlan.

In the app’s thread, ask the agent to use the saved connection to look up a familiar catalog asset. Check its name, owner and lineage against Atlan before building a catalog view.

## Step 3: Notes

* **Keep your token secure:** Never expose your Atlan API token in client-side code.
* **Scope the token:** Attach only the personas the app needs. A read-only persona is enough for search and lineage pages.
* **Cache results:** Catalog searches can be slow on large workspaces. Store results rather than searching again on every page load.
