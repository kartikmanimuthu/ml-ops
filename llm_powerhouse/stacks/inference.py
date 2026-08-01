"""Inference layer: vLLM on GPU EC2, the load balancers, and spot handling.

Two vLLM services run on one GPU cluster: an upstream model served on port 8000,
and an optional second service on 8001 serving custom weights unpacked from S3.
Both mount the same EFS filesystem so a model downloaded once is reused across
task restarts and across instances.

The ALB component owns every target group in the stack, including the gateway's,
which is why the gateway layer depends on this one.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

import pulumi
import pulumi_aws as aws

from llm_powerhouse.components.inference.alb import AlbOutputs, create_alb
from llm_powerhouse.components.inference.cluster import ClusterOutputs, create_cluster
from llm_powerhouse.components.inference.efs import EfsOutputs, create_efs
from llm_powerhouse.components.inference.service import EcsServiceOutputs, create_ecs_service
from llm_powerhouse.components.inference.service_custom import (
    CustomVllmServiceOutputs,
    create_custom_vllm_service,
)
from llm_powerhouse.components.inference.spot_termination import (
    SpotTerminationOutputs,
    create_spot_termination_handler,
)
from llm_powerhouse.config import InfraConfig
from llm_powerhouse.stacks.platform import PlatformOutputs
from llm_powerhouse.tags import TagConfig

GPU_AMI_SSM_PARAMETER = "/aws/service/ecs/optimized-ami/amazon-linux-2/gpu/recommended"


@dataclass(frozen=True)
class InferenceOutputs:
    resolved_ami_id: pulumi.Input
    efs: EfsOutputs
    cluster: ClusterOutputs
    alb: AlbOutputs
    service: EcsServiceOutputs
    custom_service: CustomVllmServiceOutputs
    spot_termination: SpotTerminationOutputs


def _resolve_gpu_ami(cfg: InfraConfig) -> pulumi.Input:
    """Use the configured AMI, or fall back to the ECS GPU-optimized recommendation."""
    if cfg.ami_id:
        return cfg.ami_id
    param = aws.ssm.get_parameter(name=GPU_AMI_SSM_PARAMETER)
    return pulumi.Output.from_input(param.value).apply(lambda v: json.loads(v)["image_id"])


def build(cfg: InfraConfig, tag_cfg: TagConfig, platform: PlatformOutputs) -> InferenceOutputs:
    resolved_ami_id = _resolve_gpu_ami(cfg)

    efs = create_efs(
        private_subnet_ids=platform.vpc.private_subnet_ids,
        efs_sg_id=platform.security_groups.efs_sg.id,
        performance_mode=cfg.efs_performance_mode,
        throughput_mode=cfg.efs_throughput_mode,
        tag_cfg=tag_cfg,
    )

    cluster = create_cluster(
        instance_type=cfg.instance_type,
        ami_id=resolved_ami_id,
        root_volume_size_gb=cfg.root_volume_size_gb,
        min_capacity=cfg.min_capacity,
        max_capacity=cfg.max_capacity,
        desired_capacity=cfg.desired_capacity,
        private_subnet_ids=platform.vpc.private_subnet_ids,
        gpu_ecs_sg_id=platform.security_groups.gpu_ecs_sg.id,
        instance_profile_arn=platform.iam.instance_profile.arn,
        tag_cfg=tag_cfg,
        use_spot=cfg.use_spot,
        on_demand_base_capacity=cfg.on_demand_base_capacity,
    )

    alb = create_alb(
        public_subnet_ids=platform.vpc.public_subnet_ids,
        private_subnet_ids=platform.vpc.private_subnet_ids,
        public_alb_sg_id=platform.security_groups.public_alb_sg.id,
        internal_alb_sg_id=platform.security_groups.internal_alb_sg.id,
        vpc_id=platform.vpc.vpc_id,
        tag_cfg=tag_cfg,
    )

    service = create_ecs_service(
        cluster_arn=cluster.cluster_arn,
        capacity_provider_name=cluster.spot_capacity_provider_name,
        target_group_arn=alb.gemma_4_it_target_group_arn,
        execution_role_arn=platform.iam.execution_role.arn,
        task_role_arn=platform.iam.task_role.arn,
        efs_filesystem_id=efs.filesystem_id,
        efs_access_point_id=efs.gemma_4_it_access_point_id,
        hf_secret_arn=platform.secrets.hf_secret_arn,
        ecr_image_uri=platform.ecr.gemma_4_it_url.apply(lambda url: f"{url}:latest"),
        model=cfg.model,
        max_model_len=cfg.max_model_len,
        gpu_memory_utilization=cfg.gpu_memory_utilization,
        gpu_count=cfg.gpu_count,
        region=cfg.region,
        tag_cfg=tag_cfg,
    )

    custom_service = create_custom_vllm_service(
        cluster_arn=cluster.cluster_arn,
        capacity_provider_name=cluster.spot_capacity_provider_name,
        target_group_arn=alb.custom_gemma_4_target_group_arn,
        execution_role_arn=platform.iam.execution_role.arn,
        task_role_arn=platform.iam.custom_vllm_task_role.arn,
        efs_filesystem_id=efs.filesystem_id,
        efs_access_point_id=efs.custom_gemma_4_access_point_id,
        hf_secret_arn=platform.secrets.hf_secret_arn,
        ecr_image_uri=platform.ecr.custom_gemma_4_url.apply(lambda url: f"{url}:latest"),
        model_s3_bucket=platform.model_bucket.bucket_name,
        model_s3_key=cfg.custom_model_s3_key,
        model_dir=cfg.model_dir,
        served_model_name=cfg.served_model_name,
        max_model_len=cfg.max_model_len,
        gpu_memory_utilization=cfg.gpu_memory_utilization,
        gpu_count=cfg.gpu_count,
        region=cfg.region,
        tag_cfg=tag_cfg,
    )

    spot_termination = create_spot_termination_handler(
        cluster_name=cluster.cluster_name,
        spot_asg_name=cluster.spot_asg_name,
        ondemand_asg_name=cluster.ondemand_asg_name,
        spot_cp_name=cluster.spot_capacity_provider_name,
        ondemand_cp_name=cluster.ondemand_capacity_provider_name,
        cluster_arn=cluster.cluster_arn,
        spot_asg_arn=cluster.asg_arn,
        ondemand_asg_arn=cluster.ondemand_asg_arn,
        tag_cfg=tag_cfg,
    )

    return InferenceOutputs(
        resolved_ami_id=resolved_ami_id,
        efs=efs,
        cluster=cluster,
        alb=alb,
        service=service,
        custom_service=custom_service,
        spot_termination=spot_termination,
    )
