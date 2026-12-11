# ADR-0007: Plain-CSS design system and hand-rolled SVG charts

- Status: accepted (2026-12-01); refines ADR-0001 (replaces Tailwind and ECharts)

## Context
Top priority is a beautiful, smooth UI. ADR-0001 planned Tailwind (needs a Node build step in dev,
CI, Docker and the self-hosted runner) and Apache ECharts (about 1 MB of JavaScript). The target
look is specific (thick donut with weight chips, soft cards, pill results), and the data volume is
tiny.

## Decision
- **Design system in plain CSS**: tokens as custom properties with `light-dark()` in
  `frontend/static/css/tokens.css`, component CSS on top. No build step; files are served as-is.
- **Charts as inline SVG generated on the server** from pure, unit-tested geometry functions
  (donut, area, bars). Animation via CSS; tiny vanilla JS only for tooltips.
- Third-party JS is limited to **htmx**, vendored with its registry integrity hash verified.
- The font (Inter, OFL; Plus Jakarta Sans until 2026-12-11) is self-hosted.

## Consequences
Smaller payload (about 50 KB font + ~50 KB htmx + a few KB own code), no Node toolchain, full control
of the visuals, and chart geometry is testable in Python. Cost: more own code to maintain and no
off-the-shelf interactive chart features; revisit if interactivity needs grow. Contrast of every
text/background token pair is enforced by a test.
