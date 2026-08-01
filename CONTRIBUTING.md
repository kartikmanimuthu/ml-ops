# Contributing

Thanks for taking an interest. This is a reference stack, so changes that make
it easier to understand or safer to run are as welcome as new features.

## Setup

```bash
make install     # venv, dependencies, pre-commit hooks
make check       # lint, types, tests — the same gate CI runs
```

**The test suite runs offline and needs no AWS credentials.** That is unusual
for an infrastructure repository and worth knowing: you can develop and verify
most changes without an AWS account.

## Before opening a pull request

- [ ] `make check` passes
- [ ] No `Pulumi.<stack>.yaml` committed — only `Pulumi.example.yaml`
- [ ] No real account IDs, ARNs, profile names, hostnames or bucket names
- [ ] New configuration is documented in `Pulumi.example.yaml` and `docs/configuration.md`
- [ ] `CHANGELOG.md` updated

## How verification works here

The stack cannot be validated by deploying in CI — that would cost real money
and take hours. Correctness is instead pinned statically, and it is worth
understanding before you change infrastructure code:

**`tests/test_resource_inventory.py`** parses every `.py` file and extracts each
Pulumi resource constructor, its logical name, and every `pulumi.export` name,
comparing the result against `tests/baseline/resource_inventory.json`. Moving
code around cannot silently drop or rename a resource.

If your change *intentionally* adds, removes or renames a resource, regenerate
the baseline and say so in your pull request:

```bash
python -m tools.resource_inventory --write
```

Do not regenerate it to make a failing test pass. A failure you did not expect
means something was lost.

**`tests/test_signatures.py`** checks every call site in `llm_powerhouse/stacks/`
against the real signature of the function it calls. Components take keyword
arguments only, so a renamed parameter would otherwise surface at deploy time.

**`tests/test_imports.py`** imports every module. Component modules must be
import-pure — build resources inside `create_*` functions, never at module
level, or the other two tests cannot run.

## Layout

```
__main__.py                    composition + exports, nothing else
llm_powerhouse/
  config.py, tags.py
  components/<layer>/          one AWS concern each, a create_* function and an Outputs dataclass
  stacks/<layer>.py            composes a layer, returns a typed dataclass
docker/<image>/                one directory per image
scripts/                       operational helpers, not imported by the stack
tools/                         repo tooling (the inventory extractor)
```

Layers depend strictly downward: `platform` → `inference` → `gateway` →
`observability`. If a change would make a lower layer import from a higher one,
the component is in the wrong layer — move it rather than adding a back-edge.

## Adding a component

1. Add `llm_powerhouse/components/<layer>/<name>.py` with a `create_<name>()`
   function and a `<Name>Outputs` dataclass. Take a `tag_cfg: TagConfig` and tag
   everything through `make_tags`.
2. Call it from the matching `llm_powerhouse/stacks/<layer>.py` and add what it
   produces to that layer's outputs dataclass.
3. Run `python -m tools.resource_inventory --write`, review the diff, commit it.
4. Export anything operators need from `__main__.py` — as a literal
   `pulumi.export("name", value)` call, not through a loop.

## Commits

[Conventional Commits](https://www.conventionalcommits.org/): `feat:`, `fix:`,
`docs:`, `refactor:`, `test:`, `build:`, `ci:`, `chore:`.

Explain why in the body, not just what. The diff shows what changed.

## Reporting bugs

Use the issue templates. For a deployment failure, include your region, the
Pulumi and provider versions, the exact command, and the error — with account
IDs and ARNs redacted.

Security issues go through [SECURITY.md](SECURITY.md), not the issue tracker.
