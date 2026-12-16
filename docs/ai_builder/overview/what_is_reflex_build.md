---
meta_description: Ask questions about your company data in Reflex. Use threads to explore answers, create Python apps, and set up automations or scheduled agent threads.
---

# How Threads Work

A **thread** is a conversation with an agent that can use your project's data, files, and company knowledge. Ask a question in plain language, check the answer, and follow up in the same conversation.

Use the [sample orders](/docs/platform/connect-data/) and the rule your team saved in [Knowledge](/docs/ai/features/knowledge/).

```text prompt
Which suppliers missed our delivery target in April 2026? Show the order IDs and dates you used. List open orders separately.
```

**Expected result** — Alder missed the target on PO-102. Birch’s PO-104 is still open.

## Start with a question

In the project sidebar, choose **Threads**. Name the source, the time period, and any rules that matter. If you're exploring, tell the agent to explain its findings before making changes. Try [your first thread](/docs/platform/first-thread/) with sample records.

You can leave the answer in the thread and return to it from **Recent threads**. If the question comes up again, decide how your team should use the result.

| What you need | What to ask for next |
| --- | --- |
| A closer look | “Show me the late orders for each supplier. Which ones were more than a week late?” |
| An [app](/docs/ai/overview/tutorial/) for buyers | “Make a dashboard where buyers can filter late orders by supplier and month.” |
| An [automation](/docs/ai/features/workflows/) | “Every Monday, calculate last week's late orders and prepare a report for purchasing.” |
| A [scheduled agent thread](/docs/ai/features/workflows/#schedule-an-agent-thread) | “Each Monday, investigate which suppliers have started missing their targets and explain what changed.” |

## Keep working in a thread

Use [agent tools](/docs/ai/features/agent-tools/) to explore data or research a question. For larger changes, review the [plan](/docs/ai/features/planning/) first. Use [prompting best practices](/docs/ai/overview/best-practices/) to describe what to change and what to keep.

When you create or edit an app, the agent can update its source and show a running **Preview**. Test the change, then save it to the app's main version. One thread can work on several apps. See [Apps and Threads](/docs/ai/features/apps-and-threads/) for how to review each app separately.

## Review the generated code

When you create an app, the agent generates a standard Reflex project. The project contains the Python application code, assets, dependency definitions, and Reflex configuration needed to run it.

Open **+** → **Files** in the thread to browse, search, and edit the source. You can keep developing in the thread or take the code to your own environment.

- Connect the app to GitHub or connect its project to another Git provider.
- Download the source and continue development with your own tools.
- Install Python packages when the app needs an external library.
- Use checkpoints and Git history to understand or recover earlier changes.

See [Code and Review](/docs/ai/features/editor-modes/), [Connecting to GitHub](/docs/ai/features/connect-to-github/), and [Download App](/docs/ai/app-lifecycle/download-app/) for instructions.

## Test the result

Open **+** → **Tests** for the thread's own app and describe a unit or browser test in plain language. Run one test or the full suite, inspect failures, and ask the agent to fix the underlying behavior.

For the supplier dashboard, filter by Birch in **Preview**. Confirm the open list contains PO-104 and the late list is empty. Ask for a browser test to repeat that check after future changes. See [Automated Testing](/docs/ai/features/automated-testing/).

Before deployment, a [security scan](/docs/hosting/security-scan/) can check the app source for security and logic issues.

## Connect to Your Systems

Threads can use databases, authentication providers, APIs, storage services, AI models, and other external systems.

- Use a packaged integration for a supported service.
- Create a custom integration for internal APIs, shared context, or credentials.
- Add MCP servers when the agent needs access to another tool.
- Install an ordinary Python package when no dedicated integration is required.
- Store credentials in integrations or **Secrets**. Keep them out of prompts and source code.

Only enable the services an app needs. See [Integrations](/docs/ai/features/integration-shortcut/), [Installing External Packages](/docs/ai/features/installing-external-packages/), and [Secrets](/docs/ai/features/secrets/).

## Work with Your Team

An organization contains projects, and each project contains apps. This structure keeps apps, integrations, knowledge, repositories, deployments, and access controls together for a team.

Organizations and projects support members, teams, standard and custom roles, deployment approvals, and audit logs. Developers can work in a thread or through a connected repository while using the same app source.

Start with [Organizations](/docs/ai/organization/overview/) for the hierarchy, [Project Overview](/docs/ai/overview/project-overview/) for project-level resources, and [Roles and Permissions](/docs/ai/organization/roles-and-permissions/) for access control.

## Review Every Change

Use **Preview** after every meaningful step. When feedback applies to a specific part of the interface, use **Suggest edits** to draw on the page, add comments, and send the annotations to the agent.

For larger changes, review the plan before implementation. If a result moves in the wrong direction, inspect the changed files or restore an earlier checkpoint instead of asking the agent to rebuild the entire app.

See [Planning](/docs/ai/features/planning/), [Generation Controls and Collaboration](/docs/ai/features/generation-controls/), and [Restore a Checkpoint](/docs/ai/features/restore-checkpoint/).

## Publish an app

To publish from a thread, save the change to main and open **+** → **Publishing**. For apps created in threads, open **Apps** and select the app’s **Production** tab. You can also deploy from the command line or follow the cloud and self-hosting guides. After deployment, you can monitor status and logs, manage domains and settings, review deployment history, and roll back when necessary.

See [Deploy an App](/docs/ai/app-lifecycle/deploy-app/), [Manage a Deployed App](/docs/hosting/app-management/), and [Cloud Providers](/docs/hosting/cloud-providers/).

<!-- faqs-start -->
<!-- faqs-visible -->

## FAQ

### Do I have to create an app to use a thread?

No. You can ask about a company policy, explore records, or compare two reports and finish with the answer in the thread.

### Can I change an existing app?

Yes. If the app supports drafts and you can edit the app and create threads, open it under **Apps** and select **Start a change** to work from its main version. You can also reopen a thread to continue unfinished work.

### When should I start a new thread?

Reopen a thread when the previous question, files, or pending changes matter. Start a new one for an independent question or a separate change to an app.

<!-- faqs-end -->
