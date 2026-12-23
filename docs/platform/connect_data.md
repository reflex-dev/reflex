---
title: Connect Your Data and Company Context
description: Connect a project data source, check a few records, and add company definitions so a thread can answer questions about your business.
---

# Connect your data and company context

**Which suppliers missed our delivery target in April 2026?** Give the agent the orders and your team’s definition of “late” so it can answer in a thread.

## Connect a source

1. **Check for an existing connection**
   In your [project](/docs/ai/overview/project-overview/) sidebar, open **Data & integrations → Your integrations** and look for your orders.
2. **Add a source if you need one**
   Try [four sample orders](#try-the-sample-orders) or choose a [connector](/docs/ai/integrations/overview/) in **Explore**. Read access is enough for this question.

````md guide-frame
![Explore in Data & integrations, with the search box, source filters and popular connections.](/docs/platform-guides/data.png)

Use Explore to add a source or Your integrations to reuse an existing connection.
````

## Try the sample orders

````md guide-download
[Download deliveries.csv](/docs/platform-guides/deliveries.csv)
````

1. **Open the file uploader**
   In **Explore**, select **Bring your own → Files**.
2. **Upload the sample**
   Select **Choose files** and [upload `deliveries.csv`](/docs/ai/features/data-explorer/#upload-a-reusable-file) on its own. Files uploaded together share access settings.

## Check the records

1. **Preview the four orders**
   Open **Your integrations → Uploaded file → deliveries.csv** and select **Preview**.
2. **Compare the promised and actual dates**
   PO-103 arrived one day after its promised date. PO-104 has no `delivered_date`. Your rule needs to cover both cases.

````md guide-frame
![Preview of deliveries.csv with four orders. The delivery date for PO-104 is blank.](/docs/platform-guides/file.png)

Look for four orders and a blank delivery date on PO-104.
````

````md guide-callout tip
### Using your own data?

[Check a few records](/docs/ai/features/data-explorer/#read-and-change-records) to see what a blank date means and whether each row represents an order or a line item.
````

## Add the definition your team uses

1. **Add project knowledge**
   In the project sidebar, select **Knowledge → Add knowledge**.
2. **Name the rule**
   Enter `Delivery target` in **Title** and choose **Definitions & rules** for **Type**. Add `delivery SLA` under **Aliases** if your team uses that name.
3. **Save the definition**
   Paste the rule below into **Content** and select **Add knowledge**. Check that **Auto-enable** is on for the entry.

```text
Count each order once, in the month it was promised.
A delivery is late when it arrives more than one calendar day after
the promised date. Report orders without a delivery date separately
as open orders.
```

````md guide-frame 520
![Delivery target entered as a Definitions & rules record in Add project knowledge.](/docs/platform-guides/add-knowledge.png)

Turn on Auto-enable to include the rule when the agent generates apps in this project.
````

Use [organization knowledge](/docs/ai/features/knowledge/#organization-context) for company-wide definitions and [app instructions](/docs/ai/features/knowledge/#app-instructions) for rules specific to one app.

````md guide-card messages-square
[Start your first thread](/docs/platform/first-thread/)

Use the orders and your saved rule to find out which suppliers missed the target.
````
