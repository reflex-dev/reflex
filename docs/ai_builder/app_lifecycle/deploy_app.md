# Deploy App

Publishing makes a saved version of your app available at a hosted URL. Test your change in the thread preview first. Publishing includes everything saved to main, including changes from other threads.

## Publish the first version

1. **Save your changes**
   Open the thread's **Save** control, review the changes, and save them to main. If another thread has changed main, choose **Update** and test the combined result. See [Apps and Threads](/docs/ai/features/apps-and-threads/).
2. **Start the release**
   Open the app in **Apps**, then open **Production** and choose **Publish**. You can also publish from the confirmation after a successful save when that action is available.
3. **Check the destination**
   Review the hostname, hosting provider, region, machine size, and any database migration or approval prompt the deployment presents. Make sure the target has the [environment variables](/docs/hosting/secrets-environment-vars/) the app needs.
4. **Follow the build**
   Confirm and follow the build status. Publishing continues if you leave the page. If the build fails, open its logs, fix the cause in a thread, save, and publish again.
5. **Test the live app**
   Select **Open app** on the app page to test the published app. To send the URL or invite a collaborator, see [Share App](/docs/ai/app-lifecycle/share-app/).

````md guide-frame 960
![The Production tab of the unpublished supplier dashboard with its Publish button.](/docs/platform-guides/production.png)

Publish the saved version from Production. The live URL appears after publishing.
````

## Release an update

Open **Production** and review the saves under **Ready to publish**. Choose **Republish** when you are ready to release all of them. **Up to date** means everything saved to main is already live. If the project uses a deployment pipeline, a new build lands in the first environment. Promote that version through the stages to reach production. See [Deployment Environments](/docs/ai/app-lifecycle/deployment-environments/).

When approval is required, submit the request and follow it under **Approvals**. The request needs a member with the appropriate approval permission. See [Project Approvals](/docs/ai/organization/deployment-approvals/).

## Operate the live app

From **Apps**, open the app and choose **Production**. In **Live now**, use the **Domains** row to configure a hostname. Open **History** to inspect individual deployments. Choose **Observability** to investigate runtime behavior. For an app deployed with the Reflex CLI, hostname settings are under **Custom domain**. For deployment from a local checkout, follow the [CLI quick start](/docs/hosting/deploy-quick-start/).
