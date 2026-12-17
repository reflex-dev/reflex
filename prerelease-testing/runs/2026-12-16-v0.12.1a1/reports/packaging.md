# packaging (Opus medium) — explorer report summary
- PASS: pyi audit 22/22; sdist rebuilds radix/sonner/dataeditor/plotly/base match; mixed graphs a/a'/b run (b fails only old-radix behavior); stock pip/uv 3.11/3.12/3.14 + db; otel/hosting/workflow/feedback install+import; metadata sane.
- ISSUE P1 (medium, regression of PKG-05): reflex wheel floors radix>=0.12.0, sonner>=0.10.1, dataeditor>=0.10.2, plotly>=0.11.0 → stock installs/-U never get leaf fixes. Maintainer decision: raise floors before the final.
- ISSUE P2 (low, PKG-16 still broken, not regression): core sdist rebuild drops core/upload.pyi (build env resolves reflex-base 0.12.0; BackendEndpointVar import fails; exit 0).
- ISSUE P3 (low, pre-existing in hosting-cli 0.2.8/0.2.9): `reflex cloud scan` zips reflex.db, symlink targets outside tree, venvs not named venv.
- ISSUE P4 (low): reflex-otel instrumentation floors >=0.49b0 unsatisfiable with api>=1.37 (real floor 0.58b0).
Artifacts: ../packaging/
- PKG-05 fix: PR #8329
