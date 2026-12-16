---
title: Install Reflex and run your first Python app
meta_description: Create a local Reflex project with uv, run it in your browser, and make your first change in Python.
---

# Installation

Create a project called `counter`, run it locally, and edit the welcome page. You’ll use this project to build the [counter from the introduction](/docs/getting-started/introduction/#build-a-counter).

## Virtual environment

Reflex requires Python 3.11 or later. This guide uses [uv](https://docs.astral.sh/uv/) to install Python 3.12 if needed and manage a virtual environment for your project. If `uv --version` already prints a version number, [skip to the project setup](#install-reflex-on-your-system).

````md guide-tabs Install uv on your operating system
### macOS/Linux

Run this in your terminal. Use these instructions for Windows Subsystem for Linux (WSL) too.

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

### Windows

Open PowerShell and run the installer.

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```
````

Open a new terminal and run `uv --version` to confirm the installation.

## Install Reflex on your system

Start in the directory where you keep your projects. Run these commands in the same terminal on any of the operating systems above.

```bash
uv init --python 3.12 counter
cd counter
uv add reflex
uv run reflex init
```

When Reflex asks which template to use, press **Enter** to accept **(0) A blank Reflex app**. The other option, **(1) Try our AI builder**, opens the [Reflex Platform](https://build.reflex.dev/) in your browser.

````md guide-callout tip
### Check your project

You should see `rxconfig.py` in your current directory and `counter/counter.py` inside it. Run Reflex commands from the directory containing `rxconfig.py`. The `main.py` file that uv may create isn't the entry point for your Reflex app.
````

## Run the app

Start the development server and leave the terminal open.

```bash
uv run reflex run
```

Open the URL printed in your terminal, usually [http://localhost:3000](http://localhost:3000). You should see **Welcome to Reflex!**

### Make your first change

1. **Open `counter/counter.py`.** Find the `rx.heading` call inside `index()`.
2. **Change the heading.** Replace `"Welcome to Reflex!"` with `"My first counter"` and save the file.
3. **Check the browser.** The heading should update automatically. You’ve just changed the page from Python.

Press **Ctrl+C** in the terminal to stop the server. To start it again, run `uv run reflex run` from the same directory.

## Troubleshooting

````md guide-accordion
### My terminal can't find uv

Open a new terminal so it picks up the installer’s changes to your PATH. If `uv --version` still fails, follow the [uv installation instructions](https://docs.astral.sh/uv/getting-started/installation/) for your operating system.

### I can't find rxconfig.py

Check that you’re in the outer `counter` directory alongside `pyproject.toml`. If you opened the Platform by mistake, run `uv run reflex init` again here and choose **0**.

### Windows reports a missing DLL for bun.exe

Install the [Microsoft Visual C++ Redistributable](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist) for your system, then retry the command that failed.

### The page won't load or update

Use the URL printed by the running server. If you changed the heading, check that you saved `counter/counter.py`. Look for an error in the terminal. For more detail, stop the server with **Ctrl+C** and restart it with debug logging.

```bash
uv run reflex run --loglevel debug
```
````

## Next steps

````md guide-cards mouse-pointer-click folder-tree
[Build the counter](/docs/getting-started/basics/)

Add buttons and update the count when you click them.

[Explore the project structure](/docs/getting-started/project-structure/)

See which files to edit and which ones Reflex generates.
````

Using a coding assistant? Run `uv run reflex --version` and follow the [Agent Toolkit guide](/docs/ai/integrations/agent-toolkit/) to give it the relevant docs and project conventions.
