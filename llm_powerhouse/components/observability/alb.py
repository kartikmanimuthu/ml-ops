from dataclasses import dataclass

import pulumi
import pulumi_aws as aws

from llm_powerhouse.tags import TagConfig, make_tags


@dataclass
class LangfuseAlbOutputs:
    alb: aws.lb.LoadBalancer
    alb_dns_name: pulumi.Output
    target_group_arn: pulumi.Output


def create_langfuse_alb(
    public_subnet_ids: pulumi.Output,
    langfuse_alb_sg_id: pulumi.Output,
    vpc_id: pulumi.Output,
    tag_cfg: TagConfig,
) -> LangfuseAlbOutputs:

    alb = aws.lb.LoadBalancer(
        "langfuse-alb",
        name="llm-powerhouse-langfuse-alb",
        internal=False,
        load_balancer_type="application",
        security_groups=[langfuse_alb_sg_id],
        subnets=public_subnet_ids,
        enable_deletion_protection=False,
        enable_http2=True,
        idle_timeout=120,
        tags=make_tags(tag_cfg, "llm-powerhouse-langfuse-alb"),
    )

    target_group = aws.lb.TargetGroup(
        "langfuse-web-tg",
        port=3000,
        protocol="HTTP",
        target_type="ip",
        vpc_id=vpc_id,
        deregistration_delay=30,
        health_check=aws.lb.TargetGroupHealthCheckArgs(
            enabled=True,
            path="/api/public/health",
            port="traffic-port",
            protocol="HTTP",
            interval=30,
            timeout=10,
            healthy_threshold=2,
            unhealthy_threshold=5,
            matcher="200",
        ),
        tags=make_tags(tag_cfg, "llm-powerhouse-langfuse-web-tg"),
    )

    aws.lb.Listener(
        "langfuse-listener-80",
        load_balancer_arn=alb.arn,
        port=80,
        protocol="HTTP",
        default_actions=[
            aws.lb.ListenerDefaultActionArgs(
                type="forward",
                target_group_arn=target_group.arn,
            )
        ],
        tags=make_tags(tag_cfg, "llm-powerhouse-langfuse-listener-80"),
    )

    return LangfuseAlbOutputs(
        alb=alb,
        alb_dns_name=alb.dns_name,
        target_group_arn=target_group.arn,
    )
