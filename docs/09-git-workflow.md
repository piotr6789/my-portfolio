# 09 — Git workflow

Remote: **private** GitHub repo `piotr6789/my-portfolio`. Claude owns the whole git
structure: branches, commits, PRs and, with the owner's standing authorization (2026-12-01),
merging its own PRs with a merge commit once CI is green. Claude never force-pushes or rewrites
pushed history without explicit approval.

## Branching

- `main` is always green and releasable. No direct commits (only the initial one).
- Claude judges scope: a coherent feature, fix, or doc topic → its own branch;
  small follow-ups and review fixes → same branch.
- Names: `feat/<topic>`, `fix/<topic>`, `docs/<topic>`, `chore/<topic>`,
  `test/<topic>`, `refactor/<topic>`. Lowercase, hyphenated.
- Branch from up-to-date `main`. If a branch depends on another unmerged one, say so
  in the PR description.

## Commits

- **English**, imperative mood ("Add XTB cash operations parser").
- Title ≤ 72 chars, no trailing period. Body explains **what the commit implements and
  why** (wrap ~72).
- One logical change per commit; tests live in the same commit as the code they cover.
- **No `Co-Authored-By` and no AI attribution lines** in commits or PR descriptions.
- Never commit: `data/`, real broker exports, `.env`, databases, or the owner's real holdings,
  amounts, account identifiers and names (also not in commit messages or PR text).
  `make privacy-check` and CI enforce this; the CI also rejects `Co-Authored-By` trailers.
- Repo-local identity is set to `piotr6789` (not the global work identity).

## Pull requests

Create with `gh pr create`. English. Template:

```
## Summary
What this PR implements and why.

## Changes
- bullet list

## Testing
- how it was tested (commands, new tests)

## Notes
Follow-ups, docs updated (PROGRESS.md / roadmap), dependencies on other PRs.
```

Before opening: `make check` passes (it includes the privacy check); `docs/PROGRESS.md` and `docs/10-roadmap.md`
updated if state changed.
