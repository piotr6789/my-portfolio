# Publishing checklist (repository is private until the owner decides)

The repository holds no secrets in its current tree, but **its Git history and the GitHub pull-request
refs are not clean**: early commits mention owner-specific details and four third-party reference
screenshots (removed later by normal commits, which keeps the old objects). Flipping this repository
to public would publish all of it, and rewriting history does not help because GitHub keeps
`refs/pull/*`. The owner's e-mail in commit metadata is accepted.

## Steps
1. **Audit** the tree: `python3 scripts/privacy_check.py` (also runs in pre-commit and CI). Audit the
   history too: every commit and PR text against the local denylist (see the audit commands in
   PROGRESS.md, section "Going public").
2. **Fresh history.** Publish a squashed copy of the final tree to a new repository, not this one:
   ```
   git clone --no-local . ../my-portfolio-public && cd ../my-portfolio-public
   git checkout --orphan public && git add -A
   git commit -m "Initial public release"
   ```
   Push `public` as `main` of the new public repository, then run the audit there.
3. **Right after the repository is public** run `python3 scripts/harden_repo.py <owner/repo>`:
   approval for every outside contributor's workflow, read-only default token, secret scanning with
   push protection, Dependabot alerts and a `protect-main` ruleset (PR and the core checks required,
   no force-push, no deletion; the owner bypasses as admin so merging own green PRs keeps working).
   GitHub refuses most of these while the repo is private on a free plan, hence "right after".
4. **Self-hosted runner.** On a public repository it must only ever run code merged to `main`:
   `backend/tests/scripts/test_workflow_safety.py` fails the build if a workflow using it gets a
   pull-request-like trigger, and `deploy.yml` is limited to `refs/heads/main` of this repository.
   Register the runner for the new repository, keep it under a normal (non-admin) macOS account, and
   remove the old registration.
5. **License.** Choose one (for example MIT) and add `LICENSE`.
6. **Read the README once as a stranger would.** Local-only files (`.env`, `data/`,
   `.privacy-denylist.local`) are git-ignored and blocked by the privacy guard.
