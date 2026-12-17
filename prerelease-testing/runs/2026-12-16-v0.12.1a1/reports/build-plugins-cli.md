# build-plugins-cli (Opus medium) — details in ../build-plugins-cli/NOTES.md
PASS: #8296 head order (dev/prod/export, +TW4), #8015 CSS minifier switch both ways, #8016, #8049, #8317 (fresh + in-place bump), #8307 (prev positive control crashes), #7906 forced exit, #7886, #8237, #8272, SitemapPlugin. CLI-16 still fixed.
- B1 (MEDIUM, regression, #7906): prod granian group SIGINT/SIGTERM exits 1 + "[ERROR] Unexpected exit from worker-1"; 0.12.0 exits 0. Suspected: Granian.shutdown override runs begin_cleanup/descendant_pids before super().shutdown(). → fix delegated (Fable medium).
- B2 (low, new setting): frontend_css_minifier="esbuild" loses precision with TailwindV4Plugin (@tailwindcss/postcss runs Lightning CSS); doc overclaims → DOCUMENT.
- B3 (low, pre-existing): path_ops.rm onerror chmods top dir to 0200 → .web/node_modules unreadable, every later init fails.
- B4 (low, pre-existing): gunicorn backend leaves orphans / bound port after SIGTERM.
- B5 (low, pre-existing): removing TailwindV4Plugin leaves stale postcss.config.js (ENT-47 variant).
- B6 (low, pre-existing): reflex init fetches AGENTS.md from a personal branch URL (agent-skills `aditya/agentsmd`, CANONICAL_URL in reflex_base/constants/config.py).
- anomalies: plugin stateful head component → raw ValueError traceback without naming the plugin; rx.Config(frontend_css_minifier="bogus") silently accepted (pre-existing pattern).
