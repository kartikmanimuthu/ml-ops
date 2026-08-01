"""Every component module must import cleanly and declare no resources on import.

Importing a component module must be a pure operation: resource construction
belongs inside the ``create_*`` functions. This matters beyond tidiness, because
``tests/test_signatures.py`` imports these modules to read their signatures, and
that would fail outright if importing tried to talk to Pulumi's engine.
"""

from __future__ import annotations

import importlib
import pkgutil
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
PACKAGE_DIR = REPO_ROOT / "llm_powerhouse"

pytestmark = pytest.mark.skipif(
    not PACKAGE_DIR.exists(),
    reason="llm_powerhouse package does not exist until Task 5",
)


def _module_names() -> list[str]:
    import llm_powerhouse

    return [
        name
        for _, name, _ in pkgutil.walk_packages(llm_powerhouse.__path__, prefix="llm_powerhouse.")
    ]


def test_package_has_modules():
    assert len(_module_names()) >= 30, "Expected at least 30 modules after the split"


@pytest.mark.parametrize("module_name", _module_names() if PACKAGE_DIR.exists() else [])
def test_module_imports_cleanly(module_name: str):
    importlib.import_module(module_name)
