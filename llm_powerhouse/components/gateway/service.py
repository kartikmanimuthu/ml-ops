import json
from dataclasses import dataclass

import pulumi
import pulumi_aws as aws

from llm_powerhouse.tags import TagConfig, make_tags


@dataclass
class LitellmServiceOutputs:
    service: aws.ecs.Service
    task_definition: aws.ecs.TaskDefinition
    log_group_name: pulumi.Output


def create_litellm_service(
    cluster_arn: pulumi.Output,
    target_group_arn: pulumi.Output,
    execution_role_arn: pulumi.Output,
    task_role_arn: pulumi.Output,
    litellm_sg_id: pulumi.Output,
    private_subnet_ids: pulumi.Output,
    ecr_image_uri: pulumi.Output,
    litellm_master_key_arn: pulumi.Output,
    litellm_salt_key_arn: pulumi.Output,
    litellm_db_secret_arn: pulumi.Output,
    internal_alb_dns_name: pulumi.Output,
    task_cpu: str,
    task_memory: str,
    region: str,
    tag_cfg: TagConfig,
) -> LitellmServiceOutputs:

    log_group = aws.cloudwatch.LogGroup(
        "litellm-log-group",
        name="/ecs/llm-powerhouse-litellm",
        retention_in_days=14,
        tags=make_tags(tag_cfg, "llm-powerhouse-litellm-logs"),
    )

    container_def = pulumi.Output.all(
        ecr_image_uri,
        litellm_master_key_arn,
        litellm_salt_key_arn,
        litellm_db_secret_arn,
        log_group.name,
        internal_alb_dns_name,
    ).apply(
        lambda args: json.dumps(
            [
                {
                    "name": "litellm",
                    "image": args[0],
                    "essential": True,
                    "portMappings": [{"containerPort": 4000, "protocol": "tcp"}],
                    "environment": [
                        {"name": "INTERNAL_ALB_DNS", "value": args[5]},
                        {"name": "VLLM_BASE_URL", "value": f"http://{args[5]}:8000/v1"},
                        {"name": "CUSTOM_VLLM_URL", "value": f"http://{args[5]}:8001/v1"},
                    ],
                    "secrets": [
                        {"name": "LITELLM_MASTER_KEY", "valueFrom": args[1]},
                        {"name": "LITELLM_SALT_KEY", "valueFrom": args[2]},
                        {"name": "DATABASE_URL", "valueFrom": args[3]},
                    ],
                    "logConfiguration": {
                        "logDriver": "awslogs",
                        "options": {
                            "awslogs-group": args[4],
                            "awslogs-region": region,
                            "awslogs-stream-prefix": "litellm",
                        },
                    },
                    "healthCheck": {
                        "command": ["CMD-SHELL", "curl -f http://localhost:4000/health || exit 1"],
                        "interval": 30,
                        "timeout": 10,
                        "retries": 3,
                        "startPeriod": 60,
                    },
                    "stopTimeout": 30,
                }
            ]
        )
    )

    task_definition = aws.ecs.TaskDefinition(
        "litellm-task-def",
        family="llm-powerhouse-litellm",
        network_mode="awsvpc",
        requires_compatibilities=["FARGATE"],
        execution_role_arn=execution_role_arn,
        task_role_arn=task_role_arn,
        cpu=task_cpu,
        memory=task_memory,
        container_definitions=container_def,
        tags=make_tags(tag_cfg, "llm-powerhouse-litellm-task-def"),
    )

    service = aws.ecs.Service(
        "llm-powerhouse-litellm",
        name="llm-powerhouse-litellm",
        cluster=cluster_arn,
        task_definition=task_definition.arn,
        desired_count=1,
        launch_type="FARGATE",
        network_configuration=aws.ecs.ServiceNetworkConfigurationArgs(
            subnets=private_subnet_ids,
            security_groups=[litellm_sg_id],
            assign_public_ip=False,
        ),
        load_balancers=[
            aws.ecs.ServiceLoadBalancerArgs(
                target_group_arn=target_group_arn,
                container_name="litellm",
                container_port=4000,
            )
        ],
        deployment_maximum_percent=200,
        deployment_minimum_healthy_percent=100,
        health_check_grace_period_seconds=60,
        force_new_deployment=True,
        deployment_circuit_breaker=aws.ecs.ServiceDeploymentCircuitBreakerArgs(
            enable=True, rollback=True
        ),
        tags=make_tags(tag_cfg, "llm-powerhouse-litellm"),
    )

    return LitellmServiceOutputs(
        service=service,
        task_definition=task_definition,
        log_group_name=log_group.name,
    )
