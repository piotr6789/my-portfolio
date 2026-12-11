"""Guards the self-hosted runner: on a public repository it must only ever run code that was
merged to ``main``. A pull request from a fork runs whatever workflow file it brings, so a
workflow on the owner's machine must never be reachable from a pull-request-like trigger."""

import re
from pathlib import Path

import pytest

WORKFLOWS = Path(__file__).resolve().parents[3] / ".github" / "workflows"
RISKY_TRIGGERS = (
    "pull_request",
    "pull_request_target",
    "issue_comment",
    "issues",
    "workflow_run",
    "fork",
    "watch",
)


def workflow_files() -> list[Path]:
    return sorted(WORKFLOWS.glob("*.yml"))


def triggers_block(text: str) -> str:
    return text.split("jobs:", 1)[0]


def test_workflows_exist() -> None:
    assert workflow_files()


@pytest.mark.parametrize("path", workflow_files(), ids=lambda p: p.name)
def test_self_hosted_runner_never_runs_untrusted_triggers(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    if "self-hosted" not in text:
        return
    for trigger in RISKY_TRIGGERS:
        assert not re.search(rf"^\s*{trigger}\s*:", triggers_block(text), re.MULTILINE), (
            f"{path.name} uses the self-hosted runner and the {trigger} trigger"
        )


def test_the_trigger_check_actually_detects_a_violation() -> None:
    risky = "on:\n  pull_request:\njobs:\n  x:\n    runs-on: [self-hosted]\n"
    assert re.search(r"^\s*pull_request\s*:", triggers_block(risky), re.MULTILINE)


def test_only_the_deploy_workflow_uses_the_self_hosted_runner() -> None:
    users = [p.name for p in workflow_files() if "self-hosted" in p.read_text(encoding="utf-8")]
    assert users == ["deploy.yml"]


def test_deploy_is_limited_to_main_in_this_repository() -> None:
    text = (WORKFLOWS / "deploy.yml").read_text(encoding="utf-8")
    assert "github.ref == 'refs/heads/main'" in text
    assert "github.repository == 'piotr6789/my-portfolio'" in text
    assert re.search(r"^\s*push:\s*\n\s*branches:\s*\[main\]", text, re.MULTILINE)


@pytest.mark.parametrize("path", workflow_files(), ids=lambda p: p.name)
def test_workflows_get_a_read_only_token_by_default(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert re.search(r"^permissions:\s*\n\s+contents:\s*read", text, re.MULTILINE), path.name


def test_deploy_picks_git_bash_on_windows_before_running_the_script() -> None:
    """A runner started with the system PATH resolves ``bash`` to WSL's, which cannot read the
    Windows path of the step script."""
    text = (WORKFLOWS / "deploy.yml").read_text(encoding="utf-8")
    git_bash = text.find(r"C:\Program Files\Git\bin")
    assert git_bash != -1
    assert "%GITHUB_PATH%" in text
    assert git_bash < text.index("./scripts/deploy.sh")
