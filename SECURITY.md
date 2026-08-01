# Security

## Reporting a vulnerability

Report privately through GitHub's security advisories:
**[Report a vulnerability](https://github.com/kartikmanimuthu/llm-powerhouse/security/advisories/new)**

Please do not open a public issue for a security problem.

Expect an acknowledgement within 5 working days and an assessment within 15.
If a fix is warranted it lands on `main` and is noted in `CHANGELOG.md`, with
credit unless you ask otherwise.

Only the latest release is supported.

## Security model of this stack

**This is a reference stack, not a hardened production deployment.** The
defaults favour a stack you can stand up and tear down cheaply. Several of them
are wrong for production, and you should change them deliberately rather than
discover them later.

### What the defaults do

| | |
|---|---|
| Inference ALB | **internal** — vLLM is not reachable from the internet |
| Gateway ALB | **internet-facing, port 80, no TLS** |
| Langfuse ALB | **internet-facing, port 80, no TLS** |
| GPU instances, gateway, workers | private subnets, NAT egress only |
| RDS, ElastiCache, ClickHouse | private subnets, security-group restricted |
| Secrets | AWS Secrets Manager, injected as ECS task secrets, never in task env |
| Bastion access | SSM Session Manager — no SSH key, no open port 22 |
| Encryption at rest | enabled on RDS, EFS, S3 and EBS root volumes |

### What you must change before production use

**No TLS.** Both public ALBs listen on port 80 in plaintext. Your LiteLLM API
key and every prompt and completion cross the internet unencrypted. Add an ACM
certificate and an HTTPS listener, and redirect 80 → 443.

**The gateway is open to the internet.** The public ALB security group accepts
`0.0.0.0/0`. Authentication is the LiteLLM master key alone. Restrict the
security group to known CIDRs, or put the ALB behind a WAF, or both.

**Langfuse is open to the internet.** It holds full prompt and completion text
for every request — often the most sensitive data in the whole system. Restrict
it at least as tightly as the gateway.

**RDS has `deletion_protection=False` and `skip_final_snapshot=True`.** A
`pulumi destroy` deletes the database immediately and permanently, with no
snapshot to recover from. This is deliberate — a reference stack you cannot
tear down cleanly is a liability — but it is the opposite of what you want for
data you care about. Change both before storing anything real.

**Spot instances are interruptible.** With `useSpot: true`, AWS can reclaim a
GPU node on two minutes' notice. The stack ships a termination handler that
drains the instance, but in-flight requests can still fail. Use
`onDemandBaseCapacity` to keep a floor of on-demand capacity.

### Secrets and this repository

`Pulumi.<stack>.yaml` is gitignored. It carries an `encryptionsalt` and secret
ciphertext, and committing it to a public repository publishes both — which,
combined with a weak or empty passphrase, is equivalent to publishing the
secret itself. Use `Pulumi.example.yaml` as your starting point and keep your
real stack config out of git.

Set a strong `PULUMI_CONFIG_PASSPHRASE`, or use a KMS key as the secrets
provider (`pulumi stack init --secrets-provider=awskms://...`).

CI runs `gitleaks` and a denylist check on every push and pull request.

## Reporting scope

Vulnerabilities in vLLM, LiteLLM, Langfuse, ClickHouse or Pulumi belong to those
projects. Report issues here when they concern how *this* stack configures or
composes them.
