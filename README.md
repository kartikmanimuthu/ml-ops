# llm-powerhouse

Self-hosted LLM inference on AWS ECS — vLLM on GPU instances, a LiteLLM
OpenAI-compatible gateway, and Langfuse for tracing. All of it as Pulumi Python.

You get one endpoint and one API key in front of however many models you run,
full request tracing, and no per-token bill to a hosted provider.

```mermaid
flowchart TB
    client([Your application]) --> pub["Public ALB :80"]
    pub --> lite["LiteLLM gateway<br/>ECS Fargate"]
    lite --> rds[("RDS Postgres<br/>keys, spend, config")]
    lite --> int["Internal ALB"]
    int -->|":8000"| vllm["vLLM · upstream model<br/>ECS on g5 GPU"]
    int -->|":8001"| vllmc["vLLM · your weights<br/>ECS on g5 GPU"]
    vllm --> efs[("EFS<br/>model cache")]
    vllmc --> efs
    vllmc --> s3[("S3<br/>custom weights")]
    lite -.->|traces| lf["Langfuse web<br/>ECS Fargate"]
    lf --> ch[("ClickHouse")]
    lf --> redis[("ElastiCache")]
    lf --> lfs3[("S3<br/>events")]

    classDef gpu fill:#2d3748,stroke:#4a5568,color:#fff
    class vllm,vllmc gpu
```

## What you get

| Endpoint | What it is |
|---|---|
| `http://<public-alb>/v1` | OpenAI-compatible gateway. Point any OpenAI SDK at it. |
| `http://<internal-alb>:8000/v1` | Upstream model, direct — inside the VPC only |
| `http://<internal-alb>:8001/v1` | Your fine-tuned weights, direct — inside the VPC only |
| `http://<langfuse-alb>` | Langfuse UI: traces, latency, token counts, cost |

Both vLLM services share one EFS model cache, so weights download once and are
reused across task restarts and across instances. GPU capacity can run on spot
with a termination handler that drains the node on the two-minute warning, and
`minCapacity: 0` lets you scale the expensive part to zero when idle.

## Prerequisites

- An AWS account, and a service quota for `g` instances (**check this first** —
  new accounts often have a GPU quota of zero, and it can take days to raise)
- [Pulumi](https://www.pulumi.com/docs/install/) 3.x
- Python 3.11+
- Docker, for building and pushing the vLLM images
- A [HuggingFace token](https://huggingface.co/settings/tokens), and accepted
  terms for whichever gated model you intend to serve

## Quickstart

```bash
git clone https://github.com/kartikmanimuthu/llm-powerhouse
cd llm-powerhouse
make install

./scripts/bootstrap-state.sh              # S3 bucket for Pulumi state
pulumi login s3://llm-powerhouse-pulumi-state-<your-account-id>
pulumi stack init dev

cp Pulumi.example.yaml Pulumi.dev.yaml    # then edit: at minimum, aws:region
pulumi config set --secret llm-powerhouse:hfToken hf_...

pulumi preview
```

`pulumi preview` resolves the entire resource graph without creating anything —
run it before `pulumi up`. Full walkthrough, including the manual image push, is
in [docs/deployment.md](docs/deployment.md).

## Cost

**These are calculated list-price estimates for the default configuration in
`us-east-1`, computed 2026-08-01. They are not a measured bill.** Prices change,
vary by region, and exclude data transfer and request-based charges. Verify
against the [AWS pricing calculator](https://calculator.aws) before committing.

| Component | Default | Rate used | ~$/month |
|---|---|---|---:|
| GPU compute | 1× `g5.2xlarge` on-demand | $1.212/hr | 885 |
| Fargate | 6 vCPU, 18 GB across 4 tasks | $0.04048/vCPU-hr, $0.004445/GB-hr | 236 |
| RDS Postgres | `db.t3.medium`, single-AZ, 20 GB gp3 | $0.068/hr | 52 |
| ElastiCache | `cache.t3.small`, 1 node | $0.034/hr | 25 |
| Load balancers | 3 ALBs | $0.0225/hr each | 49 |
| NAT gateway | 1 (single-AZ strategy) | $0.045/hr | 33 |
| Bastion | `t3.small`, if left running | $0.0208/hr | 15 |
| EFS, S3, ECR, Secrets, CloudWatch | | | ~20 |
| | | **on-demand GPU** | **~1,315** |
| | | **spot GPU (~65% off)** | **~720** |
| | | **GPU scaled to zero** | **~430** |

The GPU is roughly two-thirds of the bill. Three levers matter, in this order:
set `minCapacity: 0` and scale to zero when idle; set `useSpot: true`; stop the
bastion when you are not using it.

Tearing down completely:

```bash
pulumi destroy
```

## What this is not

- **There is no TLS.** Both public ALBs listen on port 80 in plaintext. Your API
  key and every prompt and completion cross the internet unencrypted. Add an ACM
  certificate before this handles anything real.
- **The gateway and Langfuse accept traffic from `0.0.0.0/0`.** The only
  authentication is the LiteLLM master key.
- **RDS has deletion protection off and takes no final snapshot.** `pulumi
  destroy` deletes the database permanently. That is deliberate for a stack you
  are meant to be able to tear down, and wrong for data you care about.
- **Single-AZ data tier.** RDS, ElastiCache and ClickHouse each run one node.
- **Not yet redeployed since restructuring.** This release reorganised the code
  substantially. Correctness is pinned by tests that verify the declared
  resource graph, every composition call site, and every export name — but the
  restructured code has not been deployed end to end. See
  [issue tracker](https://github.com/kartikmanimuthu/llm-powerhouse/issues) for
  the verification deployment.

[SECURITY.md](SECURITY.md) covers all of this in detail, including what the
defaults do protect.

## Layout

```
__main__.py                  composition and exports
llm_powerhouse/
  components/<layer>/        one AWS concern each
  stacks/<layer>.py          composes a layer, returns a typed dataclass
docker/<image>/              one directory per image
scripts/                     operational helpers
benchmarks/                  load test and published results
docs/                        architecture, deployment, configuration, operations
```

Four layers, depending strictly downward:

**platform** (network, secrets, storage, registry, database, IAM, bastion) →
**inference** (vLLM, GPU cluster, load balancers) →
**gateway** (LiteLLM) →
**observability** (CloudWatch, Langfuse).

## Documentation

| | |
|---|---|
| [docs/architecture.md](docs/architecture.md) | How the layers fit together, and why |
| [docs/deployment.md](docs/deployment.md) | Clone to working inference call |
| [docs/configuration.md](docs/configuration.md) | Every configuration key |
| [docs/operations.md](docs/operations.md) | Scaling, spot, logs, alarms, teardown |
| [docs/troubleshooting.md](docs/troubleshooting.md) | When it does not come up |
| [benchmarks/](benchmarks/) | Measured latency and throughput |
| [CONTRIBUTING.md](CONTRIBUTING.md) | How verification works here |

## Benchmarks

On one `g5.2xlarge` (A10G) serving a 4B model at `max_tokens=256`: throughput
saturates at concurrency 32 around **2.7 req/s**, p50 latency 6.2s at low
concurrency rising to 7.4s at saturation, **0 errors across 280 requests**. Past
32 concurrent, throughput stops improving and only latency rises — that is the
point to add nodes. Full method and results in [benchmarks/](benchmarks/).

## License

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).

Model weights are not distributed with this project and carry their own terms —
Gemma models are governed by the [Gemma Terms of Use](https://ai.google.dev/gemma/terms).
