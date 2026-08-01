from dataclasses import dataclass

import pulumi
import pulumi_aws as aws

from llm_powerhouse.tags import TagConfig, make_tags


@dataclass
class LangfuseEcsClusterOutputs:
    cluster: aws.ecs.Cluster
    cluster_arn: pulumi.Output
    cluster_name: pulumi.Output


def create_langfuse_ecs_cluster(tag_cfg: TagConfig) -> LangfuseEcsClusterOutputs:
    cluster = aws.ecs.Cluster(
        "langfuse-cluster",
        name="llm-powerhouse-langfuse-cluster",
        settings=[
            aws.ecs.ClusterSettingArgs(name="containerInsights", value="enabled"),
        ],
        tags=make_tags(tag_cfg, "llm-powerhouse-langfuse-cluster"),
    )

    return LangfuseEcsClusterOutputs(
        cluster=cluster,
        cluster_arn=cluster.arn,
        cluster_name=cluster.name,
    )
