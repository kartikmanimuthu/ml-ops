"""Observability layer: CloudWatch monitoring plus a self-hosted Langfuse.

CloudWatch covers the infrastructure — cluster utilisation, ALB and target-group
health, alarms on an SNS topic. Langfuse covers the traffic: prompts, traces,
latency and cost per call, written by the gateway.

Both observe the layers below, which is why this layer is last and why
CloudWatch monitoring lives here rather than in ``platform``. Langfuse reuses the
platform Postgres and adds ClickHouse for the analytical store, Redis for the
ingestion queue, and two S3 buckets for blobs and raw events.
"""

from __future__ import annotations

from dataclasses import dataclass

import pulumi

from llm_powerhouse.components.observability.alb import LangfuseAlbOutputs, create_langfuse_alb
from llm_powerhouse.components.observability.clickhouse import (
    LangfuseClickhouseOutputs,
    create_langfuse_clickhouse,
)
from llm_powerhouse.components.observability.cluster import (
    LangfuseEcsClusterOutputs,
    create_langfuse_ecs_cluster,
)
from llm_powerhouse.components.observability.ecr import LangfuseEcrOutputs, create_langfuse_ecr
from llm_powerhouse.components.observability.efs import LangfuseEfsOutputs, create_langfuse_efs
from llm_powerhouse.components.observability.elasticache import (
    LangfuseElasticacheOutputs,
    create_langfuse_elasticache,
)
from llm_powerhouse.components.observability.iam import LangfuseIamOutputs, create_langfuse_iam
from llm_powerhouse.components.observability.monitoring import (
    MonitoringOutputs,
    create_monitoring,
)
from llm_powerhouse.components.observability.s3 import create_langfuse_s3
from llm_powerhouse.components.observability.secrets import (
    LangfuseSecretsOutputs,
    create_langfuse_db_url_secret,
    create_langfuse_secrets,
)
from llm_powerhouse.components.observability.security_groups import (
    LangfuseSecurityGroupOutputs,
    create_langfuse_security_groups,
)
from llm_powerhouse.components.observability.service_discovery import (
    LangfuseServiceDiscoveryOutputs,
    create_langfuse_service_discovery,
)
from llm_powerhouse.components.observability.web import LangfuseWebOutputs, create_langfuse_web
from llm_powerhouse.components.observability.worker import (
    LangfuseWorkerOutputs,
    create_langfuse_worker,
)
from llm_powerhouse.config import InfraConfig
from llm_powerhouse.stacks.inference import InferenceOutputs
from llm_powerhouse.stacks.platform import PlatformOutputs
from llm_powerhouse.tags import TagConfig

# ClickHouse is reached over Cloud Map service discovery rather than a load
# balancer, so its address is a fixed private DNS name rather than an Output.
CLICKHOUSE_DNS = "clickhouse.langfuse.local"


@dataclass(frozen=True)
class ObservabilityOutputs:
    monitoring: MonitoringOutputs
    secrets: LangfuseSecretsOutputs
    db_url_secret_arn: pulumi.Output
    security_groups: LangfuseSecurityGroupOutputs
    elasticache: LangfuseElasticacheOutputs
    efs: LangfuseEfsOutputs
    ecr: LangfuseEcrOutputs
    service_discovery: LangfuseServiceDiscoveryOutputs
    cluster: LangfuseEcsClusterOutputs
    iam: LangfuseIamOutputs
    alb: LangfuseAlbOutputs
    clickhouse: LangfuseClickhouseOutputs
    worker: LangfuseWorkerOutputs
    web: LangfuseWebOutputs
    clickhouse_dns: str = CLICKHOUSE_DNS


def _arn_suffix(arn: pulumi.Output) -> pulumi.Output:
    """Reduce a full ARN to the ``type/name/id`` suffix CloudWatch dimensions want."""
    return arn.apply(lambda a: "/".join(a.split(":")[-1].split("/")[1:]))


