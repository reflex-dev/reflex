```python exec
import reflex as rx
```

# Compute

## How compute usage works

For Reflex-managed hosting, each running instance contributes to compute usage. Check three factors when investigating an increase.

- The selected [machine size](/docs/hosting/machine-types/).
- The number of [regions](/docs/hosting/regions/) in the deployment.
- How long each instance runs.

When an idle instance sleeps, it stops accumulating runtime. The next request wakes the app. An instance that stays running continues to use compute even when nobody is visiting.

For example, two instances running for an hour each account for two hours of instance runtime, regardless of the number of visitors.

## Persistent machines

Open **Apps** and select your app. For an app built in a thread, check **Keep running when idle** in **Production → Live now**. For a CLI deployment, check **Persistent Machine** under **Settings → Scale**.

Enable the setting when you want to avoid the delay of waking a sleeping app. Check the effect on runtime after the change. On Google Cloud Run, a minimum instance count can keep instances running even with this setting off. See [Cloud Run scaling](/docs/hosting/cloud-providers/#what-runs-where).

## Monitor usage

Open **Organization settings → Usage → Cloud** to review deployment usage. Choose a project and app to narrow the charts. Select an app-region series in a chart legend to show or hide it.

See [Billing](/docs/hosting/billing/) for how compute and seats contribute to billing.
