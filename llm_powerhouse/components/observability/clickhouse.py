import json
from dataclasses import dataclass

import pulumi
import pulumi_aws as aws

from llm_powerhouse.tags import TagConfig, make_tags


@dataclass
class LangfuseClickhouseOutputs:
    service: aws.ecs.Service
    task_definition: aws.ecs.TaskDefinition
    log_group_name: pulumi.Output


def create_langfuse_clickhouse(
    cluster_arn: pulumi.Output,
    execution_role_arn: pulumi.Output,
    task_role_arn: pulumi.Output,
    clickhouse_server_sg_id: pulumi.Output,
    langfuse_efs_sg_id: pulumi.Output,
    private_subnet_ids: pulumi.Output,
    ecr_image_uri: pulumi.Output,
    efs_filesystem_id: pulumi.Output,
    efs_access_point_id: pulumi.Output,
    clickhouse_password_secret_arn: pulumi.Output,
    service_registry_arn: pulumi.Output,
    cpu: str,
    memory: str,
    region: str,
    tag_cfg: TagConfig,
) -> LangfuseClickhouseOutputs:

    log_group = aws.cloudwatch.LogGroup(
        "langfuse-clickhouse-log-group",
        name="/ecs/llm-powerhouse-langfuse-clickhouse",
        retention_in_days=7,
        tags=make_tags(tag_cfg, "llm-powerhouse-langfuse-clickhouse-logs"),
    )

    container_def = pulumi.Output.all(
        ecr_image_uri,
        clickhouse_password_secret_arn,
        log_group.name,
    ).apply(
        lambda args: json.dumps(
            [
                {
                    "name": "clickhouse",
                    "image": f"{args[0]}:latest",
                    "essential": True,
                    "portMappings": [
                        {"containerPort": 8123, "protocol": "tcp"},
                        {"containerPort": 9000, "protocol": "tcp"},
                    ],
                    "environment": [
                        {"name": "CLICKHOUSE_DB", "value": "langfuse"},
                        {"name": "CLICKHOUSE_USER", "value": "clickhouse"},
                    ],
                    "secrets": [
                        {"name": "CLICKHOUSE_PASSWORD", "valueFrom": args[1]},
                    ],
                    "mountPoints": [
                        {
                            "sourceVolume": "clickhouse-data",
                            "containerPath": "/var/lib/clickhouse",
                            "readOnly": False,
                        }
                    ],
                    "ulimits": [
                        {
                            "name": "nofile",
                            "softLimit": 65535,
                            "hardLimit": 65535,
                        }
                    ],
                    "logConfiguration": {
                        "logDriver": "awslogs",
                        "options": {
                            "awslogs-group": args[2],
                            "awslogs-region": region,
                            "awslogs-stream-prefix": "clickhouse",
                        },
                    },
                    "healthCheck": {
                        "command": [
                            "CMD-SHELL",
                            "wget --no-verbose --tries=1 --spider http://localhost:8123/ping || exit 1",
                        ],
                        "interval": 30,
                        "timeout": 5,
                        "retries": 5,
                        "startPeriod": 120,
                    },
                }
            ]
        )
    )

    task_definition = aws.ecs.TaskDefinition(
        "langfuse-clickhouse-task-def",
        family="llm-powerhouse-langfuse-clickhouse",
        network_mode="awsvpc",
        requires_compatibilities=["FARGATE"],
        execution_role_arn=execution_role_arn,
        task_role_arn=task_role_arn,
        cpu=cpu,
        memory=memory,
        container_definitions=container_def,
        volumes=[
            aws.ecs.TaskDefinitionVolumeArgs(
                name="clickhouse-data",
                efs_volume_configuration=aws.ecs.TaskDefinitionVolumeEfsVolumeConfigurationArgs(
                    file_system_id=efs_filesystem_id,
                    transit_encryption="ENABLED",
                    authorization_config=aws.ecs.TaskDefinitionVolumeEfsVolumeConfigurationAuthorizationConfigArgs(
                        access_point_id=efs_access_point_id,
                        iam="ENABLED",
                    ),
                ),
            )
        ],
        tags=make_tags(tag_cfg, "llm-powerhouse-langfuse-clickhouse-task-def"),
    )

    service = aws.ecs.Service(
        "langfuse-clickhouse",
        name="llm-powerhouse-langfuse-clickhouse",
        cluster=cluster_arn,
        task_definition=task_definition.arn,
        desired_count=1,
        launch_type="FARGATE",
        platform_version="LATEST",
        network_configuration=aws.ecs.ServiceNetworkConfigurationArgs(
            subnets=private_subnet_ids,
            security_groups=[clickhouse_server_sg_id, langfuse_efs_sg_id],
            assign_public_ip=False,
        ),
        service_registries=aws.ecs.ServiceServiceRegistriesArgs(
            registry_arn=service_registry_arn,
        ),
        deployment_maximum_percent=200,
        deployment_minimum_healthy_percent=50,
        force_new_deployment=True,
        deployment_circuit_breaker=aws.ecs.ServiceDeploymentCircuitBreakerArgs(
            enable=True,
            rollback=True,
        ),
        tags=make_tags(tag_cfg, "llm-powerhouse-langfuse-clickhouse"),
    )

    return LangfuseClickhouseOutputs(
        service=service,
        task_definition=task_definition,
        log_group_name=log_group.name,
    )
