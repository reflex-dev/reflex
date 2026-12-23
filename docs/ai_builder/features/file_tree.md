---
tags: DevTools
description: Browse, compare, lock, and edit generated app files in the Code workspace.
---

# Code Workspace

In a thread, select **+** and open **Files** for the app you want to edit. Use it when you need more detail than Preview or the agent's summary provides.

## Find and inspect files

Use **Search files** to find a path such as `app/app.py`. Select a file to open it. After the agent makes a change, use **Changed files** beside the search field to narrow the list. Open the diff for a file to compare the edits.

````md guide-frame 272
![The Files view includes file search, Changed files, and a tree of app files.](/docs/platform-guides/editor-filetree.png)

Use Changed files to narrow the tree to the files affected by your edits.
````

Open **+** → **Terminal** for sandbox output. Switch to **Debug** inside Terminal to inspect the debug stream.

## Edit files

Manual editing requires a plan that includes code editing and permission to edit the app.

1. Wait for the current generation to finish.
2. Open a file and make a small change, such as updating the title of a page.
3. Select **Save changes** in the editor, or press `Cmd+S` on macOS or `Ctrl+S` on Windows and Linux.
4. Check that the editor shows **Saved**. Open the affected route in **Preview** and confirm the new title appears.

Saving a file updates the thread's working copy. When you are ready to share the change, use **Save** in the thread header to [review and save it to main](/docs/ai/features/apps-and-threads/#review-and-save).

Depending on your access, the file tree also lets you create, rename, delete, and upload files. These operations change the app source, so check the selected path before confirming them.

## Lock files

Right-click a file in the tree and choose **Lock file** to keep the agent from changing it during later generations. Right-click it again and choose **Unlock file** to allow changes.

````md guide-frame 706
![The context menu on app.py with Lock file highlighted.](/docs/platform-guides/editor-locks.png)

Open the file’s context menu to lock it before asking the agent for more changes.
````

Use locks sparingly. A lock can prevent the agent from completing a change that depends on that file, so unlock it when the protected implementation no longer needs to be preserved.

For work outside the thread, [connect the app to Git](/docs/ai/features/connect-to-github/) or [download the app](/docs/ai/app-lifecycle/download-app/). Avoid editing the same files in two places at once.

## Related

- [Code and Review](/docs/ai/features/editor-modes/) — choose between source-level work and annotated visual feedback.
- [Generation Controls & Collaboration](/docs/ai/features/generation-controls/) — understand app edit locks and concurrent work.
- [Files](/docs/ai/files/) — attach documents and structured data to a prompt.
