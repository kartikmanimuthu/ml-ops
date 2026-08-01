from dataclasses import dataclass

import pulumi
import pulumi_aws as aws

from llm_powerhouse.tags import TagConfig, make_tags


@dataclass
class LangfuseElasticacheOutputs:
    replication_group: aws.elasticache.ReplicationGroup
    primary_endpoint: pulumi.Output
    port: int


def create_langfuse_elasticache(
    private_subnet_ids: pulumi.Output,
    elasticache_sg_id: pulumi.Output,
    node_type: str,
    tag_cfg: TagConfig,
) -> LangfuseElasticacheOutputs:

    subnet_group = aws.elasticache.SubnetGroup(
        "langfuse-cache-subnet-group",
        name="langfuse-cache-subnet-group",
        subnet_ids=private_subnet_ids,
        description="Langfuse ElastiCache subnet group (private subnets)",
        tags=make_tags(tag_cfg, "llm-powerhouse-langfuse-cache-subnet-group"),
    )

    replication_group = aws.elasticache.ReplicationGroup(
        "langfuse-cache",
        replication_group_id="langfuse-cache",
        description="Langfuse Valkey cache",
        engine="valkey",
        engine_version="7.2",
        node_type=node_type,
        num_cache_clusters=1,
        automatic_failover_enabled=False,
        multi_az_enabled=False,
        subnet_group_name=subnet_group.name,
        security_group_ids=[elasticache_sg_id],
        transit_encryption_enabled=True,
        transit_encryption_mode="required",
        snapshot_retention_limit=3,
        snapshot_window="19:00-21:00",
        maintenance_window="mon:21:00-mon:22:30",
        auto_minor_version_upgrade=False,
        at_rest_encryption_enabled=True,
        apply_immediately=True,
        tags=make_tags(tag_cfg, "llm-powerhouse-langfuse-cache"),
    )

    return LangfuseElasticacheOutputs(
        replication_group=replication_group,
        primary_endpoint=replication_group.primary_endpoint_address,
        port=6379,
    )
