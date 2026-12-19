---
meta_description: Find a connector, inspect your data, and give a thread or app access to the right sources.
---

# Integrations

Open **Data & integrations** in the project sidebar. Under **Your integrations**, check whether someone has already connected the source you need. Choose **Explore** to add one. Available connectors depend on your deployment.

## Choose how to connect

| What you need | Where to start |
| --- | --- |
| Ask a question about a spreadsheet | [Upload a file](/docs/ai/features/data-explorer/#upload-a-reusable-file), then choose **+ → Use project data** in a thread. |
| Query PostgreSQL, MySQL, MSSQL, or SQLite | [Connect a database](/docs/ai/integrations/database/) and check a table in **Explorer**. |
| Query a warehouse | In **Explore**, choose the connector for your warehouse, such as **Snowflake**, **BigQuery**, or **Databricks**. |
| Use a service such as GitHub or Notion | Find the service below. Choose **Connect account** if available or enter the credential on the setup form. |
| Call an internal service | [Connect an API](/docs/ai/features/data-explorer/#test-an-http-api) or [describe a custom integration](/docs/ai/features/integration-shortcut/#custom-integration). |
| Give the agent tools for a thread | [Add an MCP server](/docs/ai/features/data-explorer/#give-the-agent-tools-from-an-mcp-server) to your project. |
| Give a local coding assistant access to Reflex docs | Use the [hosted Reflex MCP server](/docs/ai/integrations/mcp-overview/). |

## Check access before sharing

1. Decide who should be able to use the connection. Where available, **Only me** limits a connection to you and your private apps.
2. Enter credentials in the connection form or [Secrets](/docs/ai/features/secrets/). Keep them out of prompts and project knowledge.
3. Open the saved connection under **Your integrations**. If [Explorer](/docs/ai/features/data-explorer/) is available, look up a record you can verify in the original source.
4. To check the connection in **Threads**, name the source and ask a question you can verify. Only enable it in an app if the running app needs access.

When you share an app that uses a personal connection, other users can act through the connected account. Where supported, have each visitor connect their own account.

````md guide-callout tip
### Check which apps use a connection

Open **Used by** before rotating credentials or changing a shared connection. Test a read in each affected app afterward.
````

## Browse integrations

```python exec
import reflex as rx
from reflex_docs.pages.integrations.integration_gallery import (
    integration_filters,
    integration_gallery,
    integration_request_form,
)
```

```python eval
rx.el.div(
    integration_filters(),
    integration_gallery(),
    integration_request_form(),
    class_name="flex flex-col size-full justify-center items-center",
)
```

```python test
def test_integration_gallery_filters(demo):
    from collections import Counter

    from reflex_docs.pages.integrations.integration_list import get_integration_path

    counts = Counter(
        entry["tags"] for item in get_integration_path() for entry in item.values()
    )
    cards = demo.get_by_role("link", name=re.compile("Learn more"))
    all_filter = demo.get_by_role("button", name="All", exact=True)
    expect(all_filter).to_have_attribute("aria-pressed", "true")
    expect(cards).to_have_count(counts.total())
    demo.get_by_role("button", name="AI", exact=True).click()
    expect(all_filter).to_have_attribute("aria-pressed", "false")
    expect(cards).to_have_count(counts["AI"])
    expect(demo.get_by_role("heading", name="OpenAI", exact=True)).to_be_visible()
    expect(demo.get_by_role("heading", name="Twilio", exact=True)).to_be_hidden()
    demo.get_by_role("button", name="Communication", exact=True).click()
    expect(cards).to_have_count(counts["Communication"])
    expect(demo.get_by_role("heading", name="Resend", exact=True)).to_be_visible()
    expect(demo.get_by_role("heading", name="Twilio", exact=True)).to_be_visible()


def test_integration_request_dialog(demo, page):
    expect(demo.get_by_text("Missing an integration?")).to_be_visible()
    demo.get_by_text("here", exact=True).click()
    dialog = page.get_by_role("dialog", name="Request Integration")
    expect(dialog).to_be_visible()
    expect(dialog.get_by_placeholder("Requested integration...")).to_be_focused()
```

<!-- faqs-start -->
<!-- faqs-visible -->

## FAQ

### Which external tools and APIs can Reflex integrate with?

Use a connector in the catalog for supported databases, model providers, identity services, and business tools. For example, an app can read GitHub issues and use an OpenAI model to group them by topic. Each connection needs access to its own service.

### Can a Reflex app combine Snowflake data with other systems?

Yes. Query Snowflake with its Python client or a configured integration, combine the results with data from another database or internal API, and assign the data needed by the UI to Reflex state. Configure access and credentials for each system.

### What if the tool I need is not in the integrations catalog?

Use a Python SDK or REST API from the app backend, or create a custom integration in Reflex. An MCP server gives the agent tools for a thread. If your deployed app needs to call the service, configure that access for the app too.

<!-- faqs-end -->
