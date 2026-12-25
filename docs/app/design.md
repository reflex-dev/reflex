# Docs design foundations

Adapted from [the marketing design contract](https://github.com/reflex-dev/marketing/blob/main/design.md), `assets/tailwind-theme.css`, and the neutral ramp in `assets/marketing.css`.
The shared base is `packages/reflex-site-shared/src/reflex_site_shared/styles/assets/tailwind-theme.css`. Keep these app-specific overrides out of the shared theme so package documentation sites retain their own branding. Never edit generated `.web` files.

| Role | Classes |
| --- | --- |
| Page or control | `bg-background text-foreground` |
| Card | `bg-card text-card-foreground` |
| Quiet surface | `bg-muted` or `bg-accent` |
| Descriptive text | `text-muted-foreground` |
| Short metadata or placeholder | `text-subtle-foreground` |
| Primary action | `bg-primary text-primary-foreground hover:bg-primary-hover` |
| Control boundary | `border-border` |
| Quiet separator | `border-border-subtle` |
| Strong boundary | `border-border-strong` |
| Keyboard focus | `focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring` |

The design source is the "Docs · Wireframes" page of the Reflex Brand Definition file in Paper. Tokens for both themes live at the top of `assets/docs-theme.css`; use them instead of light and dark color pairs.

Styles are split by area, loaded in this order: `docs-theme.css` (tokens, frame, sidebar, page footer), `docs-header-theme.css` (header and phone menu), `docs-overlays-theme.css` (search, copy menu, feedback, 404, cookies), `docs-content.css` (article content), `docs-reference.css` (component reference), `docs-api.css` (API reference), `docs-browse.css` (index pages), `docs-previews.css` (drawn component previews) and `docs-landing.css` (homepage).

Use Inter for all text and Geist Mono for code, both bundled as subsetted variable WOFF2 files with metric-matched fallbacks. Article and index titles are 44/50 (36/42 on phones). Section headings are 26/32 in articles, 28/34 (26/32) in the API reference and 32/40 (26/36) on index pages. The homepage uses 56/60 (40/44) for its title and 32/38 (28/34) for sections. Article text is 16/26, labels 14/20, captions 13/20 and code 14/24 (13/24).

The frame is 1176px wide: a 248px sidebar, a 712px article and a 216px "On this page" column. Below 1024px the sidebar and page list move into the sticky page bar.

Controls are pills. Cards (`docs-card`) have a 16px radius and one hairline from `--docs-hairline`, never a border and a shadow together. Examples that need emphasis sit on the neutral grain (`docs-grain`). The dark theme separates canvas, panel, card, raised and selected surfaces by shade.

New UI must not use numbered primary/secondary colors. Their CSS aliases remain for internal controls and downstream consumers. Scope editorial rules to `.docs-heading`, `.docs-prose` and named hooks. Never target every heading, paragraph or button inside an article: live examples must retain their own typography and interactions. Respect reduced-motion preferences and keep focus indicators visible.

The header is 72px tall, or 56px on phones, with a 40px announcement above it. Offsets follow `--docs-header-height`; dismissal removes only the announcement contribution. Preserve the existing dismissal state.
