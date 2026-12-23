# Prompting Best Practices

Start with the question you need answered. Name the data the agent should use and explain any terms that have a specific meaning at your company.

## Check an answer before building on it

```text prompt
Using the April delivery records and the target in project knowledge, which orders arrived late? Show the order IDs, dates, and rule you applied. List open orders separately.
```

With the [sample delivery data](/docs/platform/connect-data/), PO-102 arrived three days late. PO-103 arrived one day after the promised date and falls within the allowance. PO-104 has no delivery date and belongs in the open list. If an answer groups those three orders together, ask which date and rule the agent used. Add any missing rule to [Knowledge](/docs/ai/features/knowledge/).

Try a follow-up such as “Which orders would change categories if we removed the one-day allowance?” If the team needs a reusable tool, ask for an app or an [automation](/docs/ai/features/workflows/) and use those same records to check it.

## Plan the First Version of an App

Describe a first version that you can test.

- The app's primary user and goal.
- The first page or interaction that must work.
- The data that page needs.
- Which actions the user needs and which can wait.
- Any visual references or design rules.

For example, start with a report that filters late orders by supplier. Select Alder and verify that PO-102 appears. Select Birch and verify that the late list is empty. Only then add an export or email action.

## Write Outcome-Oriented Prompts

State the desired behavior, important components, data, and constraints. Replace subjective language with details the agent can verify.

```diff
- Build a nice admin dashboard.
+ Create a responsive admin dashboard with a collapsible left navigation,
+ four summary cards, and a searchable user table. Use compact spacing and
+ large rounded corners. Preserve the existing color palette.
```

When correcting a result, identify what should stay and what should change:

```diff
- Fix the sidebar.
+ Keep the current navigation items and colors. Make the sidebar collapsible,
+ preserve the selected item after navigation, and use a drawer below 768 px.
```

## Build in Focused Steps

A useful sequence is:

1. Create the layout and navigation.
2. Add the primary components and sample data.
3. Implement state and user interactions.
4. Connect real data or external services.
5. Add validation, empty states, loading states, and error handling.
6. Test the main task and polish the interface.

Review **Preview** after every meaningful step. Use **Suggest edits** to draw on a specific UI area, add a comment, and select **Add to prompt**. Review the staged screenshot and instructions in the composer, then send them to the agent. When something is unclear, ask the agent to summarize what changed, then verify the affected behavior in the preview.

If the agent is already working, queue a short follow-up only when it adds a clear constraint. For a change in direction, wait for the current step, review it, and send one consolidated request. See [Generation Controls & Collaboration](/docs/ai/features/generation-controls/).

## Use Images as References

Attach screenshots, wireframes, or annotated sketches when visual structure matters. Explain what to copy, what to ignore, and which existing styles must remain. See [Images and Attachments](/docs/ai/features/image-as-prompt/) for a complete example and current upload guidance.

When you need an original visual instead of a reference, ask the agent to generate it and specify its composition, intended size, and where text will appear. See [Agent Tools](/docs/ai/features/agent-tools/).

## Choose Effort and Planning

In **Threads**, open the effort control (shown as **Auto** by default) beside the prompt to set how much reasoning the agent uses and whether to **Plan first**.

- Keep **Effort** on **Auto** for most work. Use a higher setting for complex, cross-cutting tasks and a lower setting for small, well-defined edits.
- Keep **Plan first** on **Auto** unless you want to require a plan for a complex task or skip planning for a small change.

Higher effort can improve difficult tasks, but it can also take longer. A precise prompt is still more important than the setting.

## Store Reusable Instructions in Knowledge

Use **Knowledge** for guidance that should apply beyond one prompt:

- Add project-wide conventions to project knowledge.
- For rules specific to one app, open it under **Apps**, choose **Settings**, then select **Edit** beside **App instructions** in **Knowledge**.
- Use a design system for reusable visual tokens and component guidance.

Keep these instructions concrete and remove rules that no longer apply. See [Knowledge](/docs/ai/features/knowledge/) for details.

## Connect and Test Deliberately

Add an integration before asking the agent to build against it, and describe the intended data flow. Store credentials in the integration or [Secrets](/docs/ai/features/secrets/) rather than in prompts or source code.

Create browser tests for the tasks users depend on and unit tests for isolated logic. After a major change, rerun the affected tests and manually check the most important path in **Preview**.

## Before You Ship

- Verify the main task with realistic data.
- Check loading, empty, error, and validation states.
- Test the pages at desktop and mobile widths.
- Confirm secrets and credentials are not exposed.
- Review app visibility before sharing.
- Copy or download the app before a large experimental change.
