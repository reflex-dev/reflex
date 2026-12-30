# Measure CI work, cost, and feedback

## Build a comparable baseline

- Freeze UTC bounds, repository, workflow, event, exact revision and attempt
  where applicable. Compare complete windows of equal length. For a partial
  day, compare the same elapsed UTC hours and account for provider reporting lag.
- Capture run and job identifiers, attempt, head SHA, trigger, conclusions,
  labels and job/step timestamps. Include queue wait, checkout, cache
  restore/save, installs, tool or fixture setup, actual execution, artifact
  transfer and final required result. Count work cancelled after allocation.
- Count workload as well as jobs. Track eligible PRs/revisions, selected versus
  executed test entries, runtime and configuration, and platforms checked.
  A test file run in two runtimes counts as two executions. A required status
  that never reports can block delivery even when the test work is absent.
- For provider spend, reconcile totals with each breakdown. Record pagination,
  capped results, unmatched rows and changes to provider records. Use exact
  run/job joins for claims that combine actors, events and runner classes.
  An account can trigger work for many people. Failure, cancellation and retry
  cost breakdowns may overlap. Calculate rates from counts and denominators for
  the same population.
- For a spike, rank absolute increases and offsets by repo, workflow and runner
  class. Compare job count, duration, and cost per job. Read the exact failed
  attempt before deciding whether the culprit is product behavior, a stale
  fixture, resource exhaustion, queue admission, provider loss, or supersession.

## Compare whole outcomes

| Measure | Record |
| --- | --- |
| Required feedback | Time from trigger to final required result, including queue and job dependencies. Report sample size and median/tail. |
| Execution | Summed runner time across all jobs and attempts. Track test time, setup, and cold/warm cache behavior. |
| Compute | Billed units with the provider's rounding and weighting, plus list price, contracted charges or invoice basis. Include displaced provider, storage or owned capacity costs if claiming net savings. |
| Delivery | PR open to merge by comparable cohort. State how drafts, open PRs and partial windows were handled. Remove draft intervals per PR before taking quantiles if reporting a draft-adjusted series. |
| Correctness | Retained required checks, expected failures caught, unexpected omissions, flaky reruns, and regressions surfaced by later checks. |

For a proposed optimization, run the same inputs and assertions with the same
versions, platform and flags except for the variable under test. Repeat
representative cold and warm cases as needed. Record actual CPU, memory, disk
and I/O when sizing machines. If unrelated changes or traffic shifts make a
replay impossible, label the comparison observational. A failing pair can
illustrate timing or cost when both fail in the same way. Use passing,
representative work to qualify the rollout.

For GitHub Actions, use attempt-specific jobs with pagination. Assign
dependency wait and runner assignment from job evidence before blaming machine
speed. Parallel job times sum to compute consumed. Elapsed feedback follows
the required dependency chain. Calculate component timing from joined records
instead of subtracting independently aggregated medians.

## Standard measurement methods

- **Cost ledger.** Keep runtime minutes, billed units and estimated cost in
  separate fields. Compare equal-length UTC windows (and scale daily averages
  consistently for 30-day views). Keep organization-wide totals and PR-only
  slices as separate populations. Record the export date, since usage providers
  may revise historical rows.
- **Feedback.** Choose one repository, workflow, event and UTC bucket.
  Pin a reproducible sample before inspecting durations. Compute creation
  through final non-skipped completion from all job pages of each attempt.
  Report sample size and median and tail quantiles. Add failed, cancelled,
  and open populations when the question is service quality across outcomes.
- **Delivery.** Define the author or repository cohort and whether intervals
  are bucketed by merge date. Join each PR's ready and draft transitions
  before calculating its adjusted duration. Report open PRs separately and
  label partial buckets. A comparison based on completed PRs is sensitive to
  which PRs finished in that period.
- **Test census.** Freeze revision, directories, file types and exclusion
  rules. Count test files, support and implementation in the same
  denominator. Compare net counts as well as percentages. A falling test
  share can also result from implementation growth. A filename category
  does not determine a test's runtime, coverage or value.

For an individual GitHub Actions replay, fetch job pages by **run ID and
attempt**. This read-only example emits one compact record per job. Set
`repo`, `run_id` and `attempt` to the cohort values.

```bash
gh api --paginate "repos/$repo/actions/runs/$run_id/attempts/$attempt/jobs?per_page=100" \
  --jq '.jobs[] | {id, name, status, conclusion, started_at, completed_at, labels}'
```

Retain workflow creation and step results separately. A scheduled start
delay, a long final report job, and a slow test suite can produce the same
elapsed time with different fixes.
[GitHub job API](https://docs.github.com/en/rest/actions/workflow-jobs#list-jobs-for-a-workflow-run-attempt)

## Price the proposed rollout

Apply the provider's billing rule to each whole job before summing. Include
setup, selector work, repeated setup from extra shards, cache transfer,
runner minimums and rounding. Weight ordinary selected runs, fallbacks and
sampled full audits by their expected frequencies. Show those assumptions
with the projection. A shadow rollout pays for the full run plus observation.
Where a matched replay is unavailable, report normalized measures such as
cost per 100 created CI runs alongside raw totals and workload mix. Keep
skip-only and cancelled runs in that denominator when measuring admission.

Separate gross list-price usage, included-usage discounts, and net billable spend: billing overviews may include free public-repo compute inside gross totals while budgets cap only net billable spend. Price private-repo hosted runners per OS multiplier (standard macOS runners cost roughly 10× standard Linux per minute), default private jobs to Linux unless native OS proof is required, and use `concurrency: cancel-in-progress` on non-protected branches.

For forks or mirrors under a personal account (private or public, not an org with its own CI pool), keep Actions disabled (`actions/permissions` `enabled=false`) until CI is actually required. Before enabling, audit inherited `.github/workflows/*` and Dependabot configs for `schedule`/cron triggers, `push` triggers, `macos-*`/`windows-*`/large-runner matrices, and deploy/publish jobs; estimate worst-case monthly cost from the provider's runner multipliers and disable or narrow unneeded workflows first.

## Results template

```text
Repo and workload:
What changed and why:
Before → after (window or matched inputs, run links, sample size):
Required feedback p50/p95, queue, and execution:
Runner time, cost, currency, and pricing basis:
Required checks kept, fallback exercised, and failures caught or missed:
Tradeoff, limits, and rollback:
How to reproduce or build on it:
```
