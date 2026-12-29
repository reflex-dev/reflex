```python exec
import reflex as rx


REGIONS_DICT = {
    "ams": "Amsterdam, Netherlands",
    "arn": "Stockholm, Sweden",
    "cdg": "Paris, France",
    "dfw": "Dallas, Texas (US)",
    "ewr": "Secaucus, NJ (US)",
    "fra": "Frankfurt, Germany",
    "gru": "Sao Paulo, Brazil",
    "iad": "Ashburn, Virginia (US)",
    "jnb": "Johannesburg, South Africa",
    "lhr": "London, United Kingdom",
    "nrt": "Tokyo, Japan",
    "ord": "Chicago, Illinois (US)",
    "sjc": "San Jose, California (US)",
    "sin": "Singapore, Singapore",
    "syd": "Sydney, Australia",
    "yyz": "Toronto, Canada",
}

COUNTRIES_CODES = {
    "ams": "NL",
    "arn": "SE",
    "cdg": "FR",
    "dfw": "US",
    "ewr": "US",
    "fra": "DE",
    "gru": "BR",
    "iad": "US",
    "jnb": "ZA",
    "lhr": "GB",
    "nrt": "JP",
    "ord": "US",
    "sjc": "US",
    "sin": "SG",
    "syd": "AU",
    "yyz": "CA",
}
```

# Regions

Regions are the locations where Reflex runs your app. Add regions closer to your users to improve latency and availability.

## Manage regions

Open **Apps** and select the app.

- For an app built in a thread, open **Production**. In **Live now**, select **Manage** beside **Regions**, choose a region, and select **Add**.
- For a CLI deployment, open **Settings → Regions → Add new region**. Choose a region and number of instances, then select **Add region**.

````md guide-frame
![The Regions page for a CLI deployment shows the current region and Add new region.](/docs/platform-guides/regions.png)

Check the current region before adding another location.
````

Your organization can restrict which regions you can select. See [Policies and Limits](/docs/ai/organization/policies-and-limits/).

You can remove a region when the app has more than one. Removing it makes the app unavailable in that region.

The table lists regions for new deployments on Reflex-managed hosting. Mumbai (`bom`) and Los Angeles (`lax`) can serve existing machines but no longer accept new ones. For new machines, choose Singapore (`sin`) or San Jose (`sjc`), respectively.

For [Google Cloud](/docs/hosting/cloud-providers/), the selected connection determines the region. Check the region under **Organization settings → Cloud providers** or run `reflex cloud providers connections`.

```python eval notest
rx.el.table(
    rx.el.thead(
        rx.el.tr(
            rx.el.th(
                rx.el.div(
                    "Region",
                ),
                class_name="w-24 sm:w-1/3 px-3 sm:px-6 py-3 text-left text-sm font-semibold text-foreground text-nowrap",
            ),
            rx.el.th(
                rx.el.div(
                    "Location",
                ),
                class_name="px-3 sm:px-6 py-3 text-left text-sm font-semibold text-foreground text-nowrap",
            ),
        ),
        class_name="bg-muted",
    ),
    rx.el.tbody(
        *[
            rx.el.tr(
                rx.el.td(
                    rx.el.div(
                        region,
                        class_name="h-5 rounded-md border justify-start items-center inline-flex bg-background text-xs font-medium shrink-0 px-1.5 w-fit text-foreground border-border",
                    ),
                    class_name="px-3 sm:px-6 py-3",
                ),
                rx.el.td(
                    rx.el.div(
                        rx.el.img(
                            src=f"https://build.reflex.dev/flags/{COUNTRIES_CODES[region]}.svg",
                            alt="",
                            class_name="w-5 h-4 shrink-0 rounded-[2px]",
                        ),
                        rx.el.span(
                            REGIONS_DICT[region],
                            class_name="min-w-0 [overflow-wrap:anywhere]",
                        ),
                        class_name="flex flex-row items-center gap-2",
                    ),
                    class_name="px-3 sm:px-6 py-3 text-sm font-medium text-subtle-foreground",
                ),
                class_name="even:bg-muted odd:bg-background hover:bg-accent",
            )
            for region in REGIONS_DICT.keys()
        ],
        class_name="divide-y divide-border-subtle",
    ),
    class_name="w-full table-fixed rounded-xl overflow-hidden divide-y divide-border-subtle",
)
```

## Select regions from the CLI

Run `reflex cloud regions` to list regions, then repeat `--region` to select more than one for a Reflex-managed deployment.

```bash
reflex deploy --project <PROJECT_ID> --region sjc --region iad
```

Apps use `sjc` by default when no region is configured. The `-r` short form is also supported. CLI arguments override the corresponding value in `cloud.yml` or `pyproject.toml`; see [Cloud Configuration File](/docs/hosting/config-file/).
