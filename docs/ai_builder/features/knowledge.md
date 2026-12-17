# Knowledge

Use project knowledge for definitions your team shares across threads. Put company-wide rules in [organization knowledge](#organization-context) and instructions for one app in [app instructions](#app-instructions).

## Project Knowledge

For example, define what your team means by a late delivery. You need the project Editor role or higher to change project knowledge.

1. Open **Knowledge** under **Resources** in the project sidebar. Select **Add knowledge**.
2. Enter `Delivery target` as the **Title**. Choose **Definitions & rules** for **Type**. You can add a **Category** and list **Aliases** such as `delivery SLA`, one per line.
3. In **Content**, enter the rule below and select **Add knowledge**.

```text
Count each order once, in the month it was promised.
A delivery is late when it arrives more than one calendar day after
the promised date. Report orders without a delivery date separately
as open orders.
```

Turn on **Auto-enable** to include this entry automatically when the agent generates apps. To check the rule against real rows, [start a thread with the sample deliveries](/docs/platform/first-thread/#ask-about-your-data).

````md guide-frame 960
![Delivery target listed in project Knowledge with Auto-enable turned on.](/docs/platform-guides/knowledge.png)

Check that Auto-enable is on for the Delivery target rule.
````

To update a rule, open the entry’s **…** menu, choose **Edit** and select **Save changes**. To review a change, open **History** from the same menu. **Revert** saves the selected revision as a new version and keeps the previous revisions.

## App Instructions

To update the app's main version, open **Apps**, select the app, and choose **Settings**. Under **Knowledge**, find **App instructions** and select **Edit**. Enter your instructions and select **Save**.

To try a change in a thread first, open **+** in the app workspace and select **Knowledge**. When you leave the instructions field, the change saves to the thread's branch.

For example, give the agent a few rules specific to this app.

```text
Use "workspace" instead of "tenant" in user-facing copy.
Keep state transformations in State methods rather than UI components.
Every data table must include loading, empty, and error states.
```

Keep instructions short and remove outdated rules when the app changes.

## Design Systems

Use a [design system](/docs/ai/features/design-systems/) for reusable visual guidance such as color tokens, typography, spacing, and component patterns. Keep behavior and architecture rules in Knowledge so each source of context has a clear purpose.

## Organization context

In organization settings, open **Knowledge** and select **Add context**. Give the record a title and type, add aliases when a team uses several names for the same thing, and enter the content. For example, define what “active customer” means and which system owns that field. Records here apply to every app built in every project in the organization. A project's own style guide or theme takes precedence over the organization's.

To share an existing project entry, open its menu and choose **Move to organization** if available. This moves the entry and makes it apply across projects. Review the content for project-specific details first. Keep credentials in [Secrets](/docs/ai/features/secrets/).
