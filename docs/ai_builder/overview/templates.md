# Templates

Templates give you a working starting point that you can adapt with prompts or direct code edits.

```python exec
import reflex as rx
```

## Use a Template

```python eval notest
rx.image(
    src="https://web.reflex-assets.dev/docs-preview/ai-builder/platform/templates.webp",
    alt="Template gallery in Reflex Build",
    class_name="rounded-md h-auto mb-4",
    border=f"0.81px solid {rx.color('slate', 5)}",
)
```

1. Open the [template gallery](https://build.reflex.dev/templates).
2. Review the available templates and select **Use template**.
3. Open the copied app and prompt the agent to replace the template's sample content and data.

Choose a template whose structure is close to your intended app. It is usually faster to change content, styling, and one or two workflows than to reshape an unrelated template.

Open a template's details to explore related templates without returning to the full gallery. This is useful when the first result has the right use case but the wrong layout or visual style.

## Save an App as a Template

If your role allows it, open **+** in the thread workspace, choose **App settings**, and use **Save as template**. Give the template a clear name and description so teammates understand when to use it.

Before saving, remove credentials, personal data, and app-specific content. Keep representative sample data and instructions that make the starting point easy to understand.

## Team Templates

```python eval notest
rx.image(
    src="https://web.reflex-assets.dev/docs-preview/ai-builder/platform/templates_project.webp",
    alt="Templates shared with a Reflex project",
    class_name="rounded-md h-auto mb-4",
    border=f"0.81px solid {rx.color('slate', 5)}",
)
```

```python eval notest
rx.image(
    src="https://web.reflex-assets.dev/docs-preview/organization/templates/organization_templates.webp",
    alt="Templates shared across a Reflex organization",
    class_name="rounded-md h-auto mb-4",
    border=f"0.81px solid {rx.color('slate', 5)}",
)
```

Templates can be shared at the project or organization level:

- To manage templates available to a project, open **Search** and choose **Project templates**.
- To manage templates shared across the organization, open **Search** and choose **Organization templates**.
- Start new apps from team templates in **Templates**.

Access to create or manage shared templates depends on your organization and project role.
