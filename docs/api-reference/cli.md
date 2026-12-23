# CLI

The `reflex` command line interface (CLI) is a tool for creating and managing Reflex apps.

```bash
$ reflex --help
```

Every command also accepts `--help`, and `reflex --version` shows the installed version.

## Commands

* `reflex init`: Initialize a new Reflex app in the current directory.
* `reflex run`: Run the app in the current directory.
* `reflex compile`: Compile the app in the current directory.
* `reflex export`: Export the app to a zip file.
* `reflex deploy`: Deploy the app to the Reflex hosting service.
* `reflex rename`: Rename the app in the current directory.
* `reflex db`: Subcommands for managing the database schema.
* `reflex cloud`: The Hosting CLI.
* `reflex login`: Authenticate with experimental Reflex hosting service.
* `reflex logout`: Log out of access to Reflex hosting service.
* `reflex script`: Subcommands for running helper scripts.

## Init

The `reflex init` command creates a new Reflex app in the current directory.
If an `rxconfig.py` file already exists, it will re-initialize the app with the latest template.

```bash
$ reflex init [OPTIONS]
```

**Options**

* `--name APP_NAME`: The name of the app to initialize.
* `--template TEXT`: The template to initialize the app with.
* `--ai`: Use AI to create the initial template. It can't be combined with an existing app or `--template`.
* `--agents/--no-agents`: Write an `AGENTS.md` that guides AI coding agents working in the app. Default: `--agents`
* `--loglevel [debug|default|info|warning|error|critical]`: The log level to use. Default: `default`

## Run

The `reflex run` command runs the app in the current directory.

By default it runs your app in development mode.
This means that the app will automatically reload when you make changes to the code.
You can also run in production mode which will create an optimized build of your app.

You can configure the mode, as well as other options through flags.

```bash
$ reflex run [OPTIONS]
```

**Options**

* `--env [dev|preview|prod]`: The environment to run the app in. Default: `dev`, or `preview` in GitHub Codespaces
* `--frontend-only`: Execute only frontend.
* `--backend-only`: Execute only backend.
* `--frontend-port INTEGER`: Specify a different frontend port. Default: `3000`
* `--backend-port INTEGER`: Specify a different backend port. Default: `8000`
* `--backend-host TEXT`: Specify the backend host. Default: `0.0.0.0`
* `--single-port`: Run both frontend and backend on the same port.
* `--loglevel [debug|default|info|warning|error|critical]`: The log level to use. Default: `default`

## Export

You can export your app's frontend and backend to zip files using the `reflex export` command.

The frontend is a compiled NextJS app, which can be deployed to a static hosting service like Github Pages or Vercel.
However this is just a static build, so you will need to deploy the backend separately.
See the self-hosting guide for more information.

## Rename

The `reflex rename` command allows you to rename your Reflex app. This updates the app name in the configuration files.

```bash
$ reflex rename [OPTIONS] NEW_NAME
```

**Options**

* `--loglevel [debug|default|info|warning|error|critical]`: The log level to use.

## Cloud

The `reflex cloud` command provides access to the Reflex Cloud hosting service. It includes subcommands for managing apps, projects, secrets, and more.

For detailed documentation on Reflex Cloud and deployment, see the [Cloud Quick Start Guide](https://reflex.dev/docs/hosting/deploy-quick-start/).

## Script

The `reflex script` command provides access to helper scripts for Reflex development.

```bash
$ reflex script [OPTIONS] COMMAND [ARGS]...
```

**Options**

