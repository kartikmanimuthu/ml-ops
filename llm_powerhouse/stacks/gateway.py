"""Gateway layer: LiteLLM as a single OpenAI-compatible front door.

LiteLLM runs on Fargate and routes to the vLLM services over the internal ALB,
so callers see one endpoint and one key regardless of how many models are behind
it. Its Postgres lives in the platform layer, shared with Langfuse.

This is the only image Pulumi builds. The two vLLM images are far too large to
build in a deployment loop and are pushed manually from the bastion; the
``ecr_push_*`` stack outputs carry the commands.
"""

from __future__ import annotations

from dataclasses import dataclass

import pulumi_aws as aws
import pulumi_docker as docker

from llm_powerhouse.components.gateway.cluster import (
    LitellmClusterOutputs,
    create_litellm_cluster,
)
from llm_powerhouse.components.gateway.service import (
    LitellmServiceOutputs,
    create_litellm_service,
)
from llm_powerhouse.config import InfraConfig
from llm_powerhouse.stacks.inference import InferenceOutputs
from llm_powerhouse.stacks.platform import PlatformOutputs
from llm_powerhouse.tags import TagConfig


@dataclass(frozen=True)
class GatewayOutputs:
    image: docker.Image
    cluster: LitellmClusterOutputs
    service: LitellmServiceOutputs


def build(
    cfg: InfraConfig,
    tag_cfg: TagConfig,
    platform: PlatformOutputs,
    inference: InferenceOutputs,
) -> GatewayOutputs:
    ecr_auth = aws.ecr.get_authorization_token_output()

    image = docker.Image(
        "litellm-proxy-image",
        build=docker.DockerBuildArgs(
            context="docker/litellm",
            dockerfile="docker/litellm/Dockerfile",
            platform="linux/amd64",
        ),
        image_name=platform.ecr.litellm_url.apply(lambda url: f"{url}:latest"),
        registry=docker.RegistryArgs(
            server=platform.ecr.litellm_url,
            username=ecr_auth.user_name,
            password=ecr_auth.password,
        ),
    )

    cluster = create_litellm_cluster(tag_cfg)

    service = create_litellm_service(
        cluster_arn=cluster.cluster_arn,
        target_group_arn=inference.alb.litellm_target_group_arn,
        execution_role_arn=platform.iam.litellm_execution_role.arn,
        task_role_arn=platform.iam.litellm_task_role.arn,
        litellm_sg_id=platform.security_groups.litellm_sg.id,
        private_subnet_ids=platform.vpc.private_subnet_ids,
        ecr_image_uri=image.image_name,
        litellm_master_key_arn=platform.secrets.litellm_master_key_arn,
        litellm_salt_key_arn=platform.secrets.litellm_salt_key_arn,
        litellm_db_secret_arn=platform.litellm_db_secret_arn,
        internal_alb_dns_name=inference.alb.internal_alb_dns_name,
        task_cpu=cfg.litellm_task_cpu,
        task_memory=cfg.litellm_task_memory,
        region=cfg.region,
        tag_cfg=tag_cfg,
    )

    return GatewayOutputs(image=image, cluster=cluster, service=service)
