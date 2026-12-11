"""Tests the deploy script's control flow (rollback, cleanup, backups) with a fake ``docker``.

No real Docker is touched: a shim on PATH records every call and fails on demand.
"""

import os
import shutil
import stat
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
DEPLOY = REPO_ROOT / "scripts" / "deploy.sh"

# The script runs with its shebang and a PATH shim, which Windows cannot do; CI covers it.
pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="needs a POSIX shell and exec bits")

FAKE_DOCKER = r"""#!/usr/bin/env bash
echo "$*|APP_IMAGE=${APP_IMAGE:-}" >> "$FAKE_LOG"
user="${MYPORTFOLIO_UID-unset}:${MYPORTFOLIO_GID-unset}"
[ -n "${FAKE_USER_LOG:-}" ] && echo "$user" >> "$FAKE_USER_LOG"
case "$1" in
  inspect) [ -n "${FAKE_PREV_IMAGE:-}" ] && echo "$FAKE_PREV_IMAGE" || exit 1 ;;
  compose)
    if [[ " $* " == *" up "* && "${FAKE_FAIL_IMAGE:-}" == "${APP_IMAGE:-}" ]]; then exit 1; fi ;;
  image)
    if [ "$2" = "ls" ]; then printf '%s\n' ${FAKE_IMAGES:-}; fi ;;
esac
exit 0
"""


