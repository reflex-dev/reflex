# Agent Toolkit

Agent Toolkit helps you set up an external coding assistant for Reflex development. In the project switcher, open **Developer tools** and choose **Agent toolkit**. Choose your client under **MCP** for connection instructions, or open **Skills** for Claude Code, Cursor, CLI, and manual installation options.

````md guide-cards book-open plug terminal messages-square
[Docs for Agents](https://reflex.dev/docs/llms.txt)

Find Markdown pages in the documentation index.

[MCP](/docs/ai/integrations/mcp-overview/)

Let your assistant look up docs and component details.

[Skills](/docs/ai/integrations/skills/)

Install instructions for setting up and running a Reflex app.

[Threads](/docs/ai/overview/what-is-reflex-build/)

Ask about company data or create apps and automations.
````

## Choose your setup

The public documentation and `llms.txt` are available without an API key. Choose the tools your assistant needs.

- For local app development, use Python 3.11 or newer and a project virtual environment.
- For current documentation context, give the assistant Markdown docs or `llms.txt`.
- For a large or multi-page app, start with [Scaling State](/docs/state-structure/scaling-state/), [Project Structure (Advanced)](/docs/advanced-onboarding/code-structure/), and [State Structure](/docs/state-structure/overview/).
- For structured tool access, use the Reflex MCP integration.
- For repeatable agent behavior, install Reflex Agent Skills.
- To ask questions about project data or build an app in the browser, open **Threads**.

## Reflex Docs for Agents

You can give your assistant current Reflex documentation in a few ways, whether it reads Markdown directly or queries the docs over MCP. Each tab below covers one approach and when to reach for it.

````md guide-tabs Documentation formats
### Markdown Pages

Every docs page has a Markdown version that agents can read directly. Add `.md` to the docs path:

```text
https://reflex.dev/docs/ai/integrations/agent-toolkit.md
```

Use this when an agent needs one focused page.

For architecture work in a large or multi-page app, send the agent directly to the [Scaling State Markdown page](https://reflex.dev/docs/state-structure/scaling-state.md). It links the State ownership decisions to the advanced project-structure and State-structure guidance.


### llms.txt

Use the generated docs index when an agent needs a broad map of Reflex docs:

```text
https://reflex.dev/llms.txt
```

The index groups docs by section and links to agent-friendly Markdown assets.

### MCP

Use MCP when your editor or agent can call tools for structured documentation and component lookup:

```text
https://build.reflex.dev/mcp
```

See the [MCP overview](/docs/ai/integrations/mcp-overview/) and [MCP installation](/docs/ai/integrations/mcp-installation/) guides for details.
````

## Reflex MCP

The Reflex MCP integration gives supported AI tools structured access to Reflex framework docs and component information. Use it when your assistant can connect to an MCP server and benefit from tool-assisted lookup while editing code.

````md guide-callout note
### Enterprise access

The hosted Reflex MCP server requires an Enterprise organization. [Book a demo](https://reflex.dev/pricing/) to discuss access.
````

## Reflex Agent Skills

Reflex Agent Skills are local instruction packs that teach AI assistants how to work with Reflex projects. They cover:

- Current Reflex docs and concept lookup.
- Python environment setup for Reflex projects.
- How to compile, run, restart, and debug Reflex apps.

Install the skill pack from the [reflex-dev/agent-skills](https://github.com/reflex-dev/agent-skills) repository, or follow the [Skills installation guide](/docs/ai/integrations/skills/).

```bash
npx skills add reflex-dev/agent-skills
```

## Quick Start Prompts

Copy a prompt into your local coding assistant. For an existing app, include the change you want or the error you see.

````md guide-tabs Local coding assistant tasks
### New App

```text
Create a new Reflex app. Use current Reflex documentation, set up a Python 3.11+ virtual environment, initialize the project, and validate it with reflex compile --dry before handing it back.
```

### Existing App

```text
Work on this existing Reflex app. First inspect the project structure and current dependencies. Use Reflex docs for current APIs, make the requested change, then run reflex compile --dry or the project's existing test command.
```

### Large App

```text
Plan or refactor this large, multi-page Reflex app. Before changing code, read the current Scaling State, Project Structure (Advanced), and State Structure guides. Map page and feature ownership plus cross-State dependencies, choose boundaries using those guides, make the smallest coherent change, and validate it with reflex compile --dry and the project's tests.
```


### Debugging

```text
Debug this Reflex app. Read the error and relevant logs, identify whether the failure is in imports, state, event handlers, routing, components, or runtime setup, then apply the smallest fix and re-run validation.
```
````

## Work in a thread

In Reflex, start a thread to ask a question about company data or create an app or automation. You can review the answer, refine the request, and test changes in the same thread.

Start with [How Threads Work](/docs/ai/overview/what-is-reflex-build/), then use MCP and Skills when you want your local assistant to keep working with the same Reflex concepts.

## Recommended Validation

Ask your assistant to validate Reflex changes before it hands work back:

```bash
reflex compile --dry
```

For running apps, pair that with the process-management skill from Reflex Agent Skills so the assistant restarts only the server process it owns.
