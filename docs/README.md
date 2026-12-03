# Documentation index

Project knowledge base. `CLAUDE.md` (repo root) is the entry point; this is the map.

| Doc | Purpose |
|---|---|
| [HANDOFF.md](HANDOFF.md) | **Taking over on another machine?** Setup, state, blockers and next steps in one page |
| [PROGRESS.md](PROGRESS.md) | **Read first.** Current state, next steps, open questions, session log |
| [00-vision-and-requirements.md](00-vision-and-requirements.md) | Goals, scope, non-goals, functional/non-functional requirements |
| [01-architecture.md](01-architecture.md) | Layers, components, data flow, deployment |
| [02-domain-model.md](02-domain-model.md) | Accounts, sleeves, instruments, transactions, glossary (PL/EN) |
| [03-calculations.md](03-calculations.md) | Cost basis, FX, fees, returns (XIRR/TWR), dividends, tax estimate |
| [04-data-sources.md](04-data-sources.md) | FX and price providers, legal findings, symbol mapping |
| [05-xtb-import.md](05-xtb-import.md) | XTB export handling (format notes filled in from real samples) |
| [06-ibkr-import.md](06-ibkr-import.md) | IBKR plan (future) |
| [07-ui-and-mobile.md](07-ui-and-mobile.md) | Screens, design principles, mobile strategy |
| [08-testing-strategy.md](08-testing-strategy.md) | Test pyramid, fixtures, coverage gates |
| [09-git-workflow.md](09-git-workflow.md) | Branching, commits, PRs |
| [10-roadmap.md](10-roadmap.md) | Phased roadmap with checkboxes (UI-first, real data last) |
| [11-monitoring.md](11-monitoring.md) | Free self-hosted monitoring and smoothness budgets |
| [12-repository-structure.md](12-repository-structure.md) | Target production repo layout |
| [design/README.md](design/README.md) | Visual direction, tokens, motion, icon policy |
| [adr/](adr/) | Architecture decision records (0001-0007) |

Conventions: docs are English; Polish terms appear in the glossary. Mark uncertain
facts `unverified` and upgrade them to `verified` once confirmed against a real
export, official source, or test.
