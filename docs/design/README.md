# Design direction

Source of truth for the app's look and feel. The direction was derived from third-party
reference screenshots that are intentionally **not stored in this repository** (copyright);
the style traits below are our own description of them, used as inspiration only. Tokens below
are a **draft** to be finalized in roadmap Phase 1 (design system) and accepted by the owner.

## What the owner likes (and does not)

- **Likes:** the diagrams (thick donut with floating weight chips, bar charts) and the
  tidy, pleasant, airy style.
- **Does not want:** too many different icons. Use a **very small, consistent icon set**
  (one line-icon family, ~10 icons total: navigation + a few actions). Prefer text labels,
  ticker chips and color over icons. No emoji, no decorative illustrations.
- **Top priority:** clarity and smoothness. No lag, no jank, loaders that feel fluid.

## Style traits (the target look)

| Trait | Observation | Our rule |
|---|---|---|
| Surface | White cards on a very light background, large corner radius (~20–28px), soft shadow or none | Cards `radius-xl`, shadow `sm` or border `1px` hairline |
| Hero chart | Thick **donut** (ring ~25% of radius), small gaps between segments, rounded segment ends, big result in the center | ECharts SVG ring (stroked arcs, flat ends, thin gaps; round caps break down on small slices); center shows value + period selector |
| Weight labels | Floating rounded **chips** around the ring: ticker/logo circle + `%` | Chips positioned outside ring; ticker abbreviations instead of logos (no logo assets needed) |
| Result display | Big percentage in a **pill**: green text on pale mint (gain), red on pale pink (loss) | Gain/loss pill component, always with sign (`+`/`−`), never color alone |
| Period control | Segmented tabs `1D 1W 1M 3M 1Y`, active one filled with accent | One reusable segmented control |
| Lists | Row = round ticker badge, bold ticker, grey name, weight %, result pill on the right | Same row anatomy, tabular numbers, right-aligned |
| Bars | Rounded orange bars on a saturated background (dividends) | Bars with rounded tops, muted gridlines, accent highlight for current month |
| Palette | Violet/indigo primary, mint/teal secondary, orange accent, pale tints of each | See tokens |
| Type | Rounded geometric sans, heavy weights for headings and key numbers | See tokens |
| Navigation | 4–5 item bottom bar on mobile | Left sidebar on desktop web, bottom bar on narrow screens |

## Draft tokens (to be finalized)

Colors (chosen by eye; verify contrast ≥ WCAG AA when finalizing):

| Token | Light | Use |
|---|---|---|
| `--bg` | `#F6F7FB` | App background |
| `--surface` | `#FFFFFF` | Cards |
| `--text` | `#14142B` | Primary text |
| `--text-muted` | `#6B6F85` | Secondary text |
| `--primary` | `#6C5CE7` | Primary accent (violet), active states |
| `--teal` | `#2EC4A6` | Positive / secondary series |
| `--teal-soft` | `#DDF6F0` | Gain pill background |
| `--orange` | `#F58B3A` | Accent series |
| `--red` | `#E5484D` | Loss text |
| `--red-soft` | `#FDE8EA` | Loss pill background |

Dark theme: derive by lowering surface luminance, keep hue; define in Phase 1.

Chart series order (sleeves and allocations): violet → teal → orange → light teal →
light violet → grey (`Other`). Colors must stay distinguishable for color-blind users
(labels carry the meaning too).

Typography: the system font on Apple devices, elsewhere **Inter** (variable, OFL licence), self-hosted, latin + latin-ext subsets
(~50 KB). Chosen for its friendly geometric shapes; revisit at the Phase 1 gate if the owner
prefers another. Numbers use `tabular-nums`.
Scale: 12 / 14 / 16 / 20 / 28 / 40; weights 500 / 600 / 700 / 800 for key figures.

Spacing: 4px base grid. Radius: 10 / 16 / 24 / 999 (pills).

## Motion and loading (smoothness rules)

- Skeleton loaders shaped like the final content (donut ring, list rows, cards);
  never a blank screen or a bare spinner. Shimmer subtle, ≤ 1.2s loop.
- Numbers and charts animate in (count-up, ring sweep) in 300–600ms with ease-out;
  respect `prefers-reduced-motion`.
- Page/section transitions through the View Transitions API and HTMX swaps with
  settle classes; no layout shift (reserve space, CLS ≈ 0).
- Perceived performance: render shell instantly, stream data in; cache aggressively;
  budgets in CI (see `../11-monitoring.md`): LCP < 1.5s, INP < 100ms, CLS < 0.05 on
  localhost.
- No animation that blocks interaction; 60fps target, animate `transform`/`opacity` only.

## Icons policy

One own simple line-icon family as an inline SVG sprite (`partials/icons.html`). Allowed set
(about a dozen): dashboard (grid), pie (sleeves), wallet (accounts), sliders (settings), sun/moon
(theme), plus chevron, check, info, list, upload when needed. Everything else is text or chips. Adding an icon needs a reason.

## Previewing the UI

- `make run`, then open `/` (dashboard), `/sleeves`, `/accounts`, `/settings` and `/design` (component gallery).
- `?theme=light|dark` forces a theme, `?motion=off` disables animations (stable screenshots),
  `?period=1D|1W|1M|3M|1Y` selects the dashboard period.
- In demo mode (the Docker default) the dashboard shows the synthetic ledger valued by the calculation
  engine, with a "Tryb demo" banner; without data it shows an explanation. Its htmx partial has a simulated
  latency (`MYPORTFOLIO_DEMO_LATENCY_MS`, default 350 ms) so the loaders can be judged.

## Components to build first (Phase 1 gallery at `/design`)

Card, Stat (label + value + delta pill), GainPill, SegmentedControl, TickerBadge,
PositionRow, DonutChart with weight chips, AreaChart (value over time), BarChart
(dividends), Skeleton variants, EmptyState, ErrorState, Toast, Table (dense),
Sidebar/BottomBar nav, Dialog.