def build(
    cfg: InfraConfig,
    tag_cfg: TagConfig,
    platform: PlatformOutputs,
    inference: InferenceOutputs,
) -> ObservabilityOutputs:
    monitoring = create_monitoring(
        cluster_name=inference.cluster.cluster_name,
        alb_arn_suffix=_arn_suffix(inference.alb.public_alb.arn),
        target_group_arn_suffix=_arn_suffix(inference.alb.litellm_target_group_arn),
        region=cfg.region,
        tag_cfg=tag_cfg,
    )

    secrets = create_langfuse_secrets(tag_cfg)

    db_url_secret_arn = create_langfuse_db_url_secret(
        db_endpoint=platform.rds.endpoint,
        db_password=platform.secrets.litellm_db_password,
        tag_cfg=tag_cfg,
    )

    security_groups = create_langfuse_security_groups(
        vpc_id=platform.vpc.vpc_id,
        rds_sg_id=platform.security_groups.rds_sg.id,
        tag_cfg=tag_cfg,
    )

    elasticache = create_langfuse_elasticache(
        private_subnet_ids=platform.vpc.private_subnet_ids,
        elasticache_sg_id=security_groups.langfuse_elasticache_sg.id,
        node_type=cfg.elasticache_node_type,
        tag_cfg=tag_cfg,
    )

    efs = create_langfuse_efs(
        private_subnet_ids=platform.vpc.private_subnet_ids,
        efs_sg_id=security_groups.langfuse_efs_sg.id,
        tag_cfg=tag_cfg,
    )

    ecr = create_langfuse_ecr(
        region=cfg.region,
        tag_cfg=tag_cfg,
        aws_profile=cfg.aws_profile,
    )

    service_discovery = create_langfuse_service_discovery(
        vpc_id=platform.vpc.vpc_id,
        tag_cfg=tag_cfg,
    )

    cluster = create_langfuse_ecs_cluster(tag_cfg)

    s3 = create_langfuse_s3(
        account_id=platform.account_id,
        region=cfg.region,
        tag_cfg=tag_cfg,
    )

    iam = create_langfuse_iam(
        secret_arns=[
            secrets.nextauth_secret_arn,
            secrets.salt_secret_arn,
            secrets.encryption_key_secret_arn,
            secrets.clickhouse_password_secret_arn,
            db_url_secret_arn,
        ],
        blob_bucket_arn=s3.blob_bucket.arn,
        event_bucket_arn=s3.event_bucket.arn,
        tag_cfg=tag_cfg,
    )

    alb = create_langfuse_alb(
        public_subnet_ids=platform.vpc.public_subnet_ids,
        langfuse_alb_sg_id=security_groups.langfuse_alb_sg.id,
        vpc_id=platform.vpc.vpc_id,
        tag_cfg=tag_cfg,
    )

    clickhouse = create_langfuse_clickhouse(
        cluster_arn=cluster.cluster_arn,
        execution_role_arn=iam.execution_role.arn,
        task_role_arn=iam.clickhouse_task_role.arn,
        clickhouse_server_sg_id=security_groups.clickhouse_server_sg.id,
        langfuse_efs_sg_id=security_groups.langfuse_efs_sg.id,
        private_subnet_ids=platform.vpc.private_subnet_ids,
        ecr_image_uri=ecr.clickhouse_url,
        efs_filesystem_id=efs.filesystem_id,
        efs_access_point_id=efs.clickhouse_access_point_id,
        clickhouse_password_secret_arn=secrets.clickhouse_password_secret_arn,
        service_registry_arn=service_discovery.clickhouse_service_arn,
        cpu=cfg.clickhouse_cpu,
        memory=cfg.clickhouse_memory,
        region=cfg.region,
        tag_cfg=tag_cfg,
    )

    worker = create_langfuse_worker(
        cluster_arn=cluster.cluster_arn,
        execution_role_arn=iam.execution_role.arn,
        task_role_arn=iam.task_role.arn,
        worker_sg_id=security_groups.langfuse_worker_sg.id,
        clickhouse_client_sg_id=security_groups.clickhouse_client_sg.id,
        elasticache_sg_id=security_groups.langfuse_elasticache_sg.id,
        private_subnet_ids=platform.vpc.private_subnet_ids,
        ecr_image_uri=ecr.langfuse_worker_url,
        db_url_secret_arn=db_url_secret_arn,
        salt_secret_arn=secrets.salt_secret_arn,
        encryption_key_secret_arn=secrets.encryption_key_secret_arn,
        clickhouse_password_secret_arn=secrets.clickhouse_password_secret_arn,
        elasticache_endpoint=elasticache.primary_endpoint,
        blob_bucket_name=s3.blob_bucket_name,
        event_bucket_name=s3.event_bucket_name,
        cpu=cfg.langfuse_worker_cpu,
        memory=cfg.langfuse_worker_memory,
        region=cfg.region,
        tag_cfg=tag_cfg,
    )

    web = create_langfuse_web(
        cluster_arn=cluster.cluster_arn,
        target_group_arn=alb.target_group_arn,
        execution_role_arn=iam.execution_role.arn,
        task_role_arn=iam.task_role.arn,
        web_sg_id=security_groups.langfuse_web_sg.id,
        clickhouse_client_sg_id=security_groups.clickhouse_client_sg.id,
        elasticache_sg_id=security_groups.langfuse_elasticache_sg.id,
        private_subnet_ids=platform.vpc.private_subnet_ids,
        ecr_image_uri=ecr.langfuse_web_url,
        db_url_secret_arn=db_url_secret_arn,
        alb_dns_name=alb.alb_dns_name,
        nextauth_secret_arn=secrets.nextauth_secret_arn,
        salt_secret_arn=secrets.salt_secret_arn,
        encryption_key_secret_arn=secrets.encryption_key_secret_arn,
        clickhouse_password_secret_arn=secrets.clickhouse_password_secret_arn,
        elasticache_endpoint=elasticache.primary_endpoint,
        blob_bucket_name=s3.blob_bucket_name,
        event_bucket_name=s3.event_bucket_name,
        cpu=cfg.langfuse_web_cpu,
        memory=cfg.langfuse_web_memory,
        region=cfg.region,
        tag_cfg=tag_cfg,
    )

    return ObservabilityOutputs(
        monitoring=monitoring,
        secrets=secrets,
        db_url_secret_arn=db_url_secret_arn,
        security_groups=security_groups,
        elasticache=elasticache,
        efs=efs,
        ecr=ecr,
        service_discovery=service_discovery,
        cluster=cluster,
        iam=iam,
        alb=alb,
        clickhouse=clickhouse,
        worker=worker,
        web=web,
    )
