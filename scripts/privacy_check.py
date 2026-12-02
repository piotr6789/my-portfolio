#!/usr/bin/env python3
"""Fail if files contain data that must never be committed (see CLAUDE.md section 7).

Checks:
  * forbidden paths (local data, backups, databases, env files, keys, the local denylist itself)
  * spreadsheet/CSV files outside ``backend/tests/fixtures`` (likely broker exports)
  * secret values in env templates (.env.example): keys/tokens/passwords belong in .env
  * content patterns: IBAN-like numbers, private keys, personal e-mail addresses,
    account-number-like values next to the word "account"/"konto"
  * a LOCAL, untracked denylist (``.privacy-denylist.local``, one term per line) for things
    that cannot be written in a tracked file, such as the owner's real holdings or names

Suppress a single line with the marker ``privacy-ignore``.
Usage: privacy_check.py [--staged | --since REF]   (default: every tracked/untracked file)
"""

from __future__ import annotations

import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

DENYLIST_FILE = ".privacy-denylist.local"
FIXTURES_PREFIX = "backend/tests/fixtures/"

FORBIDDEN_PATH_PATTERNS = [
    re.compile(r"(^|/)data/"),
    re.compile(r"(^|/)backups/"),
    re.compile(r"(^|/)imports/"),
    re.compile(r"(^|/)\.env($|\.(?!example$))"),
    re.compile(r"\.(sqlite3?|db|pem|key|p12|pfx)$"),
    re.compile(r"(^|/)\.privacy-denylist\.local$"),
]
EXPORT_SUFFIXES = (".csv", ".xlsx", ".xls")
# Formats the content scan cannot read: a real broker export hidden in one of them would pass
# unnoticed, so they are refused everywhere, fixtures included (convert to a text fixture).
OPAQUE_SUFFIXES = (".xlsx", ".xls", ".xlsm", ".ods", ".pdf", ".zip", ".docx", ".parquet")
# Screenshots and photos may show real balances: images belong only to the app's own assets.
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".heic", ".bmp", ".tiff")
IMAGE_ALLOWED_PREFIX = "frontend/static/"

ALLOWED_EMAIL_DOMAINS = ("example.com", "users.noreply.github.com", "noreply.github.com")
CONTENT_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("IBAN-like number", re.compile(r"\b[A-Z]{2}\d{2}(?:\s?\d{4}){5,7}\b")),
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    (
        "account number next to 'account'/'konto'",
        re.compile(r"(?i)\b(account|konto|konta)\b[^\n]{0,20}?\b\d{6,}\b"),
    ),
]
ENV_TEMPLATE_NAMES = (".env.example", ".env.sample", ".env.template")
SECRET_ASSIGNMENT = re.compile(
    r"^\s*#?\s*([A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD|PASSWD)[A-Z0-9_]*)\s*=\s*(\S.*?)\s*$"
)
PLACEHOLDER_HINTS = ("change", "your", "example", "placeholder", "xxx", "todo", "<", "...")
EMAIL = re.compile(r"\b[\w.+-]+@([\w-]+(?:\.[\w-]+)+)\b")
IGNORE_MARKER = "privacy-ignore"


@dataclass(frozen=True)
class Violation:
    path: str
    line: int
    rule: str

    def __str__(self) -> str:
        location = self.path if self.line == 0 else f"{self.path}:{self.line}"
        return f"{location}: {self.rule}"


def load_denylist(root: Path) -> list[str]:
    path = root / DENYLIST_FILE
    if not path.exists():
        return []
    terms = (line.strip() for line in path.read_text(encoding="utf-8").splitlines())
    return [t.lower() for t in terms if t and not t.startswith("#")]


def check_path(path: str, denylist: list[str]) -> list[Violation]:
    found: list[Violation] = []
    if any(p.search(path) for p in FORBIDDEN_PATH_PATTERNS):
        found.append(Violation(path, 0, "forbidden path (local data, secrets or database)"))
    if path.lower().endswith(EXPORT_SUFFIXES) and not path.startswith(FIXTURES_PREFIX):
        found.append(Violation(path, 0, "spreadsheet/CSV outside tests fixtures (broker export?)"))
    if path.lower().endswith(OPAQUE_SUFFIXES):
        found.append(
            Violation(path, 0, "opaque file the privacy scan cannot read (use a text fixture)")
        )
    if path.lower().endswith(IMAGE_SUFFIXES) and not path.startswith(IMAGE_ALLOWED_PREFIX):
        found.append(Violation(path, 0, "image outside frontend/static (could show real data)"))
    lowered = path.lower()
    found.extend(
        Violation(path, 0, "path contains a locally denylisted term")
        for term in denylist
        if term in lowered
    )
    return found


def _is_placeholder(value: str) -> bool:
    lowered = value.strip("'\"").lower()
    return not lowered or any(hint in lowered for hint in PLACEHOLDER_HINTS) or set(lowered) <= {"*"}


def check_content(path: str, text: str, denylist: list[str]) -> list[Violation]:
    found: list[Violation] = []
    is_env_template = path.rsplit("/", 1)[-1] in ENV_TEMPLATE_NAMES
    for number, line in enumerate(text.splitlines(), start=1):
        if IGNORE_MARKER in line:
            continue
        if is_env_template:
            match = SECRET_ASSIGNMENT.match(line)
            if match and not _is_placeholder(match.group(2)):
                found.append(
                    Violation(path, number, f"real value for {match.group(1)} in an env template "
                              "(secrets belong in the git-ignored .env)")
                )
        for rule, pattern in CONTENT_RULES:
            if pattern.search(line):
                found.append(Violation(path, number, rule))
        for match in EMAIL.finditer(line):
            if not match.group(1).lower().endswith(ALLOWED_EMAIL_DOMAINS):
                found.append(Violation(path, number, "e-mail address"))
        lowered = line.lower()
        found.extend(
            Violation(path, number, "locally denylisted term")
            for term in denylist
            if re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", lowered)
        )
    return found


def scan(root: Path, paths: list[str]) -> list[Violation]:
    denylist = load_denylist(root)
    violations: list[Violation] = []
    for rel in paths:
        violations.extend(check_path(rel, denylist))
        if rel == DENYLIST_FILE:
            continue  # never scan (or print) the contents of the local denylist itself
        file = root / rel
        if not file.is_file():
            continue
        try:
            text = file.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue  # binary or unreadable: path rules above still applied
        violations.extend(check_content(rel, text, denylist))
    return violations


def _git(root: Path, *args: str) -> list[str]:
    result = subprocess.run(  # noqa: S603
        ["git", *args],  # noqa: S607
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )
    return [line for line in result.stdout.splitlines() if line]


def select_paths(root: Path, argv: list[str]) -> list[str]:
    if "--staged" in argv:
        return _git(root, "diff", "--cached", "--name-only", "--diff-filter=ACMR")
    if "--since" in argv:
        ref = argv[argv.index("--since") + 1]
        return _git(root, "diff", "--name-only", "--diff-filter=ACMR", f"{ref}...HEAD")
    return _git(root, "ls-files", "--cached", "--others", "--exclude-standard")


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    root = Path(_git(Path.cwd(), "rev-parse", "--show-toplevel")[0])
    violations = scan(root, select_paths(root, argv))
    if violations:
        print("privacy check FAILED - sensitive data must not be committed:", file=sys.stderr)
        for violation in violations:
            print(f"  {violation}", file=sys.stderr)
        print(f"Suppress a false positive with the marker '{IGNORE_MARKER}'.", file=sys.stderr)
        return 1
    print("privacy check passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
