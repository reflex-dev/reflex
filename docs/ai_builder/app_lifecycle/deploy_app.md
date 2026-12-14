# Deploy App

Publishing makes a saved version of your app available at a hosted URL. Test your change in the thread preview first.

## Publish the first version

1. Open the thread's **Save** control, review the changes, and save them to main. If another thread has changed main, choose **Update** and test the combined result. See [Apps and Threads](/docs/ai/features/apps-and-threads/).
2. Open the app in **Apps**, then open **Production** and choose **Publish**. You can also publish from the confirmation after a successful save when that action is available.
3. Review the hostname, hosting provider, region, machine size, and any database migration or approval prompt the deployment presents. Make sure the target has the [environment variables](/docs/hosting/secrets-environment-vars/) the app needs.
4. Confirm and follow the build status. Publishing continues if you leave the page. If the build fails, open its logs, fix the cause in a thread, save, and publish again.
5. Select **Open app** on the app page to test the published app. To send the URL or invite a collaborator, see [Share App](/docs/ai/app-lifecycle/share-app/).

## Release an update

After saving another thread to main, choose **Republish** in **Production**. If the project uses a deployment pipeline, a new build lands in the first environment. Promote that version through the stages to reach production. See [Deployment Environments](/docs/ai/app-lifecycle/deployment-environments/).

When approval is required, submit the request and follow it under **Approvals**. The request needs a member with the appropriate approval permission. See [Project Approvals](/docs/ai/organization/deployment-approvals/).

## Operate the live app

From **Apps**, open the app and choose **Production**: use its **Domains** row to configure a hostname and **History** to inspect deployments. Choose **Observability** to investigate runtime behavior. For an app deployed with the Reflex CLI, hostname settings are under **Custom Domain**. For deployment from a local checkout, follow the [Cloud quick start](/docs/hosting/deploy-quick-start/).
