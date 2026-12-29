# Logs

If an app starts but a request fails, check its runtime logs. For a deployment that fails before the app starts, go to [Deployment History and Build Output](#deployment-history-and-build-output).

## Runtime Logs in the Dashboard

Open **Apps** and select the app. For an app built in a thread, open **Observability → Logs**. For a CLI deployment, select **Logs**. You can also open [Observability](/docs/ai/app-lifecycle/observability/) from the project sidebar and select the app in **Logs**.

Use the following controls to narrow the results.

- Full-text search.
- Oldest-first or newest-first ordering.
- UTC and local timezone display.
- Time-range selection.
- Region filtering.
- Refresh while the app is running.

Start with the smallest relevant time range and region, then broaden the filters when the expected event is missing.

## Runtime Logs from the CLI

For example, to inspect the last 15 minutes of activity, use `--offset` with the number of seconds.

```bash
reflex cloud apps logs <APP_ID> --offset 900
```

The command prints up to 100 entries, newest first. In an interactive terminal, add `--follow true` to prompt for the next page. For a specific time window, pass both `--start` and `--end` as Unix timestamps. Use `--json` to retrieve the whole window without paging prompts.

## Deployment History and Build Output

Open **Production → History** for an app built in a thread, or **History** for a CLI deployment. Select a deployment ID to open its details and **Build logs** section.

List the same history from the CLI:

```text
reflex cloud apps history [OPTIONS] [APP_ID]
```

Retrieve build output for one deployment:

```text
reflex cloud apps build-logs <DEPLOYMENT_ID>
```

See [App Management](/docs/hosting/app-management/#history-and-rollback) for deployment details, notes, and rollback.
