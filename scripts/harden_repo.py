"""Apply the GitHub-side protections for a public repository (run once, right after it goes public).

Several of these settings are refused while the repo is private on a free plan, so run this
immediately after the visibility is changed. It is idempotent. Needs `gh` logged in as the owner.

    python3 scripts/harden_repo.py [owner/repo]
"""

import json
import subprocess
import sys

REPO = sys.argv[1] if len(sys.argv) > 1 else "piotr6789/my-portfolio"
REQUIRED_CHECKS = [
    "Lint, types, tests",
    "Privacy and commit hygiene",
    "Docker build and smoke test",
]


def gh(*args: str, body: dict[str, object] | None = None) -> bool:
    cmd = ["gh", "api", *args]
    if body is not None:
        cmd += ["--input", "-"]
    run = subprocess.run(
        cmd, input=json.dumps(body) if body is not None else None, text=True, capture_output=True
    )
    status = "ok " if run.returncode == 0 else "FAIL"
    print(f"[{status}] {' '.join(args)}")
    if run.returncode != 0:
        print("       " + (run.stdout + run.stderr).strip().splitlines()[0])
    return run.returncode == 0


def existing_ruleset_id() -> str | None:
    run = subprocess.run(
        ["gh", "api", f"repos/{REPO}/rulesets", "--jq", '.[]|select(.name=="protect-main")|.id'],
        text=True,
        capture_output=True,
    )
    return run.stdout.strip() or None


def main() -> int:
    ruleset = {
        "name": "protect-main",
        "target": "branch",
        "enforcement": "active",
        "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
        # The owner stays admin (bypass), so merging their own green PRs keeps working.
        "bypass_actors": [{"actor_id": 5, "actor_type": "RepositoryRole", "bypass_mode": "always"}],
        "rules": [
            {"type": "deletion"},
            {"type": "non_fast_forward"},
            {
                "type": "pull_request",
                "parameters": {
                    "required_approving_review_count": 0,
                    "dismiss_stale_reviews_on_push": True,
                    "require_code_owner_review": False,
                    "require_last_push_approval": False,
                    "required_review_thread_resolution": False,
                },
            },
            {
                "type": "required_status_checks",
                "parameters": {
                    "strict_required_status_checks_policy": False,
                    "required_status_checks": [{"context": c} for c in REQUIRED_CHECKS],
                },
            },
        ],
    }
    ruleset_id = existing_ruleset_id()
    ok = [
        # Workflows from outside contributors need the owner's approval before they run at all.
        gh(
            "-X",
            "PUT",
            f"repos/{REPO}/actions/permissions/fork-pr-contributor-approval",
            body={"approval_policy": "all_external_contributors"},
        ),
        # The default token is read-only and Actions cannot approve pull requests.
        gh(
            "-X",
            "PUT",
            f"repos/{REPO}/actions/permissions/workflow",
            body={
                "default_workflow_permissions": "read",
                "can_approve_pull_request_reviews": False,
            },
        ),
        gh(
            "-X",
            "PATCH",
            f"repos/{REPO}",
            body={
                "security_and_analysis": {
                    "secret_scanning": {"status": "enabled"},
                    "secret_scanning_push_protection": {"status": "enabled"},
                }
            },
        ),
        gh("-X", "PUT", f"repos/{REPO}/vulnerability-alerts"),
        gh("-X", "PUT", f"repos/{REPO}/automated-security-fixes"),
        gh(
            "-X",
            "PUT" if ruleset_id else "POST",
            f"repos/{REPO}/rulesets/{ruleset_id}" if ruleset_id else f"repos/{REPO}/rulesets",
            body=ruleset,
        ),
    ]
    print("\nAll applied." if all(ok) else "\nSome steps failed: review the lines above.")
    return 0 if all(ok) else 1


if __name__ == "__main__":
    raise SystemExit(main())
