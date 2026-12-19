# Copy App

Copying creates an independent app from an existing Reflex app. Use it to try a significant change without altering the original or to reuse a working starting point.

## Copy an App

1. **Open the source app’s settings**
   In the source thread, open **+** → **App settings**. Under **Copies & exports**, select **Copy** in the **Fork app** row.
2. **Name the copy**
   Enter a name and choose the visibility if available. Only the creator can copy an **Only me** app, and its copy stays private.
3. **Create the new app**
   Select **Create copy** and wait for the new app to open.

````md guide-frame 512
![Create a copy with the name Supplier report sandbox and visibility set to Private.](/docs/platform-guides/editor-copy.png)

Check the copy’s name and visibility before you create it.
````

Confirm the new name in **App settings** before making changes. The copy has its own source files. Changes to them leave the original app unchanged. Check which databases and services the copy uses before testing changes that write to external systems. Before sharing or publishing the copy, review its integrations, secrets, and visibility.

````md guide-accordion
### Why is Copy missing?

Check that the thread contains code for a single app. A thread that works on several apps cannot be copied as a unit. Open a thread for the app you want and check **Copies & exports** there. For an archived thread, [restore it as a branch](/docs/ai/features/apps-and-threads/#revisit-earlier-work) first.
````
