"""Composition call sites must match the signatures they call.

Every component in this program is invoked with keyword arguments only. Renaming
a parameter during the module reshuffle would be caught by neither ruff nor mypy
(Pulumi's Output types defeat inference), and would surface only during a real
deployment. This walks the composition layer's AST, resolves each call back to
the function it imports, and checks the keywords against the real signature.
"""

from __future__ import annotations

import ast
import importlib
import inspect
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
STACKS_DIR = REPO_ROOT / "llm_powerhouse" / "stacks"

pytestmark = pytest.mark.skipif(
    not STACKS_DIR.exists(),
    reason="llm_powerhouse/stacks does not exist until Task 6",
)


def _import_map(tree: ast.Module) -> dict[str, str]:
    """Map each locally bound name to the module it was imported from."""
    mapping: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            if not node.module.startswith("llm_powerhouse"):
                continue
            for alias in node.names:
                mapping[alias.asname or alias.name] = node.module
    return mapping


def _call_sites(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    imports = _import_map(tree)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
            continue
        module_name = imports.get(node.func.id)
        if module_name is None:
            continue
        yield path, module_name, node.func.id, node


def _all_call_sites():
    if not STACKS_DIR.exists():
        return []
    sites = []
    for path in sorted(STACKS_DIR.glob("*.py")):
        sites.extend(_call_sites(path))
    return sites


def _ident(site) -> str:
    path, _module_name, func_name, node = site
    return f"{path.name}:{node.lineno}:{func_name}"


CALL_SITES = _all_call_sites()


def test_call_sites_were_found():
    assert CALL_SITES, "No llm_powerhouse call sites found in the composition layer"


@pytest.mark.parametrize("site", CALL_SITES, ids=_ident)
def test_call_site_matches_signature(site):
    _path, module_name, func_name, node = site
    func = getattr(importlib.import_module(module_name), func_name)
    if not callable(func) or inspect.isclass(func):
        pytest.skip(f"{func_name} is not a plain function")
    params = inspect.signature(func).parameters

    accepts_kwargs = any(p.kind is p.VAR_KEYWORD for p in params.values())
    supplied = {kw.arg for kw in node.keywords if kw.arg is not None}

    if not accepts_kwargs:
        unknown = supplied - set(params)
        assert not unknown, f"{func_name} does not accept {sorted(unknown)}"

    positional = len(node.args)
    required = [
        name
        for name, p in params.items()
        if p.default is p.empty and p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)
    ]
    missing = set(required[positional:]) - supplied
    assert not missing, f"{func_name} is missing required arguments {sorted(missing)}"
