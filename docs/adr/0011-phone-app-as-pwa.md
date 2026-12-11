# ADR-0011: The phone app is a PWA with its own light screen, reached over Tailscale

Date: 2026-12-11. Status: accepted (owner's decision).

## Context

On the phone the owner wants one thing: open the app and see at once the portfolio value, the
structure, the split into sleeves and the gains and losses. No settings, no accounts. It must work on
iOS and Android and feel instant.

All figures are computed by the owner's PC (the ledger, the price history and the engine live there), so
any phone client, native or not, waits for the PC. A native app would not be faster, would need a second
codebase, and on iOS would need a paid Apple developer account (free sideloading expires after 7 days).

## Decision

1. **PWA** (installable from Safari and Chrome, works on both systems), reusing the server-rendered app.
2. A separate **phone screen at `/m`**, which is also the PWA's `start_url`: value and result for a period,
   a bar and rows for the sleeves, and every holding with its result in the period. No navigation, no
   htmx, no charts: about 6 KB of CSS and 2 KB of script.
3. **Instant opening.** `/m` is an empty shell without any figure, which the service worker serves from
   its cache and renews in the background. The figures come from `/partials/mobile`; `js/mobile.js` keeps
   the last ones per period in the phone's `localStorage` and paints them immediately, then replaces them
   with fresh ones (and says "stan z hh:mm" when the PC cannot be reached). The owner agreed that the
   amounts of the last view stay on the phone, inside the app's own storage.
4. **Access over Tailscale** (`tailscale serve`, never `funnel`): a private tunnel between the owner's
   devices with HTTPS, which a PWA needs. The container keeps listening on `127.0.0.1` only.
   There is still no login: the tailnet is the access control, so it must contain only the owner's own
   devices, and nothing is ever published to the internet.

## Consequences

- The PC has to be on and online when the phone refreshes; the cached view covers the rest.
- A lost phone shows the last view (amounts only, no ledger); screen lock and the OS protect it.
- A native app stays an option only if the PWA proves too limited, which is not expected.
