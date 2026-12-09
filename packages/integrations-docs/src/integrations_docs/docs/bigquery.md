---
tags: Data Infrastructure
description: Query BigQuery datasets with a Google Cloud service account.
---

# BigQuery

In **Data & integrations → Explore**, choose **BigQuery**. Enter the billing project in `BIGQUERY_PROJECT_ID` and the service account key JSON in the credential field. Grant the service account BigQuery Job User on the query project and BigQuery Data Viewer on the datasets it should read. Set the optional default dataset if the app uses unqualified table names.

Open **Explorer** to choose a dataset and inspect a table's schema. Use **SQL editor** to read a few columns from a known table. Queries run and are billed in the configured project. If tables are missing, check the service account's dataset access. Attach the connection before asking the builder to add a report to the app.
