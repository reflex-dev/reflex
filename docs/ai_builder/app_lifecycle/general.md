# General App Settings

Open **Apps**, choose the app, and select **Settings** to manage its name, Git connection, and instructions. In a thread, open **+** → **App settings** for visibility, copies, and exports.

## General Information

Edit **Name** or **Description** and select **Save**. Copy the **App ID** when support or another Reflex service asks for the exact app. To link the app's main version to a repository, use [Git repository](/docs/ai/features/connect-to-github/).

## App instructions

On the app's **Settings** tab, find **Knowledge** and select **Edit** beside **App instructions**. These instructions supplement the project's [Knowledge](/docs/ai/features/knowledge/). For a supplier dashboard, you could ask the agent to keep a link to the original purchase order on every report. Keep shared delivery rules in project knowledge so other apps and threads can use them.

## Visibility

**Visibility** controls who can see the app in Reflex. Your plan and permissions determine which options are available.

- **Only me** limits visibility to the creator and project admins. Only the creator can switch into or out of this setting.
- **Project** makes it available within the project.
- **Public** allows people outside the project to view the app in Reflex.

Review the source and sample data before making an app public. To control who can sign in to the running app, configure [app authentication](/docs/ai/features/user-authentication/).

## Reuse and Export

In the thread's **App settings**, open **Copies & exports**. Choose the action that fits your goal.

- [Save as a template](/docs/ai/overview/templates/)
- [Copy the app](/docs/ai/app-lifecycle/copy-app/)
- [Download the source](/docs/ai/app-lifecycle/download-app/)

````md guide-frame 866
![The Copies & exports section with Copy, Save as Template, and Download source code.](/docs/platform-guides/editor-exports.png)

Choose Copy for an independent app, Save as Template for reuse, or Download source code for local development.
````

If you opened another app in the same thread, you may see fewer actions. Open the app's own thread to manage its settings.

## Move or delete an app

On the app's **Settings** tab, find **Move or delete**. In the **Project** row, select **Move app** to transfer the app, its threads, and its secrets to another project in the same organization. Check access in the destination project before moving it.

**Delete app** permanently removes the app. You can also find this action under **Danger zone** in the thread's **App settings**. Check the app name and ID, and download any source you need to keep before confirming.
