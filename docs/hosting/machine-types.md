# Machine Types

Machine types define the CPU and RAM allocated to each app instance.

## Change the machine type

Open **Apps** and select the app.

- For an app built in a thread, open **Production**. In **Live now**, select **Change** beside **Machine**.
- For a CLI deployment, open **Settings → Scale** and select **Change VM**.

Compare the CPU and memory options, choose a machine type, and confirm with **Change VM**. Check the updated resource values and open the app to verify that it responds.

````md guide-frame
![Settings → Scale for a CLI deployment with Persistent Machine and Change VM.](/docs/platform-guides/scale.png)

Compare the CPU and memory shown here with the resources your app needs.
````

**Keep running when idle** prevents the app from sleeping between visits. In the CLI deployment's scale settings, this control is labeled **Persistent Machine**. For a Google Cloud Run deployment, the minimum instance count can keep instances running even when this setting is off.

## Use machine types from the CLI

List the machine types available to your organization:

```bash
reflex cloud vmtypes
```

Pass the selected ID with `--vmtype` when you deploy:

```bash
reflex deploy --project <PROJECT_ID> --vmtype c2m4
```

CLI arguments override the corresponding value in `cloud.yml` or `pyproject.toml`. See [Cloud Configuration File](/docs/hosting/config-file/).
