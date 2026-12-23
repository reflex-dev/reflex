# Download App

Download a ZIP of the source for local development or self-hosting. Choose the thread's version if you need pending edits or the version on main if you need the team's last saved changes.

## Download the version saved to main

Open the app under **Apps**. In the **main** row, select **Download source code**. The ZIP contains the latest version saved to main, which can be newer than the published app. If the app has no saved version yet, download the thread's version instead.

## Download the thread's working version

1. **Open the working version**
   In the thread workspace, open **+** → **App settings** for the app.
2. **Choose the source export**
   Under **Copies & exports**, choose **Download source code**.
3. **Download and extract the ZIP**
   Enter an app name, choose **Download ZIP**, and extract the archive.

````md guide-frame 512
![Download source code lets you name the app before selecting Download ZIP.](/docs/platform-guides/editor-download.png)

Use a name you’ll recognize when you extract the ZIP.
````

## Work locally

After extracting the ZIP, locate `rxconfig.py` and `pyproject.toml`. If you downloaded a draft, open a file you changed and confirm that the edit is present before continuing locally.

Secrets, integration credentials, and other protected project values are not a portable part of the source export. Configure them separately in the destination environment and never commit them to source control.

For ongoing source control, [connect this app to GitHub](/docs/ai/features/connect-to-github/) to push and pull its code. To start a thread from an existing GitHub, GitLab, Bitbucket, Azure DevOps, or other Git repository, connect a [Project Repository](/docs/ai/features/connect-to-git-providers/).
