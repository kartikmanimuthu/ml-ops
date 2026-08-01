from dataclasses import dataclass

import pulumi
import pulumi_aws as aws

from llm_powerhouse.tags import TagConfig, make_tags

HEALTH_CHECK = aws.lb.TargetGroupHealthCheckArgs(
    enabled=True,
    path="/health",
    port="traffic-port",
    protocol="HTTP",
    interval=30,
    timeout=10,
    healthy_threshold=2,
    unhealthy_threshold=5,
    matcher="200",
)


@dataclass
class AlbOutputs:
    public_alb: aws.lb.LoadBalancer
    public_alb_dns_name: pulumi.Output
    internal_alb: aws.lb.LoadBalancer
    internal_alb_dns_name: pulumi.Output
    litellm_target_group_arn: pulumi.Output
    gemma_4_it_target_group_arn: pulumi.Output
    custom_gemma_4_target_group_arn: pulumi.Output


def create_alb(
    public_subnet_ids: pulumi.Output,
    private_subnet_ids: pulumi.Output,
    public_alb_sg_id: pulumi.Output,
    internal_alb_sg_id: pulumi.Output,
    vpc_id: pulumi.Output,
    tag_cfg: TagConfig,
) -> AlbOutputs:

    # ── Public ALB (internet-facing, port 80 only) ────────────────────────────
    public_alb = aws.lb.LoadBalancer(
        "public-alb",
        internal=False,
        load_balancer_type="application",
        security_groups=[public_alb_sg_id],
        subnets=public_subnet_ids,
        enable_deletion_protection=False,
        enable_http2=True,
        idle_timeout=120,
        tags=make_tags(tag_cfg, "llm-powerhouse-public-alb"),
    )

    litellm_tg = aws.lb.TargetGroup(
        "litellm-tg",
        port=4000,
        protocol="HTTP",
        target_type="ip",
        vpc_id=vpc_id,
        deregistration_delay=30,
        health_check=HEALTH_CHECK,
        tags=make_tags(tag_cfg, "llm-powerhouse-litellm-tg"),
    )

    aws.lb.Listener(
        "public-listener-80",
        load_balancer_arn=public_alb.arn,
        port=80,
        protocol="HTTP",
        default_actions=[
            aws.lb.ListenerDefaultActionArgs(
                type="forward",
                target_group_arn=litellm_tg.arn,
            )
        ],
        tags=make_tags(tag_cfg, "llm-powerhouse-public-listener-80"),
    )

    # ── Internal ALB (VPC-only, ports 8000 + 8001) ────────────────────────────
    internal_alb = aws.lb.LoadBalancer(
        "internal-alb",
        name="llm-powerhouse-int-alb",
        internal=True,
        load_balancer_type="application",
        security_groups=[internal_alb_sg_id],
        subnets=private_subnet_ids,
        enable_deletion_protection=False,
        enable_http2=True,
        idle_timeout=300,
        tags=make_tags(tag_cfg, "llm-powerhouse-internal-alb"),
    )

    gemma_4_it_tg = aws.lb.TargetGroup(
        "gemma-4-it-tg",
        port=8000,
        protocol="HTTP",
        target_type="instance",
        vpc_id=vpc_id,
        deregistration_delay=120,
        health_check=HEALTH_CHECK,
        tags=make_tags(tag_cfg, "llm-powerhouse-gemma-4-it-tg"),
    )

    custom_gemma_4_tg = aws.lb.TargetGroup(
        "custom-gemma-4-tg",
        port=8000,
        protocol="HTTP",
        target_type="instance",
        vpc_id=vpc_id,
        deregistration_delay=120,
        health_check=HEALTH_CHECK,
        tags=make_tags(tag_cfg, "llm-powerhouse-custom-gemma-4-tg"),
    )

    aws.lb.Listener(
        "internal-listener-8000",
        load_balancer_arn=internal_alb.arn,
        port=8000,
        protocol="HTTP",
        default_actions=[
            aws.lb.ListenerDefaultActionArgs(
                type="forward",
                target_group_arn=gemma_4_it_tg.arn,
            )
        ],
        tags=make_tags(tag_cfg, "llm-powerhouse-internal-listener-8000"),
    )

    aws.lb.Listener(
        "internal-listener-8001",
        load_balancer_arn=internal_alb.arn,
        port=8001,
        protocol="HTTP",
        default_actions=[
            aws.lb.ListenerDefaultActionArgs(
                type="forward",
                target_group_arn=custom_gemma_4_tg.arn,
            )
        ],
        tags=make_tags(tag_cfg, "llm-powerhouse-internal-listener-8001"),
    )

    return AlbOutputs(
        public_alb=public_alb,
        public_alb_dns_name=public_alb.dns_name,
        internal_alb=internal_alb,
        internal_alb_dns_name=internal_alb.dns_name,
        litellm_target_group_arn=litellm_tg.arn,
        gemma_4_it_target_group_arn=gemma_4_it_tg.arn,
        custom_gemma_4_target_group_arn=custom_gemma_4_tg.arn,
    )
