---
tags: Platform
description: Provision a managed PostgreSQL database, browse and edit its tables, and share it with another app in the project.
---

# Managed Database

Use a managed PostgreSQL database when an app needs to store its own records. For example, a delivery dashboard could keep the team's follow-up notes in its own database while reading order dates from an existing warehouse.

## Provision a database

Where managed databases are available, ask the agent in a thread to add persistent storage to the app. To provision a database yourself, follow these steps.

1. Open **Data & integrations** in the project sidebar and select **Your integrations**.
2. Filter by **Databases**, then choose the app under **Browse by app**.
3. Select **Provision database**. Tables appear after a build defines models and applies its migrations.

If the app already has a database integration or a database URL in its secrets, manage that connection in **Data & integrations** or **Secrets**. To inspect an external data source, see [Data Explorer](/docs/ai/features/data-explorer/).

## Inspect a table

Open the app's database from **Data & integrations → Your integrations**, check the selected **Environment** if the app has a development branch, and choose **Tables**. Open a table to see its rows. **Search this page** filters the rows on the current page. Use the page controls to inspect more records. **Export CSV** downloads one table, up to 2,000 rows. A larger table downloads as `<table>.partial.csv` with a warning. **Import CSV** loads up to 5,000 rows where your role permits. Adding, editing, or deleting a row writes directly to the selected database.

Where a development branch exists, **Development** is the database the preview builds against. **Production** holds the app's live data. These are database branches. Adding a publishing stage does not create another managed database. Published environments use the app's managed database connection and pick up a changed connection secret on their next deployment. The connection string grants access to its database branch. Store it as a secret if you use it outside Reflex.

## Share a database with another app

On an app without a database, choose **Or use the database of another app in this project**, select the owner app, and confirm **Use database**. Both apps can read and write the shared tables. Make schema changes in the owner app. Its database view lists the other apps using it. To stop using the shared database from a borrowing app, select **Disconnect** there.

## Reset or remove data

Read the confirmation to check which database the action targets. A development reset discards development rows and recreates the schema from migrations.

````md guide-callout warning
### A reset without a development branch deletes production data

On an app without a development branch, a reset discards every row in the database. Export data you intend to keep first.
````

````md guide-callout warning
### Deleting a database cannot be undone

**Delete database** removes the database, its tables, and its connection secrets. An app that depends on it breaks until a new database is provisioned.
````

Delete the database from the **Managed database** section on the app page under **Apps**. Inside a thread, deletion is refused once the database is merged into the app's main version or while other threads are working on the app. If the database view shows **Also used by**, deletion is refused until you select **Disconnect** in each of those apps.
