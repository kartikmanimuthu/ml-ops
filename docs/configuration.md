# Configuration

Every key is read in `llm_powerhouse/config.py` and documented in
`Pulumi.example.yaml`. Set them with `pulumi config set <key> <value>`, or by
editing `Pulumi.<stack>.yaml` directly.

Defaults below are the values in the code. Only two keys have no default.

## Required

| Key | Notes |
|---|---|
| `aws:region` | **Required, no default.** A region default that disagrees with where you deploy causes confusing failures, so this errors instead. |
| `llm-powerhouse:hfToken` | **Set as a secret**: `pulumi config set --secret llm-powerhouse:hfToken hf_...`. Needed to download models from HuggingFace. Accept the model's terms with the same account. |

## AWS

| Key | Default | What it does |
|---|---|---|
| `aws:profile` | *(unset)* | Named credential profile. Omit to use the default credential chain — correct for CI and instance roles. |

## Inference

| Key | Default | What it does |
|---|---|---|
| `model` | `google/gemma-4-E4B-it` | HuggingFace model id for the base vLLM service. |
| `instanceType` | `g5.2xlarge` | GPU instance. `g5.2xlarge` is 1× A10G 24 GB. Larger models need `g5.12xlarge` (4× A10G) or `p4d`. |
| `amiId` | *(auto)* | Leave unset to resolve the ECS GPU-optimized AMI from SSM. Set to pin a specific AMI. |
| `gpuCount` | `1` | GPUs per task, and vLLM's tensor-parallel size. Must not exceed the GPUs on `instanceType`. |
| `maxModelLen` | `8192` | Maximum context length. Raising it increases KV-cache memory, which competes with model weights for GPU RAM. |
| `gpuMemoryUtilization` | `0.90` | Fraction of GPU memory vLLM may use. Lower it if you hit OOM at load; raise it for more KV cache. |
| `rootVolumeSizeGb` | `100` | EBS root volume. Container images are large — do not go much below this. |
| `minCapacity` | `0` | Minimum GPU instances. **`0` is what lets you scale to zero and stop paying for the most expensive component.** |
| `desiredCapacity` | `1` | Starting instance count. |
| `maxCapacity` | `3` | Autoscaling ceiling. |

## Spot

| Key | Default | What it does |
|---|---|---|
| `useSpot` | `false` | Use spot GPU capacity. Typically 60–70% cheaper, interruptible on two minutes' notice. A termination handler drains the node, but in-flight requests can still fail. |
| `onDemandBaseCapacity` | `0` | Instances always served from on-demand before spot is used. Set to `1` to keep a guaranteed floor under a spot fleet. |

## Custom model

Only relevant if you are serving your own weights on the second service. Skip
all three to run the upstream model alone.

| Key | Default | What it does |
|---|---|---|
| `customModelS3Key` | `models/custom-model.tar.gz` | S3 key of the archive, in the stack's model bucket. Must match what you uploaded. |
| `modelDir` | `/models/custom-model` | Where the archive extracts inside the container. **Your `.tar.gz` must extract to exactly this path.** |
| `servedModelName` | `custom-model` | Name the model advertises on the OpenAI API — what callers put in `"model"`. |

## Storage

| Key | Default | What it does |
|---|---|---|
| `efsPerformanceMode` | `generalPurpose` | `maxIO` raises throughput ceilings at the cost of per-operation latency. Rarely the right trade for a model cache. |
| `efsThroughputMode` | `elastic` | `elastic` scales automatically and bills on use. `provisioned` costs more but is predictable. |

## Gateway

| Key | Default | What it does |
|---|---|---|
| `litellmTaskCpu` | `1024` | Fargate CPU units; 1024 = 1 vCPU. |
| `litellmTaskMemory` | `2048` | Fargate memory in MB. Must be a [valid pairing](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/fargate-tasks-services.html#fargate-tasks-size) with the CPU value. |
| `dbInstanceClass` | `db.t3.medium` | RDS instance class. Shared by LiteLLM and Langfuse — Langfuse is the heavier user. |

## Observability

| Key | Default | What it does |
|---|---|---|
| `langfuseWebCpu` | `2048` | Langfuse web CPU units. |
| `langfuseWebMemory` | `4096` | Langfuse web memory (MB). |
| `langfuseWorkerCpu` | `2048` | Trace-ingestion worker CPU units. |
| `langfuseWorkerMemory` | `4096` | Worker memory (MB). |
| `clickhouseCpu` | `1024` | ClickHouse CPU units. |
| `clickhouseMemory` | `8192` | ClickHouse memory (MB). It is memory-hungry; this is the smallest sensible pairing with 1 vCPU. |
| `elasticacheNodeType` | `cache.t3.small` | Redis node for the ingestion queue. |

## Tagging

Applied to every resource the stack creates, alongside `Project=llm-powerhouse`,
`ManagedBy=pulumi` and a per-resource `Name`.

| Key | Default |
|---|---|
| `environment` | `non-prod` |
| `team` | `ml-ops` |
| `costCenter` | `platform-ai` |

Use these for cost allocation. `Project=llm-powerhouse` in particular lets you
enumerate everything this stack owns through the Resource Groups Tagging API,
without consulting Pulumi state — useful for verifying a teardown really
finished.

## Fargate CPU/memory pairings

Fargate rejects arbitrary combinations. Valid memory for each CPU value:

| CPU | Valid memory (MB) |
|---:|---|
| 256 | 512, 1024, 2048 |
| 512 | 1024 – 4096, in 1024 steps |
| 1024 | 2048 – 8192, in 1024 steps |
| 2048 | 4096 – 16384, in 1024 steps |
| 4096 | 8192 – 30720, in 1024 steps |

An invalid pairing fails at deploy time with a message that does not make the
cause obvious.
