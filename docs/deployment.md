# Deployment

From a fresh clone to a working inference call.

> **Before you start:** check your `g` instance quota. New AWS accounts often
> have a GPU quota of zero, and raising it can take days. Service Quotas →
> EC2 → *Running On-Demand G and VT instances*. You need at least 8 vCPUs for a
> single `g5.2xlarge`; if you plan to use spot, raise *All G and VT Spot
> Instance Requests* too.

## 1. Install

```bash
git clone https://github.com/kartikmanimuthu/llm-powerhouse
cd llm-powerhouse
make install
source venv/bin/activate
```

Verify your credentials resolve to the account you expect:

```bash
aws sts get-caller-identity
```

## 2. Create the state bucket

Pulumi needs somewhere to keep state. This creates an S3 bucket with versioning,
encryption, and public access blocked:

```bash
./scripts/bootstrap-state.sh
```

Bucket names are globally unique across all of AWS, so if the default is taken,
pass your own: `./scripts/bootstrap-state.sh my-pulumi-state-bucket`.

```bash
pulumi login s3://llm-powerhouse-pulumi-state-<your-account-id>
pulumi stack init dev
```

Set a passphrase for secret encryption, and keep it somewhere durable — **you
cannot decrypt your stack config without it**:

```bash
export PULUMI_CONFIG_PASSPHRASE='<something long and random>'
```

For a shared or long-lived stack, prefer KMS over a passphrase:

```bash
pulumi stack init dev --secrets-provider="awskms://alias/my-key?region=us-east-1"
```

## 3. Configure

```bash
cp Pulumi.example.yaml Pulumi.dev.yaml
```

Edit it. At minimum set `aws:region` — it is required and has no default. Every
key is documented in [configuration.md](configuration.md).

Then set your HuggingFace token as a secret:

```bash
pulumi config set --secret llm-powerhouse:hfToken hf_...
```

`Pulumi.dev.yaml` is gitignored, and should stay that way — it holds an
`encryptionsalt` next to secret ciphertext.

If the model you are serving is gated (Gemma is), accept its terms on
HuggingFace with the same account that issued the token. A token without
accepted terms produces a 401 during model download, several minutes into task
startup, which is a slow way to learn about it.

## 4. Preview

```bash
pulumi preview
```

This resolves the whole resource graph without creating anything. Read the
summary before continuing — you are about to create around 150 resources
including a GPU instance.

## 5. Deploy

```bash
pulumi up
```

Expect 15–25 minutes. RDS and ElastiCache dominate; the ALBs and ECS services
come up quickly.

The GPU services **will not be healthy yet**. Their images do not exist in ECR
until step 6.

## 6. Build and push the vLLM images

Pulumi builds only the LiteLLM image. The two vLLM images are several gigabytes
and are pushed manually.

Get the commands from the stack itself, so the registry URLs are correct:

```bash
pulumi stack output ecr_login_command
pulumi stack output ecr_push_gemma_4_it
pulumi stack output ecr_push_custom_gemma_4
```

Run the login command, then the two push commands. From your laptop this can
take a while on a slow uplink; from the bastion it is much faster and does not
cross the internet twice:

```bash
aws ssm start-session --target "$(pulumi stack output bastion_instance_id)"
```

The bastion has Docker, git and an instance profile with ECR push rights. Clone
the repo there and run the same commands.

> Build on `linux/amd64`. If you are on an Apple Silicon Mac, the exported
> commands do not pin the platform — add `--platform linux/amd64` or Docker will
> produce an arm64 image that ECS cannot run.

## 7. Upload custom weights (optional)

Skip this if you only want the upstream model. The `custom-vllm` service stays
unhealthy without weights, which is expected.

Package your model directory as a `.tar.gz` that extracts to the directory named
by `modelDir`, then:

```bash
python scripts/upload-model.py \
  --file ./custom-model.tar.gz \
  --bucket "$(pulumi stack output model_s3_bucket)" \
  --key models/custom-model.tar.gz
```

The upload is resumable — if it dies at 80%, rerun the same command and it picks
up from where it stopped. Make sure `customModelS3Key` matches the `--key` you
used.

## 8. Wait for the models to load

First start is slow: the task pulls a multi-gigabyte image, then downloads model
weights to EFS, then vLLM loads them onto the GPU. Fifteen minutes is normal;
subsequent starts hit the EFS cache and are much faster.

Watch it:

```bash
aws logs tail "$(pulumi stack output log_group_gemma_4_it)" --follow
```

Ready when you see vLLM report the API server listening on port 8000.

## 9. Test

The LiteLLM master key is generated during deployment and stored in Secrets
Manager — you never set it. Retrieve it:

```bash
MASTER_KEY=$(aws secretsmanager get-secret-value \
  --secret-id llm-powerhouse/litellm-master-key \
  --query SecretString --output text)
```

```bash
curl "$(pulumi stack output litellm_endpoint)/chat/completions" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer ${MASTER_KEY}" \
  -d '{
    "model": "llm-powerhouse-gemma-4-it",
    "messages": [{"role": "user", "content": "Say hello in one sentence."}],
    "max_tokens": 64
  }'
```

Any OpenAI client works against the same URL:

```python
from openai import OpenAI

client = OpenAI(base_url="http://<public-alb-dns>/v1", api_key="<master-key>")
response = client.chat.completions.create(
    model="llm-powerhouse-gemma-4-it",
    messages=[{"role": "user", "content": "Say hello in one sentence."}],
)
print(response.choices[0].message.content)
```

## 10. Open Langfuse

```bash
pulumi stack output langfuse_url
```

Create the first user through the sign-up form — it becomes the owner. Create a
project, generate API keys, and set them on the LiteLLM service to start
receiving traces.

## Stack outputs

```bash
pulumi stack output              # all of them
pulumi stack output --json       # for scripting
```

Notable ones: `litellm_endpoint`, `vllm_base_endpoint`, `custom_vllm_endpoint`,
`langfuse_url`, `model_s3_bucket`, `bastion_instance_id`, `bastion_ssm_command`,
`sns_alarms_topic_arn`, and the `log_group_*` names.

## Tear down

```bash
pulumi destroy
```

**This deletes the RDS instance permanently.** Deletion protection is off and no
final snapshot is taken. Back up anything you want to keep first.

The model S3 bucket must be emptied before destroy succeeds:

```bash
aws s3 rm "s3://$(pulumi stack output model_s3_bucket)" --recursive
```

See [operations.md](operations.md) for what to check afterwards — IAM roles in
particular can survive a destroy.
