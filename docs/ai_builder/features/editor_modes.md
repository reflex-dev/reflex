# Code and Review

Use **Suggest edits** to point out visual changes in the running app. Use **Files** to inspect or edit the generated source. After a change, return to **Preview** and test the affected behavior.

## Annotate the app with Suggest edits

Use **Suggest edits** to turn comments on the preview into a prompt.

1. At desktop width, let the current generation finish, then open the affected route in **Preview**.
2. Select **Suggest edits** and wait for the captured page to load.
3. Draw around the area you want to change and add a concise comment.
4. Add more annotations on the same route, or switch routes and annotate those pages.
5. Select **Add to prompt** to stage the annotations. Review the draft in the composer, add any further instructions, and send it.

For example, draw around the table header and write “Align the salary heading with the numbers below it. Keep the currency formatting.” Once the agent finishes, check the alignment at desktop width and use **Cycle device view** to check the narrower layout.

You need edit access to send a review. If another session is generating or holds the app's edit lock, wait until it finishes.

## Inspect or edit the source in Files

Open **+** → **Files** to browse or edit the source. To compare the source with the running app, open **Tab options** on **Preview** and choose **Split to the right** or **Split below**. Open **Files** in one pane and keep **Preview** in the other. For runtime output, open **Terminal** and switch to **Debug**.

````md guide-frame 416
![Tab options on Preview lets you split the workspace to the right or below.](/docs/platform-guides/editor-taboptions.png)

Split Preview to the right or below to keep the app visible while you work.
````

Your plan and app access determine whether the editor is writable. See [Code Workspace](/docs/ai/features/file-tree/) for editing, file operations, diffs, and file locking.

## Choose a view

- Use **Suggest edits** for feedback such as spacing, alignment, missing states, or a change to one visible component.
- Use **Files** when you need to understand the implementation, inspect a diff, or make a small source-level change.
- Use **Preview** after every meaningful change to test the affected user actions. Check loading, empty, error, and validation states at different screen widths.

## Related

- [Generation Controls & Collaboration](/docs/ai/features/generation-controls/) — guide work without overlapping requests.
- [Planning](/docs/ai/features/planning/) — review the intended work before and during generation.
- [Testing](/docs/ai/features/automated-testing/) — verify the resulting behavior.
- [Restore Checkpoint](/docs/ai/features/restore-checkpoint/) — return the app to an earlier generated state.
