"""Validate a commit message without a Node/commitlint dependency."""

from __future__ import annotations

import re
import sys
from pathlib import Path

CONVENTIONAL = re.compile(
    r"^(build|chore|ci|docs|feat|fix|perf|refactor|revert|style|test)"
    r"(\([a-z0-9._/-]+\))?(!)?: .{1,100}$"
)
ALLOWED_AUTOMATED_PREFIXES = ("Merge ", "Revert ", "fixup! ", "squash! ")


def validate(message: str) -> bool:
    lines = message.splitlines()
    first_line = lines[0].strip() if lines else ""
    return bool(first_line) and (
        first_line.startswith(ALLOWED_AUTOMATED_PREFIXES) or CONVENTIONAL.fullmatch(first_line) is not None
    )


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: validate_commit_message.py <commit-message-file>", file=sys.stderr)
        return 2

    message = Path(args[0]).read_text(encoding="utf-8")
    if validate(message):
        return 0

    print(
        "Commit message must use Conventional Commits, for example: feat(close): add reviewer guidance",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
