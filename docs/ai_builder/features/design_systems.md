# Design Systems

Design Systems give Reflex reusable visual guidelines for every app in a project. Define colors, typography, spacing, component styles, and other brand rules once, then let the agent apply them as it creates and updates your apps.

## Create a design system

1. Under **Resources** in the project sidebar, open **Design systems** and select **Create design system**.
2. Import a public website URL, choose **Upload a brand file** for a PDF, PNG, or JPG, or **Start from scratch**. To use a preset, open a card marked **Preset** on the design systems page and save your own copy.

````md guide-frame 566
![Import a website, upload a brand file or start a design system from scratch.](/docs/platform-guides/new-design.png)

Start with your website, an existing brand file, or a blank design system.
````

Check each section before saving.

- **Brand** shows the name, icon, and optional logo.
- **Appearance** lets you adjust light and dark palettes, the main font, and corners. Check text contrast in the preview.
- **Review** lets you edit the written guidelines and choose whether new apps use this design system by default.

Select **Create design system** to save it.

For example, a team building operations tools might specify that every status has a text label as well as a color, and that dense tables use the compact spacing in its reference app.

## Choose a default

Open a design system from **Design systems** in the project sidebar and enable **Use by default** for new apps. You can also choose a design system in the prompt options when starting an app.

Where organization design systems are enabled, open **Design systems** in organization settings to create one for every project. **Organization default** applies to new apps in projects without a default of their own. Changing the default leaves existing apps with their selected design systems.

To share an existing project system, open its actions and choose **Move to organization** where offered. Organization admins can edit the shared system. Apps already using it keep their copy.

You can still describe page-specific requirements in a prompt.

```text prompt copy-only
Use the active design system, but make this checkout page more compact and reserve the accent color for the final purchase action.
```

## Edit or delete a design system

From **Design systems** in the project sidebar, open a saved design system.

- Select **Edit** to reopen its **Brand**, **Appearance**, and **Review** steps, where you can change its name or update the Markdown instructions that the agent follows.
- Open **More actions** and select **Delete** to remove it from the project.

Editing the Markdown is useful when you need exact tokens or component rules:

```markdown
## Buttons

- Primary buttons use `#0F62FE` with white text.
- Use a 4 px corner radius.
- Button labels use 14 px semibold text.
- Destructive actions use `#DA1E28`.
```

## Best Practices

- Give each design system a descriptive name, such as `Marketing Site` or `Internal Admin Tools`.
- Describe concrete choices such as colors, typefaces, spacing, borders, and component behavior instead of asking for a design that is only "modern" or "clean."
- Use a public, visually representative page when supplying a reference website.
- Upload a focused brand guide or screenshot that clearly shows the styles you want the agent to reproduce.
- Review the saved Markdown and add any non-negotiable accessibility or brand requirements.
- Keep one design system active while building a consistent group of apps, and switch it when the project needs a different visual direction.
