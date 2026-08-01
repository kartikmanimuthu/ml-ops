"""Pulumi entrypoint for llm-powerhouse.

Composes four layers in dependency order and re-exports the stack outputs. Each
layer lives in ``llm_powerhouse/stacks/`` and returns a typed dataclass:

    platform       network, secrets, storage, registry, database, IAM, bastion
    inference      vLLM on GPU EC2, load balancers, spot termination handling
    gateway        LiteLLM, the single OpenAI-compatible front door
    observability  CloudWatch monitoring and self-hosted Langfuse

Exports are written out one per line rather than looped. The static inventory
harness in tests/ reads export names from the source, and a loop would hide
every one of them behind a variable.
"""

import pulumi

from llm_powerhouse.config import load_config
from llm_powerhouse.stacks import gateway, inference, observability, platform
from llm_powerhouse.tags import TagConfig

cfg = load_config()
tag_cfg = TagConfig(
    environment=cfg.environment,
    team=cfg.team,
    cost_center=cfg.cost_center,
)

platform_out = platform.build(cfg, tag_cfg)
inference_out = inference.build(cfg, tag_cfg, platform_out)
gateway_out = gateway.build(cfg, tag_cfg, platform_out, inference_out)
observability_out = observability.build(cfg, tag_cfg, platform_out, inference_out)

# ── Outputs ───────────────────────────────────────────────────────────────────
pulumi.export("vpc_id", platform_out.vpc.vpc_id)
pulumi.export("gpu_ami_id", inference_out.resolved_ami_id)
pulumi.export("gemma_4_it_ecr_url", platform_out.ecr.gemma_4_it_url)
pulumi.export("custom_gemma_4_ecr_url", platform_out.ecr.custom_gemma_4_url)
pulumi.export("litellm_ecr_url", platform_out.ecr.litellm_url)
pulumi.export("gpu_cluster_name", inference_out.cluster.cluster_name)
pulumi.export("litellm_cluster_name", gateway_out.cluster.cluster_name)
pulumi.export("public_alb_dns_name", inference_out.alb.public_alb_dns_name)
pulumi.export("internal_alb_dns_name", inference_out.alb.internal_alb_dns_name)
pulumi.export(
    "litellm_endpoint",
    inference_out.alb.public_alb_dns_name.apply(lambda dns: f"http://{dns}/v1"),
)
pulumi.export(
    "vllm_base_endpoint",
    inference_out.alb.internal_alb_dns_name.apply(lambda dns: f"http://{dns}:8000/v1"),
)
pulumi.export(
    "custom_vllm_endpoint",
    inference_out.alb.internal_alb_dns_name.apply(lambda dns: f"http://{dns}:8001/v1"),
)
pulumi.export("efs_filesystem_id", inference_out.efs.filesystem_id)
pulumi.export("model_s3_bucket", platform_out.model_bucket.bucket_name)
pulumi.export("rds_endpoint", platform_out.rds.endpoint)
pulumi.export("bastion_instance_id", platform_out.bastion.instance_id)
pulumi.export("log_group_gemma_4_it", inference_out.service.log_group_name)
pulumi.export("log_group_custom_gemma_4", inference_out.custom_service.log_group_name)
pulumi.export("log_group_litellm", gateway_out.service.log_group_name)
pulumi.export("sns_alarms_topic_arn", observability_out.monitoring.sns_topic.arn)

pulumi.export(
    "langfuse_url",
    observability_out.alb.alb_dns_name.apply(lambda dns: f"http://{dns}"),
)
pulumi.export("langfuse_cluster_name", observability_out.cluster.cluster_name)
pulumi.export("langfuse_clickhouse_dns", observability_out.clickhouse_dns)
pulumi.export("langfuse_elasticache_endpoint", observability_out.elasticache.primary_endpoint)
pulumi.export("log_group_langfuse_web", observability_out.web.log_group_name)
pulumi.export("log_group_langfuse_worker", observability_out.worker.log_group_name)
pulumi.export("log_group_langfuse_clickhouse", observability_out.clickhouse.log_group_name)

# ── Copy-paste commands (all values resolved from stack outputs) ──────────────
_profile_flag = f" --profile {cfg.aws_profile}" if cfg.aws_profile else ""
_registry = platform_out.ecr.gemma_4_it_url.apply(lambda url: url.split("/")[0])

pulumi.export(
    "ecr_login_command",
    _registry.apply(
        lambda r: (
            f"aws ecr get-login-password --region {cfg.region}{_profile_flag}"
            f" | docker login --username AWS --password-stdin {r}"
        )
    ),
)

pulumi.export(
    "ecr_push_gemma_4_it",
    platform_out.ecr.gemma_4_it_url.apply(
        lambda url: "\n".join(
            [
                f"docker build -t {url}:latest -f docker/vllm/Dockerfile docker/vllm/",
                f"docker push {url}:latest",
            ]
        )
    ),
)

pulumi.export(
    "ecr_push_custom_gemma_4",
    platform_out.ecr.custom_gemma_4_url.apply(
        lambda url: "\n".join(
            [
                f"docker build -t {url}:latest -f docker/vllm-custom/Dockerfile docker/vllm-custom/",
                f"docker push {url}:latest",
            ]
        )
    ),
)

pulumi.export(
    "model_s3_upload_path",
    platform_out.model_bucket.bucket_name.apply(lambda b: f"s3://{b}/models/"),
)

pulumi.export(
    "bastion_ssm_command",
    platform_out.bastion.instance_id.apply(
        lambda iid: f"aws ssm start-session --target {iid}{_profile_flag}"
    ),
)
