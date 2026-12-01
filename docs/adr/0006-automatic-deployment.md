# ADR-0006: Automatic deployment on merge to main

- Status: accepted (2026-12-01); implementation in roadmap Phase 0

## Context
The app runs in Docker on the owner's own computer. The owner wants a merged PR to
update the running container automatically, and the superseded image to be removed once
the new one is running successfully. The default branch is `main` ("master" in the
owner's wording).

## Decision
- **GitHub Actions with a self-hosted runner** on the owner's machine (free, no inbound
  ports, no registry needed, private repo only). A workflow triggered by `push` to `main`:
  1. check out, build the image tagged with the commit SHA,
  2. back up `data/`, run DB migrations,
  3. `docker compose up -d` with the new tag,
  4. wait until the container healthcheck (`/ready`) passes,
  5. on success delete older images of this app (keep only the running one); on failure
     leave the previous container and image untouched (rollback) and fail the workflow.
- The workflow never runs for pull requests, and the runner is used only by this private repo
  (a self-hosted runner executing untrusted PR code would be a security risk).
- CI (lint, types, tests, build) stays on GitHub-hosted runners and gates merges; deployment
  runs only after a merge.

## Alternatives considered
- Registry (GHCR) + an auto-updater container (e.g. Watchtower): fewer moving parts on the host,
  but no healthcheck-gated rollback and the tool's maintenance status is uncertain (verify).
- Manual `docker compose pull/up`: what the owner wants to avoid.

## Consequences
Deploys happen only while the owner's computer and Docker are running; if it is off, the
deploy runs when the runner next connects (verify queue behaviour). Runner setup is a one-time
manual step documented in the README during Phase 0.