@pytest.fixture
def sandbox(tmp_path: Path) -> dict[str, str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    shim = bin_dir / "docker"
    shim.write_text(FAKE_DOCKER)
    shim.chmod(shim.stat().st_mode | stat.S_IEXEC)
    data = tmp_path / "data"
    data.mkdir()
    (data / "portfolio.sqlite").write_text("x")
    return {
        **os.environ,
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "FAKE_LOG": str(tmp_path / "calls.log"),
        "DATA_DIR": str(data),
        "BACKUP_DIR": str(tmp_path / "backups"),
        "APP_VERSION": "newver",
    }


def run_deploy(env: dict[str, str]) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    result = subprocess.run(  # noqa: S603
        [str(DEPLOY)], env=env, capture_output=True, text=True, check=False
    )
    log = Path(env["FAKE_LOG"])
    return result, log.read_text(encoding="utf-8").splitlines() if log.exists() else []


def test_success_removes_old_images_and_keeps_the_new_one(sandbox: dict[str, str]) -> None:
    sandbox["FAKE_PREV_IMAGE"] = "myportfolio:oldver"
    sandbox["FAKE_IMAGES"] = "myportfolio:newver myportfolio:oldver myportfolio:older"

    result, calls = run_deploy(sandbox)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "rmi myportfolio:oldver|" in "\n".join(calls)
    assert "rmi myportfolio:older|" in "\n".join(calls)
    assert not any(c.startswith("rmi myportfolio:newver") for c in calls)
    assert any(c.startswith("image prune -f --filter label=") for c in calls)


def test_failed_healthcheck_rolls_back_and_removes_the_failed_image(
    sandbox: dict[str, str],
) -> None:
    sandbox["FAKE_PREV_IMAGE"] = "myportfolio:oldver"
    sandbox["FAKE_FAIL_IMAGE"] = "myportfolio:newver"
    sandbox["FAKE_IMAGES"] = "myportfolio:newver myportfolio:oldver"

    result, calls = run_deploy(sandbox)

    assert result.returncode == 1
    ups = [c for c in calls if " up " in f" {c} "]
    assert ups[0].endswith("APP_IMAGE=myportfolio:newver")
    assert ups[1].endswith("APP_IMAGE=myportfolio:oldver")  # rollback
    assert any(c.startswith("rmi myportfolio:newver") for c in calls)
    assert not any(c.startswith("rmi myportfolio:oldver") for c in calls)


def test_first_deploy_failure_has_nothing_to_roll_back_to(sandbox: dict[str, str]) -> None:
    sandbox["FAKE_FAIL_IMAGE"] = "myportfolio:newver"

    result, calls = run_deploy(sandbox)

    assert result.returncode == 1
    assert "no previous image" in result.stdout
    assert len([c for c in calls if " up " in f" {c} "]) == 1


def test_data_is_backed_up_and_old_backups_are_pruned(
    sandbox: dict[str, str], tmp_path: Path
) -> None:
    backups = tmp_path / "backups"
    backups.mkdir()
    for index in range(7):
        (backups / f"data-2020010{index}-000000.tar.gz").write_text("old")
        os.utime(backups / f"data-2020010{index}-000000.tar.gz", (index + 1, index + 1))
    sandbox["BACKUPS_TO_KEEP"] = "3"

    result, _ = run_deploy(sandbox)

    assert result.returncode == 0, result.stdout + result.stderr
    remaining = sorted(p.name for p in backups.glob("data-*.tar.gz"))
    assert len(remaining) == 3
    assert any(not name.startswith("data-2020") for name in remaining)  # fresh backup kept


FAKE_TAR = r"""#!/usr/bin/env bash
[ "$1" = "-czf" ] && [ "$2" != "-" ] && exit 2
exec "$REAL_TAR" "$@"
"""


def test_backup_is_piped_out_of_tar_and_skips_nested_backups(
    sandbox: dict[str, str], tmp_path: Path
) -> None:
    # GNU tar reads "C:/..." as an archive on a remote host, so the script must never hand tar the
    # archive name. This shim refuses that, which a Linux path alone would not reveal.
    shim = tmp_path / "bin" / "tar"
    shim.write_text(FAKE_TAR, encoding="utf-8")
    shim.chmod(shim.stat().st_mode | stat.S_IEXEC)
    real_tar = shutil.which("tar")
    assert real_tar is not None
    sandbox["REAL_TAR"] = real_tar
    nested = Path(sandbox["DATA_DIR"]) / "backups"
    nested.mkdir()
    (nested / "old.zip").write_text("x", encoding="utf-8")

    result, _ = run_deploy(sandbox)

    assert result.returncode == 0, result.stdout + result.stderr
    (archive,) = Path(sandbox["BACKUP_DIR"]).glob("data-*.tar.gz")
    with tarfile.open(archive) as bundle:
        names = bundle.getnames()
    assert "data/portfolio.sqlite" in names
    assert not any("old.zip" in name for name in names)


def container_users(env: dict[str, str], tmp_path: Path, system: str) -> set[str]:
    """The ``uid:gid`` the script hands to compose on a host whose ``uname -s`` is ``system``."""
    uname = tmp_path / "bin" / "uname"
    uname.write_text(f"#!/usr/bin/env bash\necho {system}\n", encoding="utf-8")
    uname.chmod(uname.stat().st_mode | stat.S_IEXEC)
    env.pop("MYPORTFOLIO_UID", None)
    env.pop("MYPORTFOLIO_GID", None)
    env["FAKE_USER_LOG"] = str(tmp_path / "users.log")

    result, _ = run_deploy(env)

    assert result.returncode == 0, result.stdout + result.stderr
    return set(Path(env["FAKE_USER_LOG"]).read_text(encoding="utf-8").split())


def test_on_windows_the_container_keeps_the_image_user(
    sandbox: dict[str, str], tmp_path: Path
) -> None:
    # Git Bash reports an id no other way of starting the app uses, so the files written by
    # `docker compose up` or the App Launcher would become read-only after a deploy.
    assert container_users(sandbox, tmp_path, "MINGW64_NT-10.0-26300") == {"unset:unset"}


def test_on_linux_the_container_runs_as_the_host_user(
    sandbox: dict[str, str], tmp_path: Path
) -> None:
    assert container_users(sandbox, tmp_path, "Linux") == {f"{os.getuid()}:{os.getgid()}"}
