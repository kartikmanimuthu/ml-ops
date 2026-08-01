from dataclasses import dataclass

import pulumi
import pulumi_aws as aws

from llm_powerhouse.tags import TagConfig, make_tags


@dataclass
class LitellmClusterOutputs:
    cluster: aws.ecs.Cluster
    cluster_arn: pulumi.Output
    cluster_name: pulumi.Output


def create_litellm_cluster(tag_cfg: TagConfig) -> LitellmClusterOutputs:
    cluster = aws.ecs.Cluster(
        "llm-powerhouse-litellm-cluster",
        name="llm-powerhouse-litellm-cluster",
        settings=[
            aws.ecs.ClusterSettingArgs(name="containerInsights", value="enabled"),
        ],
        tags=make_tags(tag_cfg, "llm-powerhouse-litellm-cluster"),
    )

    return LitellmClusterOutputs(
        cluster=cluster,
        cluster_arn=cluster.arn,
        cluster_name=cluster.name,
    )
