# Lower-impact finding validation (0.12.1a1 → 0.12.1 final)

All regressions and blockers already have fix PRs: #8326 (sonner toast), #8327 (redis auth fail-fast), #8328 (dialog submit),
#8329 (sibling floors), #8330 (otel SDK diagnosis), #8331 (postcss pin). Do not touch those areas.

Run dir (this file's directory) = RUN. Per-cluster summaries: RUN/reports/<cluster>.md. Raw evidence, repro apps and drivers:
RUN/<cluster>/ (NOTES.md, app/, drivers/, probes/, logs/). Read RUN/AGENT_BRIEF.md "THIS PASS: macOS host overrides" for the
environment (venvs under SB=RUN/../../../../qa: `new` = 0.12.1a1, `prev` = 0.12.0; server helpers in $SB/bin; Node path; uv cache trap).

For each finding assigned to you:
1. Re-read the evidence, then reproduce it against the published packages (venv `new`) and baseline on `prev`. Pick ports
   from your assigned range. Stop only servers you started, by pid (never `pkill -f`).
2. Find the root cause in the source (the git checkout you run in is main; the train tag is `v0.12.1a1`).
3. Classify: regression vs pre-existing; real severity; user impact.
4. Recommend one of: FIX BEFORE 0.12.1 (only if it is a regression or clearly harmful, and the fix is small and low-risk),
   DEFER (file-worthy, fix later), DOCUMENT (release note / docs only), or NOT A BUG.
5. For FIX BEFORE 0.12.1: implement it in your worktree on a new branch from origin/main following CLAUDE.md
   (regression test that fails first, news fragment in the touched package's news/, ruff, pyright on touched files),
   push the branch and open a PR with `gh pr create --base main` (body ends with
   "🤖 Generated with [Claude Code](https://claude.com/claude-code)"; commits end with
   "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"). One PR per independent fix. Do not watch the PR.

Write your verdicts to RUN/reports/lowimpact-<your-group>.md (one section per finding: evidence, root cause with file:line,
classification, recommendation, PR URL if any). Do not commit in RUN; the parent commits it. Final message: a compact table
of finding → verdict → PR, then "PR <url>, head <sha>" lines for each PR opened.
