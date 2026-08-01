from dataclasses import dataclass

import pulumi
import pulumi_aws as aws

from llm_powerhouse.tags import TagConfig, make_tags


@dataclass
class SecurityGroupOutputs:
    public_alb_sg: aws.ec2.SecurityGroup
    litellm_sg: aws.ec2.SecurityGroup
    internal_alb_sg: aws.ec2.SecurityGroup
    gpu_ecs_sg: aws.ec2.SecurityGroup
    efs_sg: aws.ec2.SecurityGroup
    rds_sg: aws.ec2.SecurityGroup
    bastion_sg: aws.ec2.SecurityGroup


def create_security_groups(vpc_id: pulumi.Output, tag_cfg: TagConfig) -> SecurityGroupOutputs:

    public_alb_sg = aws.ec2.SecurityGroup(
        "public-alb-sg",
        vpc_id=vpc_id,
        description="Public ALB - HTTP port 80 from internet only",
        ingress=[
            aws.ec2.SecurityGroupIngressArgs(
                protocol="tcp",
                from_port=80,
                to_port=80,
                cidr_blocks=["0.0.0.0/0"],
                description="HTTP from internet",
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
        tags=make_tags(tag_cfg, "llm-powerhouse-public-alb-sg"),
    )

    litellm_sg = aws.ec2.SecurityGroup(
        "litellm-sg",
        vpc_id=vpc_id,
        description="LiteLLM Fargate - inbound from public ALB only",
        ingress=[
            aws.ec2.SecurityGroupIngressArgs(
                protocol="tcp",
                from_port=4000,
                to_port=4000,
                security_groups=[public_alb_sg.id],
                description="LiteLLM port from public ALB",
            ),
        ],
        egress=[
            aws.ec2.SecurityGroupEgressArgs(
                protocol="-1",
                from_port=0,
                to_port=0,
                cidr_blocks=["0.0.0.0/0"],
                description="Outbound to internal ALB, RDS, Secrets Manager, ECR",
            ),
        ],
        tags=make_tags(tag_cfg, "llm-powerhouse-litellm-sg"),
    )

    internal_alb_sg = aws.ec2.SecurityGroup(
        "internal-alb-sg",
        vpc_id=vpc_id,
        description="Internal ALB - inbound from LiteLLM SG only",
        ingress=[
            aws.ec2.SecurityGroupIngressArgs(
                protocol="tcp",
                from_port=8000,
                to_port=8001,
                security_groups=[litellm_sg.id],
                description="vLLM ports from LiteLLM only",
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
        tags=make_tags(tag_cfg, "llm-powerhouse-internal-alb-sg"),
    )

    gpu_ecs_sg = aws.ec2.SecurityGroup(
        "gpu-ecs-sg",
        vpc_id=vpc_id,
        description="GPU ECS instances - inbound from internal ALB only",
        ingress=[
            aws.ec2.SecurityGroupIngressArgs(
                protocol="tcp",
                from_port=0,
                to_port=65535,
                security_groups=[internal_alb_sg.id],
                description="All TCP from internal ALB (dynamic port mapping)",
            ),
        ],
        egress=[
            aws.ec2.SecurityGroupEgressArgs(
                protocol="-1",
                from_port=0,
                to_port=0,
                cidr_blocks=["0.0.0.0/0"],
                description="Outbound: ECR, S3, HuggingFace, CloudWatch",
            ),
        ],
        tags=make_tags(tag_cfg, "llm-powerhouse-gpu-ecs-sg"),
    )

    efs_sg = aws.ec2.SecurityGroup(
        "efs-sg",
        vpc_id=vpc_id,
        description="EFS - NFS from GPU ECS instances only",
        ingress=[
            aws.ec2.SecurityGroupIngressArgs(
                protocol="tcp",
                from_port=2049,
                to_port=2049,
                security_groups=[gpu_ecs_sg.id],
                description="NFS from GPU ECS",
            ),
        ],
        egress=[],
        tags=make_tags(tag_cfg, "llm-powerhouse-efs-sg"),
    )

    rds_sg = aws.ec2.SecurityGroup(
        "rds-sg",
        vpc_id=vpc_id,
        description="RDS - PostgreSQL from LiteLLM only",
        ingress=[
            aws.ec2.SecurityGroupIngressArgs(
                protocol="tcp",
                from_port=5432,
                to_port=5432,
                security_groups=[litellm_sg.id],
                description="PostgreSQL from LiteLLM",
            ),
        ],
        egress=[],
        tags=make_tags(tag_cfg, "llm-powerhouse-rds-sg"),
    )

    bastion_sg = aws.ec2.SecurityGroup(
        "bastion-sg",
        vpc_id=vpc_id,
        description="Bastion - no inbound ports (SSM only)",
        ingress=[],
        egress=[
            aws.ec2.SecurityGroupEgressArgs(
                protocol="-1",
                from_port=0,
                to_port=0,
                cidr_blocks=["0.0.0.0/0"],
            ),
        ],
        tags=make_tags(tag_cfg, "llm-powerhouse-bastion-sg"),
    )

    return SecurityGroupOutputs(
        public_alb_sg=public_alb_sg,
        litellm_sg=litellm_sg,
        internal_alb_sg=internal_alb_sg,
        gpu_ecs_sg=gpu_ecs_sg,
        efs_sg=efs_sg,
        rds_sg=rds_sg,
        bastion_sg=bastion_sg,
    )
