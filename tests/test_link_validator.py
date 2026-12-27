from __future__ import annotations

import importlib.util
from pathlib import Path


def _load_link_validator():
    path = Path(__file__).resolve().parents[1] / "tools" / "link_validator.py"
    spec = importlib.util.spec_from_file_location("repository_link_validator", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_documentation_discovery_excludes_retained_runtime_trees(tmp_path: Path) -> None:
    project_doc = tmp_path / "docs" / "guide.md"
    script_doc = tmp_path / "scripts" / "helper" / "README.md"
    third_party = tmp_path / ".tmp" / "retained" / "venv" / "Lib" / "site-packages" / "package" / "README.md"

    for path, text in (
        (project_doc, "# Guide\n"),
        (script_doc, "# Helper\n"),
        (third_party, "[broken](../../../tools/missing.py)\n"),
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    validator = _load_link_validator()
    discovered = set(validator.find_documentation_files(tmp_path))

    assert project_doc in discovered
    assert script_doc in discovered
    assert third_party not in discovered
