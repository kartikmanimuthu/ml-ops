# Architecture

Four layers, each a Python module under `llm_powerhouse/stacks/` exposing one
`build()` function that returns a typed dataclass. Dependencies run strictly
downward: `platform` → `inference` → `gateway` → `observability`. Nothing in a
lower layer imports from a higher one.

`__main__.py` composes them and does nothing else:

```python
platform_out = platform.build(cfg, tag_cfg)
inference_out = inference.build(cfg, tag_cfg, platform_out)
gateway_out = gateway.build(cfg, tag_cfg, platform_out, inference_out)
observability_out = observability.build(cfg, tag_cfg, platform_out, inference_out)
```

## Why these four

The layers are drawn along dependency seams, not by AWS service type. Three
placements are worth explaining because the obvious alternative creates a cycle:

**The ECR registry and the model S3 bucket are in `platform`, not `inference`.**
IAM policies grant against both, and IAM is a platform concern used by every
layer. The registry also holds the gateway's image, not just the inference
images. Putting them in `inference` would force `platform` to depend on
`inference`.

**RDS is in `platform`, not `gateway`.** One Postgres instance backs both
LiteLLM (keys, spend tracking, config) and Langfuse (traces, users, projects).
It is shared data infrastructure that two layers consume.

**CloudWatch monitoring is in `observability`, not `platform`.** Its alarms read
the inference cluster's utilisation and the ALB's target-group health, so it
cannot be created before them. It is also the same concern as Langfuse — one
watches the infrastructure, the other watches the traffic.

## Network

One VPC across two availability zones, with three subnet tiers:

| Tier | Contains | Egress |
|---|---|---|
| Public | The three ALBs, the bastion | Internet gateway |
| Private | GPU instances, LiteLLM, Langfuse web/worker, ClickHouse | NAT gateway |
| Isolated | RDS, ElastiCache | None |

A single NAT gateway serves both AZs. That is a deliberate cost choice — a NAT
per AZ is the availability-correct answer and roughly doubles that line item.

Nothing that holds data or runs a model is reachable from the internet. The only
public entry points are the gateway ALB and the Langfuse ALB.

## Inference

vLLM runs on EC2 rather than Fargate for one reason: **Fargate has no GPUs.**
The GPU tier is therefore an ECS cluster backed by autoscaling groups of
`g5` instances, with two capacity providers — one spot, one on-demand — so you
can mix them via `useSpot` and `onDemandBaseCapacity`.

Two services run on that cluster:

- **`llm-powerhouse-gemma-4-it`** on container port 8000, serving whatever
  `model` names from HuggingFace.
- **`llm-powerhouse-custom-gemma-4`** on port 8001, serving your own weights.
  Its entrypoint pulls a `.tar.gz` from S3 on first start, unpacks it to
  `MODEL_DIR`, and serves it under `SERVED_MODEL_NAME`.

Both mount the same EFS filesystem at the HuggingFace cache path. This matters
more than it looks: model weights are gigabytes, a cold download adds many
minutes to task startup, and without a shared cache every task on every instance
pays that cost again. With it, the download happens once.

Bridge networking with dynamic host ports lets more than one task share an
instance. The internal ALB routes port 8000 and 8001 to the two target groups.

### Spot termination

When AWS reclaims a spot instance it emits a two-minute warning. The handler
(`llm_powerhouse/components/inference/spot_termination.py`) catches that EventBridge event and
drains the container instance, so ECS stops scheduling onto it and moves tasks
away rather than having them killed mid-request. In-flight requests can still
fail — two minutes is not always enough to finish a long generation — which is
what `onDemandBaseCapacity` is for.

## Gateway

LiteLLM on Fargate, behind the public ALB. It is the only component that needs
to be reachable, and it presents one OpenAI-compatible surface over every model
behind it: one base URL, one key, per-key spend limits, and automatic trace
export to Langfuse.

It reaches the vLLM services through the internal ALB by DNS name, injected as
`INTERNAL_ALB_DNS` and substituted into the LiteLLM config at container start.
That indirection is what lets you add or remove models without rebuilding
anything.

This is the only image Pulumi builds. The two vLLM images are several gigabytes
and are pushed manually from the bastion — building them inside a deployment
loop would make every `pulumi up` unbearable. The `ecr_push_*` stack outputs
carry the exact commands.

## Observability

**CloudWatch** covers the infrastructure: GPU cluster CPU and memory, ALB 5xx
rates, target health, with alarms on an SNS topic. Subscribe an address to that
topic — nothing is subscribed by default, so alarms fire into a void until you
do.

**Langfuse** covers the traffic, and needs four backing services of its own:

| | |
|---|---|
| Postgres | shared with LiteLLM, in the platform layer |
| ClickHouse | analytical store for traces, on ECS with EFS persistence |
| ElastiCache Redis | ingestion queue between web and worker |
| Two S3 buckets | raw event payloads and large blobs |

ClickHouse is reached over Cloud Map service discovery at
`clickhouse.langfuse.local` rather than through a load balancer — it is a single
stateful node, and an ALB in front of it would add cost and a hop for nothing.

## Secrets

Everything sensitive lives in AWS Secrets Manager and is injected into tasks as
ECS `secrets`, never as environment variables. The distinction matters:
environment variables are visible in `DescribeTaskDefinition` output to anyone
with read access, while secrets are resolved by the agent at container start.

Stored: the HuggingFace token, LiteLLM master and salt keys, the database
password and full DSN, and Langfuse's NextAuth secret, salt, encryption key and
ClickHouse password. The database password and Langfuse's internal secrets are
generated by `pulumi-random` — you never see or set them.

## Tagging

Every resource is tagged through `make_tags()` with `Project`, `ManagedBy`,
`Environment`, `Team`, `CostCenter` and `Name`. `Project=llm-powerhouse` is what
makes cost allocation and cleanup verification possible — you can query every
resource this stack owns without consulting Pulumi state.

## Where the code lives

| Layer | Components |
|---|---|
| `platform` | `vpc` `security_groups` `secrets` `s3` `ecr` `rds` `iam` `bastion` |
| `inference` | `efs` `cluster` `alb` `service` `service_custom` `spot_termination` |
| `gateway` | `cluster` `service` |
| `observability` | `monitoring` `secrets` `security_groups` `elasticache` `efs` `ecr` `service_discovery` `cluster` `s3` `iam` `alb` `clickhouse` `web` `worker` |

Each component module exposes one `create_*` function and one `*Outputs`
dataclass, and constructs no resources at import time.
