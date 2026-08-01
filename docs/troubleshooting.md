# Troubleshooting

## Deployment

### `aws:region` is required but not set

```
error: Missing required configuration variable 'aws:region'
```

Deliberate. A region default that disagrees with where you deploy causes
failures that are much harder to diagnose than this one.

```bash
pulumi config set aws:region us-east-1
```

### Cannot decrypt the stack config

```
error: constructing secrets manager: passphrase must be set with
PULUMI_CONFIG_PASSPHRASE
```

The passphrase is not stored anywhere. If you have lost it, the encrypted values
are unrecoverable — delete `Pulumi.<stack>.yaml`, re-init the stack, and set the
secrets again.

For anything long-lived, use KMS instead:

```bash
pulumi stack init dev --secrets-provider="awskms://alias/my-key?region=us-east-1"
```

### GPU instances never launch

The ASG shows a desired capacity but no instances appear. Almost always a quota:

```bash
aws service-quotas get-service-quota \
  --service-code ec2 --quota-code L-DB2E81BA   # Running On-Demand G and VT instances
```

A quota of 0 is the default on new accounts. Request an increase — 8 vCPUs for a
single `g5.2xlarge` — and expect it to take anywhere from hours to days.

For spot, the quota is separate: *All G and VT Spot Instance Requests*.

Check the ASG's own explanation:

```bash
aws autoscaling describe-scaling-activities \
  --auto-scaling-group-name <asg-name> --max-items 5
```

`InsufficientInstanceCapacity` rather than a quota error means the AZ has no
`g5` capacity right now. Try another region or wait.

### Fargate rejects the task size

```
Invalid 'cpu' setting for task
```

Fargate only accepts specific CPU/memory pairings. See the table in
[configuration.md](configuration.md#fargate-cpumemory-pairings).

### Destroy fails on the S3 bucket

```
BucketNotEmpty: The bucket you tried to delete is not empty
```

The model bucket has no `force_destroy`, so uploaded weights block it. Empty it
and re-run:

```bash
aws s3 rm "s3://$(pulumi stack output model_s3_bucket)" --recursive
pulumi destroy
```

## Model loading

### Task starts, then dies before serving

Normal first-start time is 10–15 minutes: image pull, then weight download, then
load onto the GPU. If the task dies before that, check the logs.

```bash
aws logs tail /ecs/llm-powerhouse-gemma-4-it --follow
```

**`401 Unauthorized` from HuggingFace** — the token is wrong, or you have not
accepted the model's terms. Gemma is gated; accept them with the same account
that issued the token.

**`CUDA out of memory`** — the model does not fit. Lower `maxModelLen` (KV cache
scales with it), lower `gpuMemoryUtilization`, or move to a larger instance.

**Killed with no error** — the container hit its memory limit while
decompressing weights. This is host RAM, not GPU RAM. Use a larger instance.

### Health checks fail while the model is still loading

The health check has a 300-second start period and the service a 600-second
grace period. Loading a large model can exceed both, and ECS then kills a task
that was about to succeed. If you see a restart loop with no error in the logs,
raise `startPeriod` in the service component.

### EFS mount fails

```
ResourceInitializationError: failed to invoke EFS utils
```

Check the EFS security group allows 2049 from the GPU instance security group,
that mount targets exist in the subnets the tasks run in, and that the task role
grants `elasticfilesystem:ClientMount` and `ClientWrite`.

## Runtime

### Gateway returns 502

The gateway is up but cannot reach vLLM. In order:

```bash
# 1. Are the vLLM tasks running?
aws ecs describe-services --cluster llm-powerhouse-gpu-cluster \
  --services llm-powerhouse-gemma-4-it \
  --query 'services[0].{running:runningCount,desired:desiredCount}'

# 2. Are the internal ALB targets healthy?
aws elbv2 describe-target-health --target-group-arn <arn>

# 3. Does LiteLLM know where to look?
aws logs tail /ecs/llm-powerhouse-litellm --since 10m
```

A LiteLLM config still containing the literal `INTERNAL_ALB_DNS` means the
entrypoint substitution did not run — check that `INTERNAL_ALB_DNS` is set in
the task definition environment.

### Model not found

The name in `"model"` must match a `model_name` in
`docker/litellm/config.yaml`, not the HuggingFace id. Defaults are
`llm-powerhouse-gemma-4-it` and `llm-powerhouse-custom-gemma-4`.

```bash
curl http://<public-alb>/v1/models -H "Authorization: Bearer <master-key>"
```

### Custom vLLM service never becomes healthy

Expected if you have not uploaded weights. If you have:

- `customModelS3Key` must match the key you uploaded to.
- The archive must extract to exactly `modelDir` — a `.tar.gz` containing a
  differently-named top-level directory will not be found.
- The task role needs `s3:GetObject` on the bucket.

```bash
aws s3 ls "s3://$(pulumi stack output model_s3_bucket)/models/"
```

### Requests fail during a spot interruption

Expected behaviour, within limits. AWS gives two minutes' notice; the handler
drains the instance so no new tasks are placed and running ones relocate. A
generation that needs longer than the remaining window is lost.

Set `onDemandBaseCapacity: 1` to keep a guaranteed instance under the fleet.

## Langfuse

### ClickHouse restart loop

Usually memory. ClickHouse wants considerably more than its CPU allocation
suggests — `clickhouseMemory` defaults to 8192 MB against 1024 CPU units for
that reason. Lowering it is the most common cause of this loop.

```bash
aws logs tail /ecs/llm-powerhouse-langfuse-clickhouse --since 30m
```

Also confirm the EFS access point exists and the task can write to it —
ClickHouse fails at startup if its data directory is not writable.

### Web UI loads but shows no traces

Traces go web → Redis → worker → ClickHouse, so check the worker first:

```bash
aws logs tail /ecs/llm-powerhouse-langfuse-worker --since 30m
```

If the worker is healthy and there are still no traces, LiteLLM is not sending
them: confirm the Langfuse public and secret keys are set on the LiteLLM service
and that `success_callback` includes `langfuse`.

### Cannot resolve `clickhouse.langfuse.local`

Cloud Map service discovery. Verify the namespace and service exist, and that
the tasks run in the VPC the namespace is associated with:

```bash
aws servicediscovery list-namespaces
aws servicediscovery list-services
```

## Getting help

Open an issue with the region, the Pulumi and provider versions, the exact
command, and the error — **with account IDs, ARNs and hostnames redacted.**
Security issues go through [SECURITY.md](../SECURITY.md), not the issue tracker.
