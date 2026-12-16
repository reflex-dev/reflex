# Testing

Reflex can generate and run tests from plain-language descriptions. Use tests to verify important app behavior after generation and before sharing or deploying.

## Create a Test

1. In the thread workspace, select **+** and open **Tests** for the thread's own app.
2. Under **No tests yet**, choose **Unit test** to test Python logic or **Browser test** to exercise the running app. If the app already has tests, select **Add test** first.
3. Describe the starting state, the action to take, and the expected result.
4. Select **Generate**, review the generated test, and run it.

````md guide-frame 890
![When there are no tests yet, choose Unit test or Browser test to get started.](/docs/platform-guides/editor-tests.png)

Choose Browser test to check a user action or Unit test to check a function.
````

For example, test the filters from the [employee dashboard tutorial](/docs/ai/overview/tutorial/).

```text prompt copy-only
Open the employee dashboard and count the rows. Select a department and verify that every visible row belongs to it. Clear the filters and verify that the original row count returns.
```

## Run and Review Tests

To include your own unit tests, place files named `test_*.py` in the app's `tests/` folder. They appear alongside generated tests.

In **Tests**, search existing tests, run an individual test, or select **Run all**. Open **Details** for the result. Browser tests can include **Playback** and a **Report**. For a failing unit test, inspect **Errors** and its source file. Choose **Fix** when you want the agent to address a failure. Test generation and test runs may have to wait for an active build to finish.

A failed test can indicate a problem in the app, an outdated expectation, or an ambiguous test description. Repeat the same steps in **Preview** before deciding what to change.

## Test another app in the same thread

For an additional app, open **+** and select that app's **Tests** view. Choose **Run unit tests** and use **Fix failed** to ask the agent to address failures. If the app has no tests, ask the agent to add some. Browser tests are listed here, but you must open a thread for that app to run them.

## What to Test

Start with tasks that would block a user if they broke.

- Navigation and authentication.
- Forms, validation, and submission.
- Creating, editing, and deleting records.
- Filters and search.
- Data loading, empty states, and error states.
- Integrations and other external-service boundaries.

Keep each test focused on one task. Small tests are easier to understand and maintain than one test that tries to cover the whole app.
