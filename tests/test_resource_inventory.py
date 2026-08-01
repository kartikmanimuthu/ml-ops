"""The declared resource graph must survive the refactor unchanged.

Tasks 4-6 relocate 31 modules and decompose the program entrypoint. None of
that may add, drop, or rename a Pulumi resource or a stack export. Because the
stack is destroyed and this repo has no AWS credentials in CI, that guarantee
has to be established statically: extract the graph from the source text, and
compare it to a baseline captured before anything moved.
"""

from __future__ import annotations

import json
from pathlib import Path

from tools.resource_inventory import collect

REPO_ROOT = Path(__file__).resolve().parent.parent
BASELINE = REPO_ROOT / "tests" / "baseline" / "resource_inventory.json"


def test_resource_graph_matches_baseline():
    current = collect(REPO_ROOT)
    expected = json.loads(BASELINE.read_text(encoding="utf-8"))

    assert current["resources"] == expected["resources"], (
        "The set of declared Pulumi resources changed. If this is intentional, "
        "regenerate with: python -m tools.resource_inventory --write"
    )
    assert current["exports"] == expected["exports"], (
        "The set of pulumi.export names changed. Export names are part of the "
        "public interface of the stack and must survive the refactor."
    )
    assert current["arg_types"] == expected["arg_types"], (
        "The set of Pulumi *Args constructors changed. These are not resources, "
        "but losing one means a resource lost part of its configuration."
    )


def test_baseline_is_not_truncated():
    """Guards against a baseline regenerated from a partially-moved tree.

    The counts below are what the pre-refactor tree actually declares. A
    regeneration that produces materially fewer means the tool ran while files
    were mid-move, and the resulting baseline would rubber-stamp the loss.
    """
    expected = json.loads(BASELINE.read_text(encoding="utf-8"))
    assert len(expected["resources"]) == 151
    assert len(expected["exports"]) == 32
    assert len({r["ctor"] for r in expected["resources"]}) == 46
