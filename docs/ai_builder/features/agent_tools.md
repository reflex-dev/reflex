---
tags: Platform
description: Use a thread to check information, analyze company data with Python, or generate a visual for an app.
---

# Agent Tools

In a [thread](/docs/ai/features/apps-and-threads/), the agent can search the web, run Python, and generate images. Watch the activity in the thread to see which tools it uses. You can ask for an analysis and then decide whether to turn it into an app or [automation](/docs/ai/features/workflows/).

For MCP and Reflex Agent Skills used by local coding assistants outside the thread, see [Agent Toolkit](/docs/ai/features/agent-toolkit/).

## Web Search

The agent can search the web when a request needs current information, package documentation, or external implementation details. Follow the search activity in the thread.

Tell the agent which sources to check.

```text prompt
Check the current Stripe Python SDK documentation and use the supported Checkout Session flow. Do not use an unofficial package.
```

Open the official documentation and check that the example matches the SDK version listed in the app's `pyproject.toml`.

## Run Python

The agent can run Python to answer a question or check an implementation.

- Check a script or calculation before adding it to the app.
- Inspect and transform sample data.
- Verify that a package imports successfully.
- Reproduce an error or validate a proposed fix.
- Run tests and other project commands.

For example, ask the agent to check a calculation against your [sample delivery data](/docs/platform/connect-data/).

```text prompt
Use Python to count late orders by supplier. Apply the Delivery target rule from project knowledge and show the IDs you counted. List open orders separately.
```

With the sample rule, only PO-102 counts as late. If you need that calculation in a dashboard, ask the agent to add it to the app and test PO-103, which arrived within the one-day allowance.

## Generate Images

Ask the agent to generate an image when the app needs an original illustration, background, placeholder, or other visual asset. Generated images appear alongside the conversation and app changes.

Describe the intended use, composition, and constraints:

```text prompt
Generate a wide, abstract hero background for a financial dashboard. Use navy and teal, leave the left third visually quiet for heading text, and do not add words, logos, or interface elements.
```

After generation:

1. Review the image at its intended size in **Preview**.
2. Confirm that text remains legible over it.
3. Check mobile cropping and loading behavior.
4. Ask for a focused revision if the composition or style is wrong.

To provide an existing image as design context instead, see [Images and Attachments](/docs/ai/features/image-as-prompt/).

## Security and Privacy

- Do not put passwords, API keys, private tokens, or production credentials in a prompt.
- Use [Secrets](/docs/ai/features/secrets/) or an integration form for credentials.
- Keep private company data out of web search queries.
- Review generated assets and third-party information before publishing them.

## Related

- [Generation Controls & Collaboration](/docs/ai/features/generation-controls/)
- [Install External Packages](/docs/ai/features/installing-external-packages/)
- [Add Integrations](/docs/ai/features/integration-shortcut/)
- [Secrets](/docs/ai/features/secrets/)
