---
title: Platform Overview
description: How the Reflex platform at build.reflex.dev works. Build apps with AI, deploy them to Reflex Cloud or your own cloud, and manage your organization.
---

# Platform Overview

The Reflex platform at [build.reflex.dev](https://build.reflex.dev/) is where you build, deploy, and run Reflex apps. You build an app with Reflex Build, the AI builder in your browser, or with your own coding agent. You deploy it to Reflex Cloud or to a cloud account you control. Members, roles, usage, and billing for all of this live in one organization.

Every app on the platform is a standard Reflex project. You can [download](/docs/ai/app-lifecycle/download-app/) its Python source and continue development with the [Reflex framework](/docs/getting-started/introduction/).

## How the platform is organized

The platform has three levels:

- An **organization** holds your members, teams, roles, billing, and connected cloud accounts. Most companies use one.
- A **project** groups related apps. It has its own members, secrets, integrations, and deployment approvals.
- An **app** is one application. It holds the source, the conversations with the agent, the tests, and the deployments.

People join the organization first. A project admin then gives each person access to the projects they need. Organization admins can open every project. See [Organizations](/docs/ai/organization/overview/) for which settings live at each level.

## Build an app

You can build an app in two ways.

- **Reflex Build** is the AI builder in your browser. Describe the app, and the agent writes the code, runs it, and shows the result in **Preview**. Start with [What Is Reflex Build?](/docs/ai/overview/what-is-reflex-build/) or follow [Your First Reflex Build App](/docs/ai/overview/tutorial/).
- **Agent Toolkit** gives a coding agent on your own computer, such as Claude Code, Codex, or Cursor, the Reflex documentation, skills, and MCP tools. See [Agent Toolkit](/docs/ai/integrations/agent-toolkit/).

Apps connect to databases, authentication providers, AI models, and other APIs through [integrations](/docs/ai/integrations/overview/). Store API keys and other credentials as [secrets](/docs/ai/features/secrets/), not in prompts or source files. Your app reads them as environment variables.

## Deploy an app

A deployment publishes an app to a public URL. You can start a deployment in three ways:

1. Select **Deploy** in Reflex Build. See [Deploy App](/docs/ai/app-lifecycle/deploy-app/).
2. Run `reflex deploy` from your app's directory. See the [deployment quick start](/docs/hosting/deploy-quick-start/).
3. Run `reflex deploy` from a CI job. See [Deploy with GitHub Actions](/docs/hosting/deploy-with-github-actions/).

Each deployment runs with the settings you choose for it:

- [Machine types](/docs/hosting/machine-types/) set the CPU and memory of each instance.
- [Regions](/docs/hosting/regions/) set where the instances run.
- [Secrets and environment variables](/docs/hosting/secrets-environment-vars/) give the app its configuration.
- [Custom domains](/docs/hosting/custom-domains/) serve the app from a domain you own.
- A [cloud config file](/docs/hosting/config-file/) keeps these settings in your repository.

Before you deploy, run a [security scan](/docs/hosting/security-scan/) to check the app source for security and logic issues.

When a project requires [deployment approvals](/docs/ai/organization/deployment-approvals/), a deployment waits until a member with approval permission accepts it.

## Run and monitor an app

Open **Deployments** in the project sidebar to see each deployed app. [App Management](/docs/hosting/app-management/) describes the status, history, and settings pages. Use [Logs](/docs/hosting/logs/) to investigate errors.

## Choose where your app runs

By default, an app runs on Reflex Cloud, which Reflex operates for you. The other options run the app on infrastructure you control.

| Option | Where the app runs | Who operates it |
| --- | --- | --- |
| Reflex Cloud | Reflex infrastructure | Reflex |
| [Connected cloud provider](/docs/hosting/cloud-providers/) | Your Google Cloud project | Reflex, with the same deploy command, logs, and history as Reflex Cloud |
| [Bring your own cloud](/docs/hosting/bring-your-own-cloud/) | Your AWS, Google Cloud, or Azure account | You, with the Reflex CLI and your local cloud credentials |
| [Self-hosting](/docs/hosting/self-hosting/) | Any server or container platform | You |

An organization admin connects a cloud provider once from **Cloud Providers** in the organization sidebar. See [Connect a Cloud Provider](/docs/ai/organization/cloud-providers/). Connected cloud providers and bring your own cloud are part of the Enterprise plan.

## Manage your organization

Organization admins manage the people and the costs of the platform:

- [Members](/docs/ai/organization/members/), [teams](/docs/ai/organization/teams/), and [roles](/docs/ai/organization/roles-and-permissions/) control who can open each project and what they can do there.
- [Single sign-on](/docs/ai/organization/sso/) and [provisioning](/docs/ai/organization/provisioning/) connect the organization to your identity provider.
- [Usage](/docs/ai/organization/usage/) shows the AI credits and Cloud compute that each project uses.
- [Billing](/docs/hosting/billing/) combines organization seats and app [compute](/docs/hosting/compute/).
- [Audit logs](/docs/ai/organization/audit-logs/) record changes across the organization and its projects.

## Automate the platform

A [token](/docs/hosting/tokens/) authenticates the Reflex CLI and API requests. For automation that must not depend on one person's account, use a [service account](/docs/ai/organization/service-accounts/). The [CLI reference](/docs/hosting/cli/deploy/) lists the `reflex deploy` and `reflex cloud` commands, and the [Generations API](/docs/ai/generations-api/) runs the Reflex Build agent from your own code.
