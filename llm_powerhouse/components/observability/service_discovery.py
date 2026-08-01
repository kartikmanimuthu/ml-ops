from dataclasses import dataclass

import pulumi
import pulumi_aws as aws

from llm_powerhouse.tags import TagConfig, make_tags


@dataclass
class LangfuseServiceDiscoveryOutputs:
    namespace: aws.servicediscovery.PrivateDnsNamespace
    namespace_id: pulumi.Output
    clickhouse_service: aws.servicediscovery.Service
    clickhouse_service_arn: pulumi.Output


def create_langfuse_service_discovery(
    vpc_id: pulumi.Output,
    tag_cfg: TagConfig,
) -> LangfuseServiceDiscoveryOutputs:

    namespace = aws.servicediscovery.PrivateDnsNamespace(
        "langfuse-dns-namespace",
        name="langfuse.local",
        vpc=vpc_id,
        description="Langfuse internal service discovery",
        tags=make_tags(tag_cfg, "llm-powerhouse-langfuse-dns-namespace"),
    )

    clickhouse_service = aws.servicediscovery.Service(
        "langfuse-clickhouse-discovery",
        name="clickhouse",
        namespace_id=namespace.id,
        dns_config=aws.servicediscovery.ServiceDnsConfigArgs(
            namespace_id=namespace.id,
            dns_records=[
                aws.servicediscovery.ServiceDnsConfigDnsRecordArgs(
                    type="A",
                    ttl=10,
                ),
            ],
            routing_policy="MULTIVALUE",
        ),
        health_check_custom_config=aws.servicediscovery.ServiceHealthCheckCustomConfigArgs(
            failure_threshold=1,
        ),
        tags=make_tags(tag_cfg, "llm-powerhouse-langfuse-clickhouse-discovery"),
    )

    return LangfuseServiceDiscoveryOutputs(
        namespace=namespace,
        namespace_id=namespace.id,
        clickhouse_service=clickhouse_service,
        clickhouse_service_arn=clickhouse_service.arn,
    )
