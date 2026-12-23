---
tags: Data Infrastructure
description: Query BigQuery datasets with a Google Cloud service account.
---

# BigQuery

In **Data & integrations → Explore**, choose **BigQuery**. Enter the billing project in **Project ID** and the service account key JSON in **Credentials json**. Grant the service account BigQuery Job User on the query project and BigQuery Data Viewer on the datasets it should read. Set the optional **Dataset** if the app uses unqualified table names, then select **Connect**.

Where [Data Explorer](/docs/ai/features/data-explorer/#read-and-change-records) is available, use **Explorer** to choose a dataset and inspect a table’s schema. BigQuery rows are read-only in **Explorer**. Use **SQL editor** to read a few columns from a known table. Queries run and are billed in the configured project. If tables are missing, check the service account's dataset access.

Enable the saved connection in the app. In the app’s thread, name the connection and table when you ask the agent to build a report.
