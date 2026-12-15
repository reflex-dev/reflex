# Download App

Download creates a one-time source export for local development or self-hosting.

## Download the Source

1. Open **App settings** for the app in the workspace.
2. Under **Copies & Exports**, choose **Download source code**.
3. Enter an app name, choose **Download ZIP**, and extract the archive.

The archive contains the app source, assets, dependency manifests, and Reflex configuration needed to continue development.

Secrets, integration credentials, and other protected project values are not a portable part of the source export. Configure them separately in the destination environment and never commit them to source control.

For ongoing source control, [connect this app to GitHub](/docs/ai/features/connect-to-github/) to push and pull its code. To start Reflex Build work from an existing GitHub, GitLab, Bitbucket, Azure DevOps, or other Git repository, connect a [Project Repository](/docs/ai/features/connect-to-git-providers/).
