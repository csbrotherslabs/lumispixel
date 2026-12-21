# LumisPixel premium public design system — HP1

## Direction and boundaries

Cinematic editorial photography meets precise software presentation. The public site communicates the photography experience first, with technology supporting it. Retain the official logo and existing repository imagery; no new brand mark or unlicensed photography is introduced in HP1.

The canonical implementation for new premium public components is `static/css/public_premium_design.css`. It uses the opt-in body class `lpp-public`, `--lpp-*` tokens and `lpp-*` component classes. Initially only `templates/index.html` opts in. Do not override `--color-*` legacy tokens or `--lp-*` workspace tokens; never load this stylesheet into authenticated workspace, client gallery or account templates. Existing public sections remain on the legacy design until migrated. The original `docs/design/design-system.md` remains applicable to those sections.

## Palette

| Role | Hex | Application |
|---|---|---|
| Obsidian | #141313 | Cinematic backgrounds |
| Ivory | #F5F0E9 | Editorial light surfaces, dark-surface text |
| White | #FFFFFF | Clean product cards, primary CTA text |
| Burgundy | #921333 | Primary actions and light-surface accents |
| Champagne | #D6B77C | Dark-surface editorial emphasis, focus |
| Ink | #211D1A | Light-surface headings |
| Muted light | #625951 | Light-surface supporting text |
| Muted dark | #C5BDB2 | Dark-surface supporting text |

Use semantic variables `--lpp-bg`, `--lpp-fg`, `--lpp-muted`, `--lpp-accent`, `--lpp-border`, and `--lpp-focus`. A section with `data-lpp-theme="dark"` changes these roles locally. Champagne is not a light-background text color. Burgundy CTA text is white; on dark surfaces the primary button uses a visible border/focus treatment. Do not use color alone to convey status.

## Typography, spacing and motion

Use existing Playfair Display for editorial headings and Sora for readable product copy and navigation; fallback fonts are supplied. No additional font requests or animation libraries are introduced. Fluid display and section sizes use clamp, spacing is tokenized, and containers are capped at 1440px with fluid gutters. Prefer photography with appropriate crop and visible focal subject. Motion is optional, short and purposeful; honor prefers-reduced-motion. HP11 handles scroll-driven storytelling, not HP1.

## Reusable CSS primitives

- `lpp-section`, `lpp-container`, `lpp-stack`, `lpp-grid`, `lpp-panel`: section and layout composition.
- `lpp-display`, `lpp-heading`, `lpp-kicker`, `lpp-copy`, `lpp-editorial`: semantic type roles. Use one h1 per page and h2 for sections.
- `lpp-actions`, `lpp-button lpp-button--primary`, `lpp-button lpp-button--outline`, `lpp-text-link`: real links or native buttons with visible focus, meaningful labels and at least 44px target height. A disabled link must omit href; prefer native disabled buttons for actions. Do not use dummy links.
- Keep feature-specific selectors shallow. For legacy conflicts use opt-in selectors, not global overrides. New sections should consume these primitives directly. The temporary closing CTA compatibility selectors can be removed once HP9 replaces that section.

## Rollout and verification

HP1 applies tokens to the existing desktop and mobile closing CTA without changing destinations, media, pricing, or feature availability. The homepage viewport permits zoom. Other pages retain existing viewport behavior pending their own accessibility review. This is a foundation and first adoption, not the completed homepage.

Future phases migrate navigation (HP2), hero (HP3), platform (HP4), intelligence (HP5), workflow (HP6), galleries (HP7), marketplace (HP8), pricing and conversion (HP9), footer (HP10), motion (HP11), accessibility/SEO/performance (HP12), and regression (HP13).

Use real route names and existing pricing configuration; preserve availability notices for planned AI and paid plans. Illustrative previews must be clearly identified. Do not fabricate customer ratings, revenue, or capabilities. Preserve authentication and workspace routing. Confirm 320–390px narrow, tablet and wide desktop layouts, 200% zoom, keyboard focus, reduced motion, and contrast; verify legacy routes and workspace remain unchanged. No changes merge to dev until the homepage is approved and CI passes.
