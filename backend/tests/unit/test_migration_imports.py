"""Applied revisions must not change when application code changes."""

import ast
from pathlib import Path

import pytest

MIGRATIONS = Path(__file__).parents[2] / "src/grocy/db/migrations"
PINNED = "grocy.db.migrations.pinned"
MODULES = sorted((MIGRATIONS / "versions").glob("*.py")) + sorted(
    (MIGRATIONS / "pinned").glob("*.py")
)


def _imports(path: Path) -> set[str]:
    names = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            names.add("." * node.level + (node.module or ""))
    return names


@pytest.mark.parametrize("path", MODULES, ids=lambda path: path.name)
def test_migration_modules_import_only_pinned_project_code(path: Path):
    live = {
        name
        for name in _imports(path)
        if name.startswith(".") or (name.split(".")[0] == "grocy" and name != PINNED)
        if not name.startswith(PINNED + ".")
    }
    assert not live, f"{path.name} imports live application code: {sorted(live)}"
