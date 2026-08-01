from dataclasses import dataclass

import pulumi
import pulumi_aws as aws

from llm_powerhouse.tags import TagConfig, make_tags


@dataclass
class LangfuseSecurityGroupOutputs:
    langfuse_alb_sg: aws.ec2.SecurityGroup
    langfuse_web_sg: aws.ec2.SecurityGroup
    langfuse_worker_sg: aws.ec2.SecurityGroup
    clickhouse_server_sg: aws.ec2.SecurityGroup
    clickhouse_client_sg: aws.ec2.SecurityGroup
    langfuse_elasticache_sg: aws.ec2.SecurityGroup
    langfuse_efs_sg: aws.ec2.SecurityGroup


def create_langfuse_security_groups(
    vpc_id: pulumi.Output,
    rds_sg_id: pulumi.Output,
    tag_cfg: TagConfig,
) -> LangfuseSecurityGroupOutputs:

    langfuse_alb_sg = aws.ec2.SecurityGroup(
        "langfuse-alb-sg",
        vpc_id=vpc_id,
        description="Langfuse ALB - HTTP from internet",
        ingress=[
            aws.ec2.SecurityGroupIngressArgs(
                protocol="tcp",
                from_port=80,
                to_port=80,
                cidr_blocks=["0.0.0.0/0"],
                description="HTTP from internet",
            ),
            aws.ec2.SecurityGroupIngressArgs(
                protocol="tcp",
                from_port=443,
                to_port=443,
                cidr_blocks=["0.0.0.0/0"],
                description="HTTPS from internet",
            ),
        ],
        egress=[
            aws.ec2.SecurityGroupEgressArgs(
                protocol="-1",
                from_port=0,
                to_port=0,
                cidr_blocks=["0.0.0.0/0"],
            ),
        ],
        tags=make_tags(tag_cfg, "llm-powerhouse-langfuse-alb-sg"),
    )

    langfuse_web_sg = aws.ec2.SecurityGroup(
        "langfuse-web-sg",
        vpc_id=vpc_id,
        description="Langfuse Web - inbound from Langfuse ALB only",
        ingress=[
            aws.ec2.SecurityGroupIngressArgs(
                protocol="tcp",
                from_port=3000,
                to_port=3000,
                security_groups=[langfuse_alb_sg.id],
                description="Langfuse Web port from ALB",
            ),
        ],
        egress=[
            aws.ec2.SecurityGroupEgressArgs(
                protocol="-1",
                from_port=0,
                to_port=0,
                cidr_blocks=["0.0.0.0/0"],
            ),
        ],
        tags=make_tags(tag_cfg, "llm-powerhouse-langfuse-web-sg"),
    )

    langfuse_worker_sg = aws.ec2.SecurityGroup(
        "langfuse-worker-sg",
        vpc_id=vpc_id,
        description="Langfuse Worker - inbound from VPC",
        ingress=[
            aws.ec2.SecurityGroupIngressArgs(
                protocol="tcp",
                from_port=3030,
                to_port=3030,
                cidr_blocks=["10.0.0.0/16"],
                description="Worker port from VPC",
            ),
        ],
        egress=[
            aws.ec2.SecurityGroupEgressArgs(
                protocol="-1",
                from_port=0,
                to_port=0,
                cidr_blocks=["0.0.0.0/0"],
            ),
        ],
        tags=make_tags(tag_cfg, "llm-powerhouse-langfuse-worker-sg"),
    )

    clickhouse_client_sg = aws.ec2.SecurityGroup(
        "clickhouse-client-sg",
        vpc_id=vpc_id,
        description="ClickHouse client - attached to Web/Worker for outbound",
        ingress=[],
        egress=[
            aws.ec2.SecurityGroupEgressArgs(
                protocol="-1",
                from_port=0,
                to_port=0,
                cidr_blocks=["0.0.0.0/0"],
            ),
        ],
        tags=make_tags(tag_cfg, "llm-powerhouse-clickhouse-client-sg"),
    )

    clickhouse_server_sg = aws.ec2.SecurityGroup(
        "clickhouse-server-sg",
        vpc_id=vpc_id,
        description="ClickHouse server - inbound from client SG",
        ingress=[
            aws.ec2.SecurityGroupIngressArgs(
                protocol="tcp",
                from_port=8123,
                to_port=8123,
                security_groups=[clickhouse_client_sg.id],
                description="ClickHouse HTTP from clients",
            ),
            aws.ec2.SecurityGroupIngressArgs(
                protocol="tcp",
                from_port=9000,
                to_port=9000,
                security_groups=[clickhouse_client_sg.id],
                description="ClickHouse native from clients",
            ),
        ],
        egress=[
            aws.ec2.SecurityGroupEgressArgs(
                protocol="-1",
                from_port=0,
                to_port=0,
                cidr_blocks=["0.0.0.0/0"],
            ),
        ],
        tags=make_tags(tag_cfg, "llm-powerhouse-clickhouse-server-sg"),
    )

    langfuse_elasticache_sg = aws.ec2.SecurityGroup(
        "langfuse-elasticache-sg",
        vpc_id=vpc_id,
        description="Langfuse ElastiCache - Redis from Web/Worker",
        ingress=[
            aws.ec2.SecurityGroupIngressArgs(
                protocol="tcp",
                from_port=6379,
                to_port=6379,
                security_groups=[langfuse_web_sg.id, langfuse_worker_sg.id],
                description="Redis from Langfuse Web and Worker",
            ),
        ],
        egress=[],
        tags=make_tags(tag_cfg, "llm-powerhouse-langfuse-elasticache-sg"),
    )

    langfuse_efs_sg = aws.ec2.SecurityGroup(
        "langfuse-efs-sg",
        vpc_id=vpc_id,
        description="Langfuse EFS - NFS from ClickHouse only",
        ingress=[
            aws.ec2.SecurityGroupIngressArgs(
                protocol="tcp",
                from_port=2049,
                to_port=2049,
                security_groups=[clickhouse_server_sg.id],
                description="NFS from ClickHouse",
            ),
        ],
        egress=[],
        tags=make_tags(tag_cfg, "llm-powerhouse-langfuse-efs-sg"),
    )

    aws.ec2.SecurityGroupRule(
        "rds-sg-langfuse-web-ingress",
        type="ingress",
        security_group_id=rds_sg_id,
        from_port=5432,
        to_port=5432,
        protocol="tcp",
        source_security_group_id=langfuse_web_sg.id,
        description="PostgreSQL from Langfuse Web",
    )

    aws.ec2.SecurityGroupRule(
        "rds-sg-langfuse-worker-ingress",
        type="ingress",
        security_group_id=rds_sg_id,
        from_port=5432,
        to_port=5432,
        protocol="tcp",
        source_security_group_id=langfuse_worker_sg.id,
        description="PostgreSQL from Langfuse Worker",
    )

    return LangfuseSecurityGroupOutputs(
        langfuse_alb_sg=langfuse_alb_sg,
        langfuse_web_sg=langfuse_web_sg,
        langfuse_worker_sg=langfuse_worker_sg,
        clickhouse_server_sg=clickhouse_server_sg,
        clickhouse_client_sg=clickhouse_client_sg,
        langfuse_elasticache_sg=langfuse_elasticache_sg,
        langfuse_efs_sg=langfuse_efs_sg,
    )
