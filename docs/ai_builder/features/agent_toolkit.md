# Agent Toolkit

The **Agent Toolkit** brings together the current Reflex documentation, the hosted Reflex MCP server, and Reflex Agent Skills so local coding assistants can work with the same guidance as Reflex.

Agent Toolkit configures assistants that run outside Reflex. For web search, Python execution, and image generation in a thread, see [Agent Tools](/docs/ai/features/agent-tools/).

Open the project switcher at the top of the sidebar and select **Developer tools**. On **Agent toolkit**, choose your coding assistant to see its setup instructions.

````md guide-frame 960
![Agent toolkit with MCP connection instructions for Claude Code and other coding assistants.](/docs/platform-guides/setup.png)

Choose your coding assistant to see its MCP connection instructions.
````

````md guide-callout note
### Enterprise access

The hosted Reflex MCP server currently requires an Enterprise organization. [Contact the Reflex team](https://reflex.dev/pricing/) if the MCP connection is unavailable for your organization.
````

## MCP

Connect an MCP-compatible assistant to:

```text
https://build.reflex.dev/mcp
```

The page provides client-specific instructions for Claude Code, Claude Desktop, Codex, Cursor, Gemini CLI, GitHub Copilot, OpenCode, and Windsurf. Authentication opens in your browser when the client first connects.

See [MCP installation](/docs/ai/integrations/mcp-installation/) for the commands and configuration for each client.

## Reflex Agent Skills

Skills add reusable Reflex instructions to a local coding assistant. The Agent Toolkit shows the recommended installation method for supported tools and a manual `AGENTS.md` option.

Use MCP for current structured documentation and component context. Use Skills for repeatable setup, development, validation, and debugging behavior. They can be used together.

For the full setup instructions, see the [Agent Toolkit guide](/docs/ai/integrations/agent-toolkit/).
