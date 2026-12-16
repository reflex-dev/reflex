---
tags: Organization
description: Review AI plan and Cloud resource usage across projects, members, apps, and time ranges.
---

# Usage

Open **Organization settings → Usage**. Choose **AI** to investigate plan usage from a thread or **Cloud** to check the resources a published app uses. For example, when a team reports a spike after a release, compare the app's CPU and memory around the release time with its deployment history.

## AI usage

Open **Organization settings → Usage → AI** to check how much of the plan your organization has used. Select **All projects** or a specific project and choose the time range you want to investigate.

**Plan usage** shows the cumulative percentage of your plan used over that period. Compare the member series to see when usage changed.

On plans with an allowance, **Where your usage went** lists charges for the current billing period. Use **Date**, **Description**, and **Thread** to find the work behind a charge. The organization-wide view also shows **Member**. If you only have access to your own charges, the table shows your activity.

## Cloud usage

Open **Organization settings → Usage → Cloud** to review resource consumption for deployed apps. Use the project and app filters to narrow the charts.

Compare both charts over the same period.

- **Memory**: RAM usage for app instances over the displayed time period.
- **CPU**: processor usage for app instances over the displayed time period.

````md guide-callout tip
### Check the time range before investigating an empty chart

An empty chart can mean there was no usage for the selected project, app, or period. Confirm that the app was running during that window in [deployment history](/docs/hosting/app-management/#history-and-rollback). Check the filters before assuming the deployment has a problem.
````

## Investigating unexpected usage

1. Confirm the selected organization, project, and date range.
2. For AI usage, compare the member series and inspect the detailed event table.
3. For Cloud usage, narrow the view to one app and compare CPU with memory.
4. Check the [project audit log](/docs/ai/organization/audit-logs/) for related changes.
5. Review [billing](/docs/hosting/billing/) when you need to understand seat and Cloud compute charges.

Usage data is operational and billing-sensitive. Share screenshots only after removing member identities, customer data, and project names that are not approved for publication.
