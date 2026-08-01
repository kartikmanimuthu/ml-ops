"""Statically extract the Pulumi resource graph declared by this program.

Walks every ``.py`` file under ``root``, finds calls that construct a Pulumi
resource, and records the constructor and the logical name. The logical name is
the first positional argument when it is a string literal; Pulumi requires it to
be one, so a ``<dynamic>`` result signals something worth inspecting.

Output is sorted, so it diffs byte-for-byte across a refactor that only moves
files around.
"""

from __future__ import annotations

import argparse
import ast
import json
import subprocess
import sys
from pathlib import Path

# Import aliases used in this program that carry Pulumi resource classes.
RESOURCE_ROOTS = {"aws", "awsx", "docker", "random", "command"}

EXCLUDE_DIRS = {
    ".git",
    "venv",
    ".venv",
    "__pycache__",
    "node_modules",
    ".pulumi",
    ".mypy_cache",
    ".ruff_cache",
    ".pytest_cache",
}

# Pulumi's generated *Args classes are PascalCase and live under the same
# namespaces as real resources, but they are constructor arguments, not
# resources, and take no logical name. Counting them as resources buries the
# 151 real ones under 163 nameless entries. They are tallied separately so a
# wholesale loss is still visible.
ARGS_SUFFIX = "Args"


def _dotted(node: ast.AST) -> str | None:
    """Render an attribute chain such as ``aws.ecs.Service`` back to a string."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    parts.append(node.id)
    return ".".join(reversed(parts))


def _is_resource_ctor(dotted: str) -> bool:
    """True for ``aws.ec2.Vpc``, false for ``aws.get_caller_identity``.

    Pulumi resource classes are PascalCase; data-source functions and helpers
    are snake_case. That convention is what separates them here.
    """
    head, _, tail = dotted.partition(".")
    if head not in RESOURCE_ROOTS or not tail:
        return False
    return dotted.rsplit(".", 1)[-1][:1].isupper()


def _first_string_arg(node: ast.Call) -> str:
    if node.args and isinstance(node.args[0], ast.Constant):
        value = node.args[0].value
        if isinstance(value, str):
            return value
    return "<dynamic>"


def _python_files(root: Path):
    """Yield the ``.py`` files that belong to this project.

    Prefers ``git ls-files``, because walking the filesystem picks up whatever
    the developer happens to have lying around. A virtualenv named anything
    other than ``venv`` puts thousands of site-packages modules into the scan
    and the baseline comparison fails for a reason that has nothing to do with
    the change under test.

    Falls back to a filtered walk when git is unavailable or ``root`` is not a
    repository.
    """
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z", "--", "*.py"],
            capture_output=True,
            check=True,
        )
        tracked = [root / p for p in result.stdout.decode().split("\0") if p]
        if tracked:
            yield from sorted(tracked)
            return
    except (OSError, subprocess.CalledProcessError):
        pass

    for path in sorted(root.rglob("*.py")):
        if any(part in EXCLUDE_DIRS for part in path.parts):
            continue
        yield path


def collect(root: Path) -> dict[str, list]:
    """Return the declared resource graph and export names under ``root``."""
    resources: list[dict[str, str]] = []
    exports: list[str] = []
    arg_types: list[str] = []

    for path in _python_files(root):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            dotted = _dotted(node.func)
            if dotted is None:
                continue
            if dotted == "pulumi.export":
                exports.append(_first_string_arg(node))
            elif _is_resource_ctor(dotted):
                if dotted.endswith(ARGS_SUFFIX):
                    arg_types.append(dotted)
                else:
                    resources.append({"ctor": dotted, "logical_name": _first_string_arg(node)})

    resources.sort(key=lambda r: (r["ctor"], r["logical_name"]))
    exports.sort()
    arg_types.sort()
    return {"resources": resources, "exports": exports, "arg_types": arg_types}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument(
        "--write",
        action="store_true",
        help="overwrite tests/baseline/resource_inventory.json instead of printing",
    )
    args = parser.parse_args()

    payload = collect(args.root)

    if args.write:
        target = args.root / "tests" / "baseline" / "resource_inventory.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(
            f"wrote {target} ({len(payload['resources'])} resources, "
            f"{len(payload['exports'])} exports, {len(payload['arg_types'])} arg types)"
        )
    else:
        json.dump(payload, sys.stdout, indent=2)
        sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
