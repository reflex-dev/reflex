# Skills

Reflex Agent Skills give AI coding assistants up-to-date guidance for building Reflex applications. They package Reflex-specific knowledge, setup steps, and process-management instructions into reusable `SKILL.md` files that agents can load when the conversation or codebase calls for them.

The skills are maintained in the [reflex-dev/agent-skills](https://github.com/reflex-dev/agent-skills) repository and are designed for agents that support the Agent Skills standard, including Claude Code, Cursor, OpenCode, OpenAI Codex, and Pi.

````md guide-cards book-open package terminal plug
[Docs](#docs)

Look up guidance on state, components, routing and styling.

[Setup](#setup)

Create a Python environment and initialize a project.

[Process](#process)

Run, restart and debug a local Reflex app.

[Skills and MCP](#skills-vs-mcp)

Combine local instructions with current documentation.
````

## When to Use Skills

Use Reflex Agent Skills when you want an AI assistant to follow Reflex-specific instructions instead of relying only on general training data. They are especially useful when an assistant needs to:

- Build or edit a Reflex app.
- Plan or refactor State boundaries in a large, multi-page app.
- Set up a new Python environment.
- Decide which Reflex docs apply to the task.
- Compile, run, restart, or debug a local Reflex server.
- Keep generated code aligned with current Reflex patterns.

Skills load contextually. For example, when an assistant sees a Python file importing `reflex as rx`, it can load the Reflex docs skill. When you ask it to start a new app, it can load the Python environment setup skill before running project commands.

## Skills vs MCP

You can use skills on their own or combine them with MCP.

| Tool | What it gives your assistant |
| --- | --- |
| Skills | Local instructions for common Reflex tasks, including which commands to run and which references to check. |
| [MCP](/docs/ai/integrations/mcp-overview/) | A connection to a hosted server that lets your assistant look up current docs and component details. |

## Installation

Choose the install path that matches your assistant.

````md guide-tabs Installation methods
### Claude Code

Install the plugin from the Claude Code plugin marketplace:

```text
/plugin marketplace add reflex-dev/agent-skills
/plugin install reflex@reflex-agent-skills
```

Restart or refresh Claude Code after installation if the skills do not appear immediately.

### Cursor

Install from the Cursor Marketplace, or add the repository manually from:

```text
reflex-dev/agent-skills
```

In Cursor, add it through **Settings > Rules > Add Rule > Remote Rule (GitHub)**.

### CLI

If your environment supports the `skills` CLI, install the package with:

```bash
npx skills add reflex-dev/agent-skills
```

Use the CLI's update command later to keep the skill pack current.

### Manual

Clone the repository:

```bash
git clone https://github.com/reflex-dev/agent-skills.git
```

Then copy the folders inside `skills/` into the appropriate location:

| Agent | Skill Directory |
| --- | --- |
| Claude Code | `~/.claude/skills/` |
| Cursor | `~/.cursor/skills/` |
| OpenCode | `~/.config/opencode/skills/` |
| OpenAI Codex | `~/.codex/skills/` |
| Pi | `~/.pi/agent/skills/` |

Copy the skill folders themselves, not the parent `skills/` directory.
````

## Included Skills

The Reflex skill pack includes three core skills.

````md guide-tabs Included Reflex skills

### Docs

The `reflex-docs` skill gives the assistant a Reflex-specific reference map and a summary of the framework's core concepts.

#### Use this skill when the assistant is:

- Building full-stack Python web apps with Reflex.
- Writing files that import `reflex` or use the `rx` namespace.
- Creating components.
- Managing state, vars, computed vars, or event handlers.
- Working with routing, styling, database models, assets, authentication, client storage, API routes, custom components, or wrapped React components.

#### It points the assistant to docs for:

- Core app structure: getting started, components, state and vars, events, pages, and routing.
- UI and styling: styling, assets, the component library, and recipes.
- Backend features: database models, authentication, client storage, API routes, and API reference.
- Advanced integrations: custom components and wrapped React components.

It also reminds the assistant to prefer current Reflex documentation over pre-trained knowledge when there is a conflict.

### Large Apps

When using the docs skill for a large or multi-page app, give the assistant these pages before it creates new State inheritance or reorganizes modules:

1. [Scaling State](/docs/state-structure/scaling-state/)
2. [Project Structure (Advanced)](/docs/advanced-onboarding/code-structure/)
3. [State Structure](/docs/state-structure/overview/)

This sequence gives the assistant the architecture decision guide first, followed by the module-layout and State API details needed to apply it.


### Setup

The `setup-python-env` skill guides the assistant through setting up a Python environment for a Reflex app.

**Use this skill when**

- Starting a new Reflex project.
- Setting up a development environment.
- There is no `.venv` directory.
- Reflex imports fail because dependencies are missing.

#### Preferred setup

```bash
uv venv .venv
source .venv/bin/activate
uv add reflex
reflex init
```

If `uv` is not available, the skill falls back to:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install reflex
reflex init
```

The skill checks for an existing `.venv`, verifies Python 3.11 or newer, and installs Reflex only when needed.


### Process

The `reflex-process-management` skill teaches the assistant how to compile, run, reload, and debug Reflex apps.

**Use this skill when**

- Testing that a Reflex app compiles.
- Starting a local Reflex server.
- Restarting a server after code changes.
- Reading logs to diagnose app errors.

**Check the app**

```bash
reflex compile --dry
```

**Run the app**

```bash
reflex run --env prod --single-port 2>&1 | tee reflex.log
```

Production mode does not hot reload. Set `PORT` to your app’s port and check which process owns it.

```bash
lsof -nP -iTCP:"$PORT" -sTCP:LISTEN
```

The `-sTCP:LISTEN` filter shows the listener. Stop only the server you started for this app with Ctrl+C in its terminal. If you cannot access that terminal, ask the user to press Ctrl+C there and confirm that the server has stopped. Run `reflex run` with the same options to restart it.

````

## Recommended setup

````md guide-tabs Project setup
### New App

1. Install Reflex Agent Skills in your assistant.
2. Ask the assistant to create or initialize a Reflex app.
3. The assistant should load `setup-python-env`.
4. After the environment is ready, the assistant can run `reflex init`.
5. As the app is built, the assistant should use `reflex-docs` for current framework guidance.
6. Before handing the app back, the assistant should use `reflex-process-management` to compile or run the project.

### Existing

1. Open your Reflex project in an agent-enabled editor.
2. Ask for the feature, bug fix, or refactor you want.
3. The assistant should load `reflex-docs` when it sees Reflex code.
4. For a multi-page app or substantial State refactor, the assistant should read [Scaling State](/docs/state-structure/scaling-state/) and its linked structure guides before changing architecture.
5. For local verification, the assistant should compile the app with `reflex compile --dry` or run it with the process-management skill.

### Debugging

1. Ask the assistant to inspect the error.
2. The assistant should read `reflex.log` if the app was started through the process-management skill.
3. The assistant should identify the failing import, component, event handler, route, or state update.
4. After applying a fix, the assistant should restart the app if it is running in production mode.
````

## Keeping Skills Updated

Because Reflex evolves quickly, update the skill pack regularly.

If you installed through a marketplace or skills CLI, update through that same tool. If you cloned the repository manually, pull the latest changes:

```bash
cd agent-skills
git pull
```

Then copy the updated skill folders back into your assistant's skills directory if your setup does not read directly from the cloned repository.

## Troubleshooting

````md guide-accordion
### Loading

Check that:

- Your assistant supports Agent Skills.
- The skill folders are in the correct skills directory.
- Each skill folder contains a `SKILL.md` file.
- The assistant was restarted or refreshed after installation if required.

### Outdated Advice

Ask the assistant to use the Reflex docs skill, or pair the skill pack with the Reflex MCP integration for structured access to current docs and component information.

### Commands

Ask the assistant to follow the `setup-python-env` skill again and verify:

- The virtual environment is active.
- Python is version 3.11 or newer.
- Reflex is installed in the active environment.
- The command is being run from the project root.

### App Updates

If the app was started with `--env prod`, it will not hot reload. Restart the server with the `reflex-process-management` skill.
````

## Contributing

Each skill lives in `skills/<name>/` and contains a `SKILL.md` manifest. To contribute new guidance, update or add a skill in the [reflex-dev/agent-skills](https://github.com/reflex-dev/agent-skills) repository and follow the [Agent Skills spec](https://agentskills.io/) for the skill format.
