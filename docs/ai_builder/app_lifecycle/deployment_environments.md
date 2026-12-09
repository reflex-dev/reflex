---
tags: AI Builder
description: Set up staging and production environments, promote a published version, and apply a common pipeline to a project.
---

# Deployment Environments

Use environments when you want to test the same build at a staging URL before sending it to production. Multi-environment deployments require an eligible plan and deployment. Open an app's **Publishing** area and select **Environments** to see its stages.

## Release through stages

1. Publish the saved version of the app. New builds land in the first stage.
2. Open that environment and test its URL with the secrets configured for that stage.
3. Promote the version to the next stage. If the stage requires approval, submit it for review and track the request in **Approvals**.
4. Continue through the stages. The last stage serves the production URL and custom domains.

## Apply a pipeline across a project

In project settings, open **Environments** and enable **Use environments for every app**. Name and order the stages, set **Requires approval** where needed, and select **Save and apply to apps**. Renaming a stage preserves its URL and secrets.

The **Apps** table shows which apps are up to date or need attention. An app awaiting its first deployment receives the pipeline on its next deploy. If a deployed version occupies a stage you want to remove, stop that version and apply again. **Opt out** lets an app manage its own pipeline. **Include** brings it back under the project settings. Turning the project-wide setting off keeps the existing environments and returns control to each app.

See [Project Approvals](/docs/ai/organization/deployment-approvals/) and [App Management](/docs/hosting/app-management/) for approval and rollback procedures.
