# CLI

Create an app with [`reflex init`](#init), start it locally with [`reflex run`](#run), or package it for deployment with [`reflex export`](#export).

To see a list of all available commands, run `reflex --help`.

```bash
$ reflex --help

Usage: reflex [OPTIONS] COMMAND [ARGS]...

  Reflex CLI to create, run, and deploy apps.

Options:
  --version  Show the version and exit.
  --help     Show this message and exit.

Commands:
  cloud    The Hosting CLI.
  compile  Compile the app in the current directory.
  db       Subcommands for managing the database schema.
  deploy   Deploy the app to the Reflex hosting service.
  export   Export the app to a zip file.
  init     Initialize a new Reflex app in the current directory.
  login    Authenticate with experimental Reflex hosting service.
  logout   Log out of access to Reflex hosting service.
  rename   Rename the app in the current directory.
  run      Run the app in the current directory.
  script   Subcommands for running helper scripts.
```

## Init

The `reflex init` command creates a new Reflex app in the current directory.
If your project already has an `rxconfig.py`, run `reflex init` from that directory to reinitialize the project.

The `--ai` option opens Reflex in your browser and skips local initialization. Despite the restriction in the help output, the CLI takes this shortcut even in an existing project and ignores `--template`.

```bash
$ reflex init --help

Usage: reflex init [OPTIONS]

  Initialize a new Reflex app in the current directory.

Options:
  --loglevel, --log-level [debug|default|info|warning|error|critical]
                                  The log level to use.
  --json                          Output logs as machine-readable JSON
                                  records.
  --name APP_NAME                 The name of the app to initialize.
  --template TEXT                 The template to initialize the app with.
  --ai                            Use AI to create the initial template.
                                  Cannot be used with existing app or
                                  `--template` option.
  --agents / --no-agents          Write an AGENTS.md to guide AI coding agents
                                  working in the app (enabled by default).
  --help                          Show this message and exit.
```

## Run

Run `reflex run` from the directory containing `rxconfig.py`. Development mode reloads the app when you save changes. To test an optimized production build, use the same port for the frontend and backend. The production-only `--single-port` flag checks for conflicting port arguments but does not choose a shared port for you.

```bash
reflex run --env prod --frontend-port 8000 --backend-port 8000
```

```bash
$ reflex run --help

Usage: reflex run [OPTIONS]

  Run the app in the current directory.

Options:
  --loglevel, --log-level [debug|default|info|warning|error|critical]
                                  The log level to use.
  --json                          Output logs as machine-readable JSON
                                  records.
  --env [dev|preview|prod]        The environment to run the app in. 'preview'
                                  hot reloads like 'dev' but serves a freshly
                                  built, un-minified frontend bundle instead
                                  of the Vite dev server. Defaults to 'dev',
                                  or 'preview' in GitHub Codespaces.
  --frontend-only                 Execute only frontend.
  --backend-only                  Execute only backend.
  --frontend-port INTEGER         Specify a different frontend port.
  --backend-port INTEGER          Specify a different backend port.
  --backend-host TEXT             Specify the backend host.
  --single-port                   Run both frontend and backend on the same
                                  port.
  --help                          Show this message and exit.
```

## Export

Run `reflex export` to package the frontend and backend in separate zip files. Use `--frontend-only` or `--backend-only` to export one part. Apps that use server-side state need a running backend. See [Self-hosting](/docs/hosting/self-hosting/) for deployment instructions.

## Rename

The `reflex rename` command allows you to rename your Reflex app. This updates the app name in the configuration files.

```bash
$ reflex rename --help

Usage: reflex rename [OPTIONS] NEW_NAME

  Rename the app in the current directory.

Options:
  --loglevel, --log-level [debug|default|info|warning|error|critical]
                                  The log level to use.
  --json                          Output logs as machine-readable JSON
                                  records.
  --help                          Show this message and exit.
```

## Cloud

Use `reflex cloud` to manage hosted apps, projects and secrets. To publish your first app, follow the [deployment guide](/docs/hosting/deploy-quick-start/).

## Script

The `reflex script` command provides access to helper scripts for Reflex development.

```bash
$ reflex script --help

Usage: reflex script [OPTIONS] COMMAND [ARGS]...

  Subcommands for running helper scripts.

Options:
  --help  Show this message and exit.
```
