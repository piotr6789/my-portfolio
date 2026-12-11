# 07 — UI and mobile

## Design principles

- Clean and calm: lots of whitespace, one accent color, numbers right-aligned and
  tabular (`font-variant-numeric: tabular-nums`).
- Light + dark theme following the OS.
- Polish formatting: `1 234,56 zł`, dates `30.11.2026`; colors for gain/loss are
  accompanied by sign/arrow (not color alone).
- Always show *as-of* date for prices and flag stale ones.
- Responsive from day one (mobile-first CSS) so the web app already works on a phone
  in the local network.

## Screens (web, milestone order)

1. **Dashboard**: total value (PLN), total gain, XIRR, sleeve split (donut),
   value-over-time chart, top movers, "needs attention" banner.
2. **Sleeves**: Core / Satellite / Contracts tabs with position tables.
3. **Accounts**: per-account summary (IKE, PLN, EUR, USD), cash balances, fees paid.
4. **Position detail**: lots, cost basis, P/L split (instrument vs FX), dividends.
5. **Import**: upload file, preview, result summary, issues list.
6. **Instruments**: mapping (provider symbols, sleeve, price unit) editor.
7. **Dividends**, **Fees**, **Tax estimate** (taxable accounts; estimate disclaimer).
8. **Settings**: API keys status, base currency display, targets.

## Frontend tech

Server-rendered Jinja2 + HTMX for interactivity, a plain-CSS design system for styling and
server-rendered inline SVG for charts. Rationale: stays in Python, no Node/SPA build chain, tiny
payload, fast to iterate (`adr/0001`, `adr/0007`). The JSON API stays the stable contract for other clients.

## Mobile — recommendation

The owner asked which language is best for mobile. Recommendation, in order:

1. **Phase 1 — responsive web + PWA** (installable, "Add to Home Screen"). Reuses
   everything, zero extra codebase; fits a read-mostly dashboard used at home on the
   same network. Needs HTTPS only if used outside LAN (use Tailscale rather than
   exposing a port).
2. **Phase 2 (only if native feel is needed) — Flutter (Dart)**. Best single codebase
   for iOS+Android with polished UI and charts; consumes the existing `/api`.
   Alternative: React Native (TypeScript) if the owner prefers the JS ecosystem
   (closer to Angular/TS skills). Python-native mobile options (Kivy/BeeWare) are not
   recommended for a polished UI.

Decided 2026-12-11 (ADR-0011): the PWA, with a separate light screen at `/m` (value, sleeves, holdings,
results) and the last figures kept on the phone. Native stays an option, and the architecture still keeps the
business logic behind `/api` and `services`.

### Setting up the phone (once)

1. Install Tailscale on the PC and on the phone and sign in with the same account.
2. On the PC: `tailscale serve --bg 8010`. It prints an `https://<pc>.<tailnet>.ts.net` address, reachable
   only from the owner's devices. Never use `tailscale funnel`: it publishes to the internet and the app has
   no login.
3. On the phone open that address plus `/m`, then Safari: Share, Add to Home Screen (Android: Chrome menu,
   Install app). The icon opens the phone screen.
