# Changelog coverage, 0.12 train at v0.12.0a2

Every entry under a heading dated 2026-12-04 or later in each package CHANGELOG.md at `v0.12.0a2` (191 entries), matched by PR number against every text file in the a1 and a2 run directories (`scripts/extract.py`, `cover.py`, `classify.py`). A match means a campaign artifact names the PR; the a2 analysis below separates entries that were only reviewed on paper.

| class | entries |
|---|---|
| exercised or reviewed in a campaign artifact | 101 |
| runtime bug fix never run (bugfix_sweep_a2) | 52 |
| tooling, docs text or type-checker only | 15 |
| reflex-workflow / build-sdk (separate packages; downstream_a2 smoke) | 11 |
| performance change never measured (bugfix_sweep_a2) | 7 |
| Windows only (not testable here) | 2 |
| dependency floor, checked statically (preflight/NOTES.md) | 2 |
| iOS only (not testable here) | 1 |

21 of the "exercised or reviewed" entries were named only in planning or guide-review documents: the a2 changes (#8132, #8141, #8156, #8030, #8115, #8117), which the a2 clusters test, and the guide's var-operation, backend-var, og:image and data_table claims (#7638, #7656, #7902, #7908, #8006, #8041, #8056, #8071, #8098, #7992), which `guide_claims_a2` runs in a browser.

| pkg | kind | PR | class | where |
|---|---|---|---|---|
| reflex | Bug Fixes | #8132 | C | a2/CAMPAIGN_STATE.md; a2/GUIDE_RECHECK.md |
| reflex | Bug Fixes | #8141 | C | a2/CAMPAIGN_STATE.md; a2/GUIDE_RECHECK.md |
| reflex | Bug Fixes | #8156 | C | a2/CAMPAIGN_STATE.md; a2/GUIDE_RECHECK.md |
| reflex | Performance | #8030 | C | a2/CAMPAIGN_STATE.md |
| reflex | Breaking Changes | #7313 | C | a1/CAMPAIGN_STATE.md; a1/FINDINGS.md; a1/bgstate; a1/reports |
| reflex | Breaking Changes | #7381 | C | a1/CAMPAIGN_STATE.md; a1/FINDINGS.md; a1/GUIDE_REVIEW.md; a1/bgstate; a1/guide; a1/reports; a2/triage |
| reflex | Breaking Changes | #7540 | C | a1/CAMPAIGN_STATE.md; a1/FINDINGS.md; a1/RELEASE_PLAN.md; a1/enterprise; a1/forms_upload; a1/reports; a1/streams; a1/upg |
| reflex | Breaking Changes | #7761 | C | a1/CAMPAIGN_STATE.md; a1/FINDINGS.md; a1/reports; a1/streams |
| reflex | Breaking Changes | #7905 | C | a1/CAMPAIGN_STATE.md; a1/FINDINGS.md; a1/RELEASE_PLAN.md; a1/reports; a1/upgrade; a2/CAMPAIGN_STATE.md; a2/triage |
| reflex | Breaking Changes | #7970 | C | a1/CAMPAIGN_STATE.md; a1/bgstate; a1/upgrade |
| reflex | Breaking Changes | #8089 | C | a1/CAMPAIGN_STATE.md; a1/sessions |
| reflex | Deprecations | #8079 | C | a1/CAMPAIGN_STATE.md; a1/reports; a1/upgrade |
| reflex | Features | #7033 | C | a1/CAMPAIGN_STATE.md; a1/bgstate; a1/reports |
| reflex | Features | #7361 | C | a1/CAMPAIGN_STATE.md; a1/FINDINGS.md; a1/streams; a2/triage |
| reflex | Features | #7362 | C | a1/CAMPAIGN_STATE.md; a1/forms_upload; a1/reports |
| reflex | Features | #7761 | C | a1/CAMPAIGN_STATE.md; a1/FINDINGS.md; a1/reports; a1/streams |
| reflex | Features | #7955 | C | a1/CAMPAIGN_STATE.md; a1/FINDINGS.md; a1/reports; a1/streams |
| reflex | Features | #8090 | C | a1/CAMPAIGN_STATE.md; a1/forms_upload |
| reflex | Bug Fixes | #6841 | C | a1/FINDINGS.md; a1/bgstate; a1/reports |
| reflex | Bug Fixes | #7144 | C | a1/CAMPAIGN_STATE.md; a1/FINDINGS.md; a1/GUIDE_REVIEW.md; a1/RELEASE_PLAN.md; a1/guide; a1/reports; a2/CAMPAIGN_STATE.md |
| reflex | Bug Fixes | #7233 | R |  |
| reflex | Bug Fixes | #7308 | R |  |
| reflex | Bug Fixes | #7364 | C | a1/CAMPAIGN_STATE.md; a1/FINDINGS.md; a1/bgstate; a1/enterprise; a1/forms_upload; a1/reports; a2/triage |
| reflex | Bug Fixes | #7381 | C | a1/CAMPAIGN_STATE.md; a1/FINDINGS.md; a1/GUIDE_REVIEW.md; a1/bgstate; a1/guide; a1/reports; a2/triage |
| reflex | Bug Fixes | #7713 | C | a1/CAMPAIGN_STATE.md; a1/FINDINGS.md; a1/GUIDE_REVIEW.md; a1/bgstate; a1/reports |
| reflex | Bug Fixes | #7714 | R |  |
| reflex | Bug Fixes | #7743 | C | a1/reports; a1/upgrade |
| reflex | Bug Fixes | #7769 | C | a1/FINDINGS.md; a1/bgstate; a1/reports |
| reflex | Bug Fixes | #7776 | C | a1/FINDINGS.md; a1/bgstate; a1/reports |
| reflex | Bug Fixes | #7829 | R |  |
| reflex | Bug Fixes | #7849 | R |  |
| reflex | Bug Fixes | #7867 | R |  |
| reflex | Bug Fixes | #7880 | R |  |
| reflex | Bug Fixes | #7892 | R |  |
| reflex | Bug Fixes | #7895 | W |  |
| reflex | Bug Fixes | #7903 | R |  |
| reflex | Bug Fixes | #7905 | C | a1/CAMPAIGN_STATE.md; a1/FINDINGS.md; a1/RELEASE_PLAN.md; a1/reports; a1/upgrade; a2/CAMPAIGN_STATE.md; a2/triage |
| reflex | Bug Fixes | #7908 | C | a1/GUIDE_REVIEW.md |
| reflex | Bug Fixes | #7912 | R |  |
| reflex | Bug Fixes | #7921 | C | a1/reports; a1/upgrade |
| reflex | Bug Fixes | #7938 | R |  |
| reflex | Bug Fixes | #7947 | R |  |
| reflex | Bug Fixes | #7958 | C | a1/FINDINGS.md; a1/GUIDE_REVIEW.md; a1/RELEASE_PLAN.md; a1/reports; a1/upgrade; a2/CAMPAIGN_STATE.md; a2/triage |
| reflex | Bug Fixes | #7960 | R |  |
| reflex | Bug Fixes | #7962 | W |  |
| reflex | Bug Fixes | #7964 | C | a1/CAMPAIGN_STATE.md; a1/FINDINGS.md; a1/bgstate; a1/reports |
| reflex | Bug Fixes | #7969 | R |  |
| reflex | Bug Fixes | #8006 | C | a1/GUIDE_REVIEW.md |
| reflex | Bug Fixes | #8025 | C | a1/reports; a1/upgrade |
| reflex | Bug Fixes | #8028 | C | a1/FINDINGS.md; a1/reports |
| reflex | Bug Fixes | #8038 | D |  |
| reflex | Bug Fixes | #8042 | R |  |
| reflex | Bug Fixes | #8048 | R |  |
| reflex | Bug Fixes | #8048 | R |  |
| reflex | Bug Fixes | #8054 | R |  |
| reflex | Bug Fixes | #8060 | R |  |
| reflex | Bug Fixes | #8090 | C | a1/CAMPAIGN_STATE.md; a1/forms_upload |
| reflex | Performance | #6162 | P |  |
| reflex | Performance | #7060 | P |  |
| reflex | Performance | #7945 | P |  |
| reflex | Performance | #8048 | P |  |
| reflex | Documentation | #7865 | T |  |
| reflex | Miscellaneous | #7314 | C | a1/bgstate; a1/reports |
| reflex | Miscellaneous | #8086 | C | a1/reports; a1/upgrade |
| reflex-base | Features | #8115 | C | a2/CAMPAIGN_STATE.md |
| reflex-base | Features | #8115 | C | a2/CAMPAIGN_STATE.md |
| reflex-base | Features | #8117 | C | a2/CAMPAIGN_STATE.md |
| reflex-base | Bug Fixes | #8141 | C | a2/CAMPAIGN_STATE.md; a2/GUIDE_RECHECK.md |
| reflex-base | Breaking Changes | #7364 | C | a1/CAMPAIGN_STATE.md; a1/FINDINGS.md; a1/bgstate; a1/enterprise; a1/forms_upload; a1/reports; a2/triage |
| reflex-base | Breaking Changes | #7540 | C | a1/CAMPAIGN_STATE.md; a1/FINDINGS.md; a1/RELEASE_PLAN.md; a1/enterprise; a1/forms_upload; a1/reports; a1/streams; a1/upg |
| reflex-base | Deprecations | #7381 | C | a1/CAMPAIGN_STATE.md; a1/FINDINGS.md; a1/GUIDE_REVIEW.md; a1/bgstate; a1/guide; a1/reports; a2/triage |
| reflex-base | Features | #7313 | C | a1/CAMPAIGN_STATE.md; a1/FINDINGS.md; a1/bgstate; a1/reports |
| reflex-base | Features | #7314 | C | a1/bgstate; a1/reports |
| reflex-base | Features | #7315 | C | a1/CAMPAIGN_STATE.md; a1/bgstate; a1/reports |
| reflex-base | Features | #7361 | C | a1/CAMPAIGN_STATE.md; a1/FINDINGS.md; a1/streams; a2/triage |
| reflex-base | Features | #7362 | C | a1/CAMPAIGN_STATE.md; a1/forms_upload; a1/reports |
| reflex-base | Features | #7362 | C | a1/CAMPAIGN_STATE.md; a1/forms_upload; a1/reports |
| reflex-base | Features | #7363 | C | a1/CAMPAIGN_STATE.md; a1/FINDINGS.md; a1/reports; a1/streams |
| reflex-base | Features | #7734 | R |  |
| reflex-base | Features | #8079 | C | a1/CAMPAIGN_STATE.md; a1/reports; a1/upgrade |
| reflex-base | Features | #8090 | C | a1/CAMPAIGN_STATE.md; a1/forms_upload |
| reflex-base | Bug Fixes | #7017 | R |  |
| reflex-base | Bug Fixes | #7362 | C | a1/CAMPAIGN_STATE.md; a1/forms_upload; a1/reports |
| reflex-base | Bug Fixes | #7638 | C | a1/GUIDE_REVIEW.md |
| reflex-base | Bug Fixes | #7656 | C | a1/GUIDE_REVIEW.md |
| reflex-base | Bug Fixes | #7699 | R |  |
| reflex-base | Bug Fixes | #7700 | T |  |
| reflex-base | Bug Fixes | #7706 | R |  |
| reflex-base | Bug Fixes | #7743 | C | a1/reports; a1/upgrade |
| reflex-base | Bug Fixes | #7759 | R |  |
| reflex-base | Bug Fixes | #7777 | R |  |
| reflex-base | Bug Fixes | #7783 | R |  |
| reflex-base | Bug Fixes | #7788 | R |  |
| reflex-base | Bug Fixes | #7794 | C | a1/FINDINGS.md; a1/RELEASE_PLAN.md; a1/preflight; a1/reports; a1/streams |
| reflex-base | Bug Fixes | #7794 | C | a1/FINDINGS.md; a1/RELEASE_PLAN.md; a1/preflight; a1/reports; a1/streams |
| reflex-base | Bug Fixes | #7794 | C | a1/FINDINGS.md; a1/RELEASE_PLAN.md; a1/preflight; a1/reports; a1/streams |
| reflex-base | Bug Fixes | #7794 | C | a1/FINDINGS.md; a1/RELEASE_PLAN.md; a1/preflight; a1/reports; a1/streams |
| reflex-base | Bug Fixes | #7794 | C | a1/FINDINGS.md; a1/RELEASE_PLAN.md; a1/preflight; a1/reports; a1/streams |
| reflex-base | Bug Fixes | #7823 | R |  |
| reflex-base | Bug Fixes | #7853 | I |  |
| reflex-base | Bug Fixes | #7866 | R |  |
| reflex-base | Bug Fixes | #7887 | R |  |
| reflex-base | Bug Fixes | #7890 | R |  |
| reflex-base | Bug Fixes | #7893 | T |  |
| reflex-base | Bug Fixes | #7902 | C | a1/GUIDE_REVIEW.md |
| reflex-base | Bug Fixes | #7904 | R |  |
| reflex-base | Bug Fixes | #7907 | C | a1/CAMPAIGN_STATE.md; a1/FINDINGS.md; a1/bgstate; a1/reports |
| reflex-base | Bug Fixes | #7908 | C | a1/GUIDE_REVIEW.md |
| reflex-base | Bug Fixes | #7914 | R |  |
| reflex-base | Bug Fixes | #7917 | R |  |
| reflex-base | Bug Fixes | #7920 | R |  |
| reflex-base | Bug Fixes | #7920 | R |  |
| reflex-base | Bug Fixes | #7936 | T |  |
| reflex-base | Bug Fixes | #7942 | T |  |
| reflex-base | Bug Fixes | #7946 | R |  |
| reflex-base | Bug Fixes | #7957 | R |  |
| reflex-base | Bug Fixes | #7961 | R |  |
| reflex-base | Bug Fixes | #7966 | T |  |
| reflex-base | Bug Fixes | #7967 | T |  |
| reflex-base | Bug Fixes | #7968 | R |  |
| reflex-base | Bug Fixes | #7992 | C | a1/GUIDE_REVIEW.md |
| reflex-base | Bug Fixes | #8006 | C | a1/GUIDE_REVIEW.md |
| reflex-base | Bug Fixes | #8022 | R |  |
| reflex-base | Bug Fixes | #8041 | C | a1/GUIDE_REVIEW.md |
| reflex-base | Bug Fixes | #8056 | C | a1/GUIDE_REVIEW.md |
| reflex-base | Bug Fixes | #8061 | C | a1/CAMPAIGN_STATE.md; a1/FINDINGS.md; a1/reports; a1/sessions |
| reflex-base | Bug Fixes | #8071 | C | a1/GUIDE_REVIEW.md |
| reflex-base | Bug Fixes | #8080 | D |  |
| reflex-base | Bug Fixes | #8086 | C | a1/reports; a1/upgrade |
| reflex-base | Performance | #7583 | C | a1/CAMPAIGN_STATE.md; a1/FINDINGS.md; a1/bgstate; a1/reports |
| reflex-base | Performance | #7870 | C | a1/CAMPAIGN_STATE.md; a1/FINDINGS.md; a1/GUIDE_REVIEW.md; a1/RELEASE_PLAN.md; a1/enterprise; a1/guide; a1/reports; a1/st |
| reflex-base | Performance | #7878 | P |  |
| reflex-base | Performance | #7987 | P |  |
| reflex-base | Performance | #8074 | P |  |
| reflex-base | Miscellaneous | #7794 | C | a1/FINDINGS.md; a1/RELEASE_PLAN.md; a1/preflight; a1/reports; a1/streams |
| reflex-build-sdk | Features | #8149 | WF |  |
| reflex-build-sdk | Features | #8107 | WF |  |
| reflex-components-code | Bug Fixes | #7710 | C | a1/preflight |
| reflex-components-core | Breaking Changes | #7364 | C | a1/CAMPAIGN_STATE.md; a1/FINDINGS.md; a1/bgstate; a1/enterprise; a1/forms_upload; a1/reports; a2/triage |
| reflex-components-core | Breaking Changes | #7540 | C | a1/CAMPAIGN_STATE.md; a1/FINDINGS.md; a1/RELEASE_PLAN.md; a1/enterprise; a1/forms_upload; a1/reports; a1/streams; a1/upg |
| reflex-components-core | Features | #7362 | C | a1/CAMPAIGN_STATE.md; a1/forms_upload; a1/reports |
| reflex-components-core | Features | #8051 | R |  |
| reflex-components-core | Bug Fixes | #7710 | C | a1/preflight |
| reflex-components-core | Bug Fixes | #7724 | C | a1/CAMPAIGN_STATE.md; a1/FINDINGS.md; a1/RELEASE_PLAN.md; a1/forms_upload; a1/reports; a1/upgrade |
| reflex-components-core | Bug Fixes | #7890 | R |  |
| reflex-components-core | Bug Fixes | #7941 | R |  |
| reflex-components-core | Bug Fixes | #7944 | R |  |
| reflex-components-core | Bug Fixes | #7957 | R |  |
| reflex-components-core | Documentation | #7930 | T |  |
| reflex-components-core | Documentation | #7979 | T |  |
| reflex-components-dataeditor | Bug Fixes | #7710 | C | a1/preflight |
| reflex-components-dataeditor | Bug Fixes | #7884 | R |  |
| reflex-components-gridjs | Bug Fixes | #7710 | C | a1/preflight |
| reflex-components-gridjs | Bug Fixes | #8098 | C | a1/GUIDE_REVIEW.md |
| reflex-components-lucide | Bug Fixes | #7710 | C | a1/preflight |
| reflex-components-markdown | Bug Fixes | #7710 | C | a1/preflight |
| reflex-components-moment | Bug Fixes | #7710 | C | a1/preflight |
| reflex-components-plotly | Breaking Changes | #7408 | R |  |
| reflex-components-plotly | Deprecations | #7408 | R |  |
| reflex-components-plotly | Features | #7408 | R |  |
| reflex-components-plotly | Bug Fixes | #7408 | R |  |
| reflex-components-plotly | Bug Fixes | #7710 | C | a1/preflight |
| reflex-components-radix | Features | #7859 | C | a1/CAMPAIGN_STATE.md; a1/forms_upload; a1/reports |
| reflex-components-radix | Features | #7931 | C | a1/forms_upload; a1/reports |
| reflex-components-radix | Bug Fixes | #6876 | C | a1/FINDINGS.md; a1/forms_upload; a1/reports |
| reflex-components-radix | Bug Fixes | #7710 | C | a1/preflight |
| reflex-components-radix | Bug Fixes | #7724 | C | a1/CAMPAIGN_STATE.md; a1/FINDINGS.md; a1/RELEASE_PLAN.md; a1/forms_upload; a1/reports; a1/upgrade |
| reflex-components-radix | Bug Fixes | #8047 | C | a1/forms_upload; a1/reports |
| reflex-components-radix | Documentation | #7930 | T |  |
| reflex-components-react-player | Bug Fixes | #7710 | C | a1/preflight |
| reflex-components-recharts | Bug Fixes | #7710 | C | a1/preflight |
| reflex-components-recharts | Documentation | #7930 | T |  |
| reflex-components-sonner | Bug Fixes | #7710 | C | a1/preflight |
| reflex-components-sonner | Bug Fixes | #7786 | C | a1/FINDINGS.md; a1/RELEASE_PLAN.md; a1/reports; a1/upgrade |
| reflex-components-sonner | Bug Fixes | #7824 | R |  |
| reflex-components-sonner | Bug Fixes | #8018 | C | a1/FINDINGS.md; a1/RELEASE_PLAN.md; a1/reports; a1/upgrade |
| reflex-docgen | Bug Fixes | #8091 | T |  |
| reflex-hosting-cli | Miscellaneous | #8163 | T |  |
| reflex-hosting-cli | Miscellaneous | #8128 | T |  |
| reflex-release | Features | #7794 | C | a1/FINDINGS.md; a1/RELEASE_PLAN.md; a1/preflight; a1/reports; a1/streams |
| reflex-release | Bug Fixes | #7923 | T |  |
| reflex-workflow | Features | #8099 | WF |  |
| reflex-workflow | Features | #8111 | WF |  |
| reflex-workflow | Features | #8112 | WF |  |
| reflex-workflow | Features | #8113 | WF |  |
| reflex-workflow | Features | #8114 | WF |  |
| reflex-workflow | Features | #8116 | WF |  |
| reflex-workflow | Features | #8117 | C | a2/CAMPAIGN_STATE.md |
| reflex-workflow | Features | #8118 | WF |  |
| reflex-workflow | Features | #8119 | WF |  |
| reflex-workflow | Bug Fixes | #8114 | WF |  |
