#!/usr/bin/env bash
# Enable branch protection on main. Requires GitHub Pro or a public repository
# (a private repo on the free plan returns HTTP 403). Run once after making the repo public.
set -euo pipefail
REPO="${REPO:-piotr6789/my-portfolio}"
gh api -X PUT "repos/${REPO}/branches/main/protection" --input - <<'JSON'
{
  "required_status_checks": {
    "strict": false,
    "contexts": ["Lint, types, tests", "Privacy and commit hygiene", "Docker build and smoke test"]
  },
  "enforce_admins": false,
  "required_pull_request_reviews": {"required_approving_review_count": 0},
  "restrictions": null,
  "allow_force_pushes": false,
  "allow_deletions": false
}
JSON
