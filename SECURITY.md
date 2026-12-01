# Security policy

This is a personal, local-first application: it stores financial data only on the owner's
machine and makes outbound requests only for public price and FX data.

- **Reporting a vulnerability:** open a private security advisory on GitHub
  (Security tab -> "Report a vulnerability"). Please do not open a public issue.
- **Never commit** real broker exports, databases, API keys or `.env` files. The history is
  scanned with gitleaks in CI.
- Dependencies are audited weekly (`pip-audit`) and updated through Dependabot.
