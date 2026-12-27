from __future__ import annotations

from pathlib import Path

from scripts.validate_commit_message import validate

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_pre_commit_config_is_check_only_and_uses_maintained_tools() -> None:
    config = (REPO_ROOT / "config" / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    assert "ruff check ." in config
    assert "ruff format --check ." in config
    assert "entry: mypy" in config
    assert "validate_commit_message.py" in config
    assert "--fix" not in config
    assert "black" not in config.lower()
    assert "commitlint" not in config.lower()
    assert "end-of-file-fixer" not in config
    assert "trailing-whitespace" not in config


def test_black_is_not_a_duplicate_repository_formatter_dependency() -> None:
    requirements = (REPO_ROOT / "requirements-dev.txt").read_text(encoding="utf-8").lower().splitlines()
    assert not any(line.startswith("black") for line in requirements)


def test_local_validation_make_targets_are_available() -> None:
    makefile = (REPO_ROOT / "Makefile").read_text(encoding="utf-8")
    assert "lint-fix:" in makefile
    assert "hooks-install:" in makefile
    assert "hooks-check:" in makefile
    assert "container-smoke:" in makefile


def test_commit_message_validator_accepts_and_rejects_expected_shapes() -> None:
    assert validate("feat(close): add reviewer guidance\n")
    assert validate("docs: explain local validation\n")
    assert validate("Merge branch 'example'\n")
    assert not validate("update stuff\n")
    assert not validate("\n")
