# Vincent Builds article guide

Use this guide to find the relevant part of [the original article](https://vincent.build/openclaw-ci-cost-reduction/),
its underlying changes, and the evidence you need to reproduce the technique.
The examples are historical OpenClaw cases. Use current source for current
workflow behavior and use your own runs to qualify a change.

## Reduce the amount of work

### 1. Audit tests by the behaviors they protect

Start with the owning code and keep a ledger per subsystem. Record the
contract, the test that exercises it, and a plausible change that should
make that test fail. Consolidate duplicated fixtures or assertions while
keeping independent integration, platform, and disclosure guarantees.
In one case, a digest-format assertion made a second substring assertion
redundant. A deliberate fault still tripped the separate disclosure guard.
Use the cleanup campaign prompt in the article to maintain coverage across
subsystems. A test-growth budget can expose recurring expansion. Record the
scope of the count and justify growth that protects a distinct behavior.

[Cleanup and reusable campaign prompt](https://vincent.build/openclaw-ci-cost-reduction/#cleanup) ·
[Test census method](https://vincent.build/openclaw-ci-cost-reduction/#test-census-method) ·
[Original growth guard](https://github.com/openclaw/openclaw/pull/182230) ·
[Later test-budget policy](https://github.com/openclaw/openclaw/blob/a7d05c7af04aa17ac57c994da238d0c60f058ca6/docs/ci/local-proof.md) ·
[Retained regression proof](https://github.com/openclaw/openclaw/pull/191917)

### 2. Admit work early and put it in the right lane

Trace the decision through the workflow trigger, job condition, and setup.
Keep the stable required result on each eligible PR. Keep small push guards
on main. Assign broader scheduled and release validation an owner and a named
revision. Build the no-work, failure, cancellation, scheduled, and manual
cases into the rollout check. OpenClaw first debounced a superseded main run
before allocating expensive runners, and later separated broad scheduled CI.
Its CodeQL reuse example checks category, input identity, success, and age.

[PR, main, and scheduled lanes](https://vincent.build/openclaw-ci-cost-reduction/#foreground-background) ·
[Historical full-main switch](https://vincent.build/openclaw-ci-cost-reduction/#main-policy-source) ·
[Admission debounce](https://github.com/openclaw/openclaw/pull/95681) ·
[CodeQL scheduling](https://github.com/openclaw/openclaw/pull/191097) ·
[CodeQL reuse conditions](https://github.com/openclaw/openclaw/pull/191805) ·
[Release workflow](https://github.com/openclaw/openclaw/blob/a7d05c7af04aa17ac57c994da238d0c60f058ca6/.github/workflows/full-release-validation-nightly.yml)

### 3. Give a repeat review a reason to run

Inventory hosted and local review as workflow work. Record head, the reason
for another pass, and who needs the result. A first automatic review and an
explicit follow-up can reduce duplicate starts where the review policy allows
it. Recheck after material changes and retain the repository's required review.
Account for model requests when comparing a local review with a hosted job.

[Review policy and local commands](https://vincent.build/openclaw-ci-cost-reduction/#review) ·
[ClawSweeper](https://github.com/openclaw/clawsweeper) ·
[AutoReview skill](https://github.com/openclaw/agent-skills/tree/main/skills/autoreview)

### 4. Use test owners, dependencies and explicit fallback

See the [adaptive testing guide](adaptive-testing.md) for the planner, runnable
inventory, historical replay, and shadow rollout. Reproduce a surprise fanout
by sending the same diff through both planners and comparing selection reasons
and planned jobs. In the Windows test-list repair, the replay moved from
2,962 to 181 selected targets and 105 to 21 planned Node jobs. Compare the
executed inventory separately. A second example kept Rust proof eligible for
changes that touched the shared input boundary.

[Ownership and selection](https://vincent.build/openclaw-ci-cost-reduction/#selection) ·
[Worked selection example](https://vincent.build/openclaw-ci-cost-reduction/#fig2) ·
[Windows fanout repair](https://github.com/openclaw/openclaw/pull/195392) ·
[Language-owner selection](https://github.com/openclaw/openclaw/pull/193865) ·
[Recorded shadow experiment](https://vincent.build/openclaw-ci-cost-reduction/#frozen)

## Make the remaining work cheaper

### 5. Catch cheap errors near the author

Give developers and agents a single practical way to run formatting, lint,
and focused tests, with a hook or other convenient entrypoint. Keep the CI
gate. For a compiler change, replay the same target and compare diagnostics
as well as timing. Qualify the supported platforms and keep the release
compiler and fallback until separately proven. OpenClaw reported a local
full typecheck of 447 seconds with tsgo and 64 seconds with tsrs for its
supported host comparison.

[Local checks and tool qualification](https://vincent.build/openclaw-ci-cost-reduction/#local-checks) ·
[Typechecker change and timing](https://github.com/openclaw/openclaw/pull/175711)

### 6. Reduce setup, transfers and redundant startup

Measure checkout, restore, install, fixture setup, worker launch, and test
execution independently. Qualify blobless history with the actual merge-base
query. Review cache key inputs and writer permissions. Split runtime data from
build tools if distinct consumers can restore smaller artifacts. Verify native
simulator preparation against stock and confirm the required capabilities.
For worker reuse, replay cases both together and alone. Check isolation and
cleanup for state the old process teardown implicitly reset.

- [Setup and reuse examples](https://vincent.build/openclaw-ci-cost-reduction/#setup) ·
  [Blobless timings workflow](https://github.com/openclaw/openclaw/blob/a7d05c7af04aa17ac57c994da238d0c60f058ca6/.github/workflows/ci-test-timings-refit.yml) ·
  [Pinned CI cache policy](https://github.com/openclaw/openclaw/blob/a7d05c7af04aa17ac57c994da238d0c60f058ca6/.github/workflows/ci.yml) ·
  [Worker archive split](https://github.com/openclaw/openclaw/pull/195767)
- [SimSlim](https://github.com/MobAI-App/simslim) ·
  [Simulator preparation](https://github.com/openclaw/openclaw/blob/27af6ba36d11d10566950173ed7720f984aa920d/scripts/ios-simulator-prepare.sh) ·
  [Stock-versus-trimmed harness](https://github.com/openclaw/openclaw/blob/27af6ba36d11d10566950173ed7720f984aa920d/scripts/ios-release-e2e.ts)
- [Worker reuse](https://github.com/openclaw/openclaw/pull/196117) ·
  [Narrower timing fixture](https://github.com/openclaw/openclaw/pull/195817)

### 7. Pack first, balance next, size from evidence

Count repeated startup across jobs. Keep isolation where the suite depends on
it. Use per-shard timings to reduce the longest relevant dependency chain.
The July balance change added two compact jobs and reduced the slowest
observed compact job from 403 to 300 seconds. Compare the two attempt-one
job traces on a common time scale. They cover different commits and a
specific job group. For class sizing, the paired 240-file run took 17m54s
on 32-class and 20m51s on 16-class, with 41.7% lower estimated list-price
cost for the smaller runner. Both runs had the same assertion failure.
Check memory headroom before applying the result to other job families.

[Packing and sizing](https://vincent.build/openclaw-ci-cost-reduction/#runner) ·
[Packing change](https://github.com/openclaw/openclaw/pull/95649) ·
[Balancing change](https://github.com/openclaw/openclaw/pull/104472) ·
[Downloadable before and after traces](https://vincent.build/openclaw-ci-cost-reduction/#fig-real-traces) ·
[Before run](https://github.com/openclaw/openclaw/actions/runs/29152646175) ·
[After run](https://github.com/openclaw/openclaw/actions/runs/29154172407) ·
[Runner pair](https://github.com/openclaw/openclaw/pull/167021) ·
[Android CodeQL memory restoration](https://github.com/openclaw/openclaw/pull/194271)

## Follow the appendix from question to evidence

| Question | Evidence and how to use it |
| --- | --- |
| How much compute did the organization use? | [Usage table](https://vincent.build/openclaw-ci-cost-reduction/#compute-usage) and [cost ledger](https://vincent.build/openclaw-ci-cost-reduction/#ledger). Compare scopes and timestamps before comparing organization totals, PR-only totals, and monthly projections. |
| How much of the work was CI? | [Workflow mix](https://vincent.build/openclaw-ci-cost-reduction/#fig-workflow-mix). The chart denominator is job count. Get priced units for spend and triggers for foreground/background attribution. |
| Did authors get faster feedback? | [Feedback charts](https://vincent.build/openclaw-ci-cost-reduction/#feedback), [weekly sample method](https://vincent.build/openclaw-ci-cost-reduction/#weekly-method), and [PR cohort and draft method](https://vincent.build/openclaw-ci-cost-reduction/#flow-method). Keep the pre-rollout successful-attempt sample separate from the delivery series. |
| Was CI waiting for a runner or an unnecessary final job? | [Long lint admission](https://github.com/openclaw/openclaw/actions/runs/40567272360/job/122414111839) and [skip healthy failure reporting](https://github.com/openclaw/openclaw/pull/191007). Check queue and final gate timestamps before optimizing test execution. |
| How could the selector miss something? | [Frozen prediction](https://vincent.build/openclaw-ci-cost-reduction/#frozen), [model limits](https://vincent.build/openclaw-ci-cost-reduction/#model), [criteria for omission](https://vincent.build/openclaw-ci-cost-reduction/#skip), and [tool comparisons](https://vincent.build/openclaw-ci-cost-reduction/#tried). A missing dependency export, unavailable runtime or repeated bug episode changes what the audit can claim. |
| What could a change save? | [Interactive pricing example](https://vincent.build/openclaw-ci-cost-reduction/#fig4), [runner pricing method](https://vincent.build/openclaw-ci-cost-reduction/#price), and [cost model](https://github.com/openclaw/openclaw/pull/191229). Model per-job rounding, setup and full-audit frequency. |
| Which results can travel to another repo? | [Claim boundaries](https://vincent.build/openclaw-ci-cost-reduction/#results) and [campaign chronology](https://vincent.build/openclaw-ci-cost-reduction/#history). Use the chronology to choose candidate interventions. Use a matched replay before assigning causal savings to one intervention. |

For recurring CI work, keep a short ledger of each candidate, the affected
check, its measurement, the decision, and the rollback. Feed failures caught
by scheduled and release validation back into selection and test ownership.
Record the observed rollout before updating claimed savings.
