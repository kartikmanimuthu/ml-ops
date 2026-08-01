## What and why

<!-- What changed, and what problem it solves. The diff shows what; explain why. -->

## Checklist

- [ ] `make check` passes
- [ ] No `Pulumi.<stack>.yaml` committed — only `Pulumi.example.yaml`
- [ ] No real account IDs, ARNs, profile names, hostnames or bucket names
- [ ] New configuration documented in `Pulumi.example.yaml` and `docs/configuration.md`
- [ ] `CHANGELOG.md` updated

## Resource graph

- [ ] This change does not alter the AWS resource graph
- [ ] This change alters it, `tools/resource_inventory.py --write` was rerun, and the baseline diff is included below and explained

<!--
Regenerating the baseline to silence a failing test hides a real loss.
Only regenerate when you intended the change.
-->

## Verification

<!--
CI verifies statically and cannot deploy. If you deployed this against a real
AWS account, say so and what you observed. If you did not, say that too.
-->
