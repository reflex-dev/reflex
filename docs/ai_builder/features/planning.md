# Planning

The **Plan** view turns a large prompt into an implementation plan that can be reviewed and adjusted while the agent works.

## Choose When to Plan

Beside the prompt, open the effort control. It shows **Auto** by default. Under **Plan first**, choose how the agent should start.

- **Auto** — the agent decides whether the request needs a plan.
- **Always** — create a plan before implementation.
- **Never** — start implementing without a separate plan.

````md guide-frame 352
![The effort menu with Auto, Always, and Never under Plan first.](/docs/platform-guides/editor-effort.png)

Choose Always to ask for a plan before implementation starts.
````

Use a plan for work that affects several pages, integrations, or systems. Try this request in a thread with a supplier dashboard.

```text prompt copy-only
Plan a supplier filter for the dashboard. Show how it will affect the table, chart, and exported report. Include a test for clearing the filter. Wait for my review before editing files.
```

Check that the plan covers all three outputs and that clearing the filter restores the original totals.

## Review and Adjust the Plan

Open **+** → **Plan** in the app workspace. If you see **No plan yet**, ask the agent for a plan in chat or select **Add section** to write the first section yourself. Use **Add item** to break a section into tasks.

````md guide-frame 890
![Plan opens with Add section when there is no plan yet.](/docs/platform-guides/editor-planning.png)

Add a section yourself or ask the agent to draft the plan in chat.
````

You can reorder sections, comment on a task, or ask the agent to revise the plan. If priorities change during generation, update the plan and explain the change in chat.

For a multi-page or integration-heavy request, wait until the agent produces the plan. Confirm that each section describes a concrete outcome, dependencies appear in the right order, and validation is included before implementation begins. Keep manual edits focused so the plan remains useful as a progress record.

## Review a wireframe

For a plan that includes app screens, open **Wireframe** in the Plan view. If the option is available and the plan has no draft, choose **Generate wireframe**. Review the proposed layout, select a component to edit its type or description, and check the preview again. The approval card shows whether a wireframe is attached.

Choose **Request changes** to revise the plan, or **Approve plan** to start building. Use **Detach wireframe** if you want to approve the plan without that layout. Under account settings, **Auto-accept questions and plans** lets the agent proceed with its recommendation after a short countdown unless you intervene.

## Move Between Plan and Implementation

You can keep the **Plan** view open while generation runs and move back to **Preview** without discarding the plan. When you revise a plan during generation, make the change explicit in chat as well so the agent can reconcile the latest instruction with work already in progress.

After implementation, compare the finished result in **Preview** with the plan. Send focused feedback for any task or visual detail that still needs work.
