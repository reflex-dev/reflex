# Changelog handling for the final (release-from-prerelease reuses alpha sections verbatim via collapse_prereleases)
Fragments already materialized into the v0.12.1a1 sections on r/pre-2026.12.16-49950470818 are NOT re-read from main. PRs that edit/delete those fragments on main:
- #8328 deletes packages/reflex-components-radix/news/+dialog-close-untyped-submit.breaking.md → hand-remove the "Breaking Changes" entry from radix CHANGELOG v0.12.1a1 section on the train branch.
- #8327 rewords news/ #8138 redis fragment → hand-edit root CHANGELOG v0.12.1a1 entry on the train branch.
- #8326 edits packages/reflex-components-sonner/news/+toast-above-dialog.bugfix.md → hand-edit sonner CHANGELOG v0.12.1a1 entry.
- Merging main into the train branch will hit modify/delete conflicts on these fragments (deleted by materialization, modified on main): resolve by deleting the fragment and editing the CHANGELOG section instead.
- Add a migration sentence for StringVar.replace regex $1/$& (vars-compiler V1).
- PKG-05: raise reflex's floors on radix/sonner/dataeditor/plotly to the train versions before the final.
- otel 0.2.2a1 CHANGELOG breaking entry needs hand-edit on the train branch if #otel fix rewords it.
