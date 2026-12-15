# Knowledge

Knowledge gives the agent reusable context that should guide more than one prompt. Reflex Build separates project-wide knowledge from instructions that apply only to the current app.

```python exec
import reflex as rx
```

## Project Knowledge

```python eval notest
rx.image(
    src="https://web.reflex-assets.dev/docs-preview/ai-builder/platform/knowledge_project.webp",
    alt="Project Knowledge entries and their automatic enablement state",
    class_name="rounded-md h-auto mb-4",
    border=f"0.81px solid {rx.color('slate', 5)}",
)
```

Use project knowledge for guidance shared by apps in the same project, such as:

- Product terminology and audience.
- Organization-wide architecture or security rules.
- Shared data concepts and naming conventions.
- Links or references that every app team should use.

You can manage project knowledge from **Knowledge** in the project sidebar or follow the project-knowledge link in the app's Knowledge panel.

## App Instructions

In the workspace, open **+** and select **Knowledge** for the app. Add instructions that should apply only to the current app, such as:

```text
Use "workspace" instead of "tenant" in user-facing copy.
Keep state transformations in State methods rather than UI components.
Every data table must include loading, empty, and error states.
```

App instructions save when you select another control. Keep them short, specific, and current; contradictory or obsolete instructions make generation less predictable.

## Design Systems

Use a design system for reusable visual guidance such as color tokens, typography, spacing, and component patterns. Keep behavior and architecture rules in Knowledge so each source of context has a clear purpose.

## Organization context

In organization settings, open **Context** and select **Add context**. Give the record a title and type, add aliases when a team uses several names for the same thing, and enter the content. For example, define what “active customer” means and which system owns that field. Records here apply to every app built in every project in the organization. A project's own style guide or theme takes precedence over the organization's.

For narrower guidance, add a project knowledge entry with its title, type, optional aliases and content. Choose its automatic enablement according to which apps should use it. Keep credentials in [Secrets](/docs/ai/features/secrets/).
