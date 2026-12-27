# Build Your First App

In this tutorial, you will create an employee dashboard, improve it through focused prompts, test filtering and editing, and prepare it to share.

## 1. Create the App

Select your project and open **Threads**. Start a new thread with this prompt.

```text prompt
Create a responsive employee dashboard. Add a table with sample employees and columns for name, department, and salary. Below it, add a bar chart that compares salary by employee. Use five sample employees from different departments.
```

This example uses sample data. For a project of your own, select **+** (**Prompt options**) beside the prompt and choose **Upload** to attach a file or **Use project data** to work with a file already uploaded to the project. Leave **Effort** on **Auto** for this tutorial.

````md guide-frame 960
![The first employee dashboard prompt with Effort set to Auto.](/docs/platform-guides/tutorial.png)

Start with the employee dashboard prompt and leave effort on Auto.
````

## 2. Check the First Result

When generation finishes, use **Preview** to interact with the app. Check that the table and chart render and that the page works at different widths.

Count five rows and five bars. Compare one salary with the height or label of its bar. If either view is missing a record, ask the agent to fix that discrepancy before adding filters.

## 3. Add Filtering

```text prompt copy-only
Above the employee table, add a name search input and a department filter. Apply both filters together and update the table and chart immediately. Include a clear-filters action.
```

Search for one employee and select a different department. The table and chart should both show no matches. Clear the filters and confirm all five employees return.

## 4. Add Employee Management

```text prompt copy-only
Add an "Add employee" button that opens a form for name, department, and salary. Validate every required field. Also add edit and delete actions for each row, and keep the table and chart synchronized after every change.
```

Try submitting the form with a blank salary. It should stay open and explain the error. Then add a sample employee, edit their salary, and delete them. Check that the chart follows each change. If the app stores data in memory, ask the agent to connect a database before relying on the records after a restart.

## 5. Add a Second Page

```text prompt copy-only
Create a Chat page and add it to the navigation. Include a message history, message input, and send button. For now, reply by echoing the user's message. Match the dashboard's layout, spacing, and component styles.
```

Use the address selector in **Preview** to open the Chat page. Send `hello`, check that the reply echoes it once, then navigate back to the dashboard.

## 6. Review the Result

Open **Preview** and test the result. Switch Preview to a desktop width so **Suggest edits** is available. For feedback tied to a specific visual area, select **Suggest edits**, draw around the chart spacing and title, and add a comment.

```text prompt copy-only
Keep the table behavior unchanged. Reduce the empty space above the chart and align the chart title with the left edge of the table.
```

Select **Add to prompt**, review the draft, and send it to the agent. Wait for the follow-up generation to finish, then check the same area again. Use a normal chat prompt for feedback that does not point to a specific UI region.

See [Code and Review](/docs/ai/features/editor-modes/) for more examples.

## 7. Test the Dashboard

Open **+** → **Tests** in the workspace. Under **No tests yet**, choose **Browser test**. If your dashboard already has tests, choose **Add test** first.

```text prompt copy-only
Open the dashboard and record the employee count. Add a sample employee named Alex Test and search for that name. Check that the table and chart show only Alex Test. Clear the filters, delete Alex Test, and verify the original count returns.
```

````md guide-frame 890
![A browser test for adding, finding, and deleting a sample employee, ready to generate.](/docs/platform-guides/editor-browser-test.png)

Review the test steps before generating a browser test for the employee dashboard.
````

Select **Generate**, run the test, and open **Details** to review the result. Use **Fix** if the app needs a correction. See [Testing](/docs/ai/features/automated-testing/) for more examples.

## 8. Save and Publish

Select **Save** in the thread. Review the dashboard in **Save to main** and select **Save**. This updates the shared source. The published app stays on its previous version until you publish again.

Open **+** → **Publishing** in the thread and choose **Publish**. If your project requires approval, choose **Submit for approval**. Once the app is running, choose **Open app** and try the same search and edits at the published URL. See [Deploy App](/docs/ai/app-lifecycle/deploy-app/) and [Share App](/docs/ai/app-lifecycle/share-app/).
