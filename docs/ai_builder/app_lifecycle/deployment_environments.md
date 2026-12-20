---
tags: Platform
description: Set up staging and production environments, promote a published version, and apply a common pipeline to a project.
---

# Deployment Environments

Use environments when you want to test the same build at a staging URL before sending it to production. Creating environments and promoting builds require the Enterprise plan and a deployment with environments enabled. Open **Apps** and select the app. In **Production**, choose **Manage** under **Environments** to see its stages. For a CLI deployment, open **Environments** directly.

## Release through stages

1. **Publish to the first stage**
   Publish the saved version of the app. New builds land in the first stage.
2. **Test the environment**
   Open that environment and test its URL with the secrets configured for that stage.
3. **Promote the build**
   Promote the version to the next stage. If the stage requires approval, submit it for review and track the request in **Approvals**.
4. **Release to production**
   Continue through the stages. The production environment serves the production URL and custom domains.

## Apply a pipeline across a project

Open **Project settings → Environments** and enable **Use environments for every app**. Only project admins and custom roles with the **Set the approval policy** permission see this page. Name and order the stages, set **Requires approval** where needed, and select **Save and apply to apps**. Renaming a stage preserves its URL and secrets.

The **Apps** table shows which apps are up to date or need attention. **Save and apply to apps** and **Apply to apps** set up every app that has no environments yet, whether or not it has been deployed. **Opt out** lets an app manage its own pipeline. **Include** brings it back under the project settings. Turning the project-wide setting off keeps the existing environments and returns control to each app.

````md guide-callout warning
### Check deployments before removing a stage

If **Apply to apps** can’t remove a stage, a deployment on that stage is live, paused, still in progress, or waiting for approval. Let the in-progress deployment finish, or approve or reject its request under **Approvals**, then choose **Apply to apps** again. A live or paused version stays until the app is stopped, and **Stop** takes every environment of the app offline, production included. Keep the stage in the pipeline until you can take the app offline.
````

See [Project Approvals](/docs/ai/organization/deployment-approvals/) and [App Management](/docs/hosting/app-management/) for approval and rollback procedures.
