# upgrade (Opus high) — details in ../upgrade/
- PASS: 7 reflex-examples apps upgraded in place 0.12.0 → 0.12.1a1 (and cold), no page/status changes; vite bumped to 8.3.8 in package.json, node_modules and lockfiles.
- U1 (low, regression): Reflex pins postcss 8.5.30, vite 8.3.8 needs ^8.5.32 → npm nests a second postcss 8.5.35 under node_modules/vite in every app. Fix: PR #8331.
- Confirms PKG-05 (old sibling floors; fixed by #8329).
