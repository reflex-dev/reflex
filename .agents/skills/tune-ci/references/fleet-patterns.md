# CI patterns across the fleet

Use the examples to pick a change and a verification method. They cover
GitHub-hosted runners, hosted runner providers and owned capacity. The linked
changes describe particular repository revisions. Recheck current policy and
measure the target workload before copying a setting. For the full sequence of techniques and diagnostic questions, see the [technique guide](article-guide.md).

## Remove or defer work before it starts

- **Test cleanup.** Audit one subsystem at a time with a ledger of contracts,
  duplicate coverage, retained checks and unresolved risks. Prefer one strong
  behavior check to several assertions that mirror implementation. Shorten
  intentional waits by controlling their owning timer while retaining the real
  cleanup path and failure case. A test-growth budget can make new work
  visible. Exempt independent regression proof where justified.
  [OpenClaw cleanup example](https://github.com/openclaw/openclaw/pull/191917) ·
  [OpenClaw timeout repair](https://github.com/openclaw/openclaw/pull/143130)
- **Trigger and status policy.** Admit relevant work before checkout or
  installation. A lightweight workflow can classify work and publish the
  stable aggregate check. Exercise failed classification, eligible no-work,
  selected-work failure and cancellation. Treat cancellation as an explicit
  outcome, and check producer results before an aggregate downloads artifacts.
  [GitHub required-check behavior](https://docs.github.com/en/enterprise-cloud@latest/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks)
- **Schedule broad work with an owner.** Separate immediate PR checks from
  deferrable main scans, and keep manual recovery and release proof. Choose
  cadence from the exposure window the project accepts. If reusing a security
  result, bind it to unchanged inputs, the same category and a bounded age.
  Re-run changed, stale, failed or incomplete categories. Confirm the scanner
  still runs when the workflow or rules that select it change.
  [AXorcist CodeQL scheduling](https://github.com/openclaw/AXorcist/pull/107) ·
  [Peekaboo CodeQL scheduling](https://github.com/openclaw/Peekaboo/pull/1162) ·
  [OpenClaw workflow](https://github.com/openclaw/openclaw/blob/a7d05c7af04aa17ac57c994da238d0c60f058ca6/.github/workflows/ci.yml)
- **Review and background queues.** Avoid paying for reviews that will be
  stale before delivery. Use a first automatic review and deliberate follow-ups
  where policy permits. Local review can avoid runner provisioning while still
  using model capacity. If increasing concurrent producers makes the result
  writer lag, compare queue age, net drain, retries and published results
  before adding more producers. Apply the same reasoning to scheduled
  evaluations. Stop admitting new work early enough to finish work already
  claimed.
  [ClawHub bounded evaluation admission](https://github.com/openclaw/clawhub/pull/3982)

## Reduce setup and data movement

- **Narrow the setup to the consumer.** Preserve Git ancestry when the
  classifier uses a merge base. Use sparse checkout or blob filtering when it
  preserves that evidence. In REA, the CodeQL classifier needed two checked-out
  files while analysis kept its separate checkout. This reduced materialized
  data, with roughly unchanged observed hosted checkout time. Likewise, install
  a typechecker only in the validation groups that invoke it, and upload an
  artifact only where a planned consumer needs it.
  [REA selector checkout](https://github.com/morluto/rea/pull/14940) ·
  [REA portable build cache](https://github.com/morluto/rea/pull/14307) ·
  [REA Windows fixture uploads](https://github.com/morluto/rea/pull/18448) ·
  [Agent Skills typecheck setup](https://github.com/openclaw/agent-skills/pull/349)
- **Key caches to the thing reused.** Use lockfiles, patches, tools, platform and
  build flags for a dependency tree or build product. A Playwright browser
  download depends on the resolved Playwright version, OS and architecture.
  Independent lockfile edits need not invalidate it. Keep a cold path and
  check restored artifacts against their expected identity or digest before
  use. Restrict writes to the appropriate trust scope, and keep secrets out of
  shared caches. Compare bytes and restore time as well as hit rate.
  [ClawHub Playwright cache](https://github.com/openclaw/clawhub/pull/4247) ·
  [fs-safe source-bound tarballs](https://github.com/openclaw/fs-safe/pull/1041) ·
  [GitHub caching behavior](https://docs.github.com/en/actions/concepts/workflows-and-actions/dependency-caching)
- **Separate payloads and reuse safe workers.** Split packages at real
  consumer boundaries. When worker startup dominates, retain only reusable
  runtime state and reset mocks, timers, handles, fixtures and environment
  between files. Run a cold control and an order-sensitive replay. Keep process
  isolation for tests that rely on it. For mobile smoke jobs, qualify a lean
  simulator against a stock simulator and verify the features the tests need.
  Qualify both cold controls and order-sensitive replays before retaining reused state.

## Balance work and qualify runner capacity

- **Preserve inventory when changing the matrix.** Keep the required aggregate
  status and compare exact test identities across old and new shards.
  Split homogeneous suites while retaining distinct modules as separate proof.
  Agent Skills split Windows hardening by native test identity. Use recent
  durations to balance slow shards, plus a minimum useful work size to avoid
  spending the gain on repeated setup. Measure the tail and total compute after
  the change.
  [Agent Skills Windows shards](https://github.com/openclaw/agent-skills/pull/278)
- **Right-size by job family.** Measure CPU, peak memory, disk, queue and
  elapsed time on representative cases. Keep bigger or isolated jobs where the
  workload requires it. ACPX scoped its smaller class to mock conformance.
  Restore a larger runner class when containment or smoke jobs hit memory or
  timeout pressure.
  A smaller machine that times out or delays critical feedback can cost more.
  [ACPX runner selection](https://github.com/openclaw/acpx/pull/979)
- **Treat capacity as its own experiment.** Measure admission, image readiness,
  dependency hydration, test execution and lease cleanup separately. On native
  macOS and Windows, prove the actual OS, architecture, toolchain and fixture
  contract the job needs. For owned or leased capacity, start with one isolated
  canary. Prove representative job success and failure, cancellation, cleanup and
  independent concurrent leases before expanding. A queued job, registered runner
  or successful Linux guest on Mac hardware proves only its own stage. Track
  held time and idle capacity when comparing owned hosts with rented runners.
