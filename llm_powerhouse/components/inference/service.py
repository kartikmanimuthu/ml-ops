import json
from dataclasses import dataclass

import pulumi
import pulumi_aws as aws

from llm_powerhouse.tags import TagConfig, make_tags


@dataclass
class EcsServiceOutputs:
    service: aws.ecs.Service
    task_definition: aws.ecs.TaskDefinition
    log_group_name: pulumi.Output


def create_ecs_service(
    cluster_arn: pulumi.Output,
    capacity_provider_name: pulumi.Output,
    target_group_arn: pulumi.Output,
    execution_role_arn: pulumi.Output,
    task_role_arn: pulumi.Output,
    efs_filesystem_id: pulumi.Output,
    efs_access_point_id: pulumi.Output,
    hf_secret_arn: pulumi.Output,
    ecr_image_uri: pulumi.Output,
    model: str,
    max_model_len: int,
    gpu_memory_utilization: float,
    gpu_count: int,
    region: str,
    tag_cfg: TagConfig,
) -> EcsServiceOutputs:

    log_group = aws.cloudwatch.LogGroup(
        "gemma-4-it-log-group",
        name="/ecs/llm-powerhouse-gemma-4-it",
        retention_in_days=14,
        tags=make_tags(tag_cfg, "llm-powerhouse-gemma-4-it-logs"),
    )

    container_def = pulumi.Output.all(
        ecr_image_uri,
        hf_secret_arn,
        log_group.name,
    ).apply(
        lambda args: json.dumps(
            [
                {
                    "name": "vllm",
                    "image": args[0],
                    "essential": True,
                    "memory": 28672,
                    "cpu": 7168,
                    "portMappings": [{"containerPort": 8000, "hostPort": 0, "protocol": "tcp"}],
                    "environment": [
                        {"name": "HF_HOME", "value": "/root/.cache/huggingface"},
                        {"name": "TRANSFORMERS_CACHE", "value": "/root/.cache/huggingface"},
                        {"name": "VLLM_USAGE_SOURCE", "value": "production"},
                        {"name": "MODEL_NAME", "value": model},
                        {"name": "MAX_MODEL_LEN", "value": str(max_model_len)},
                        {"name": "GPU_MEMORY_UTILIZATION", "value": str(gpu_memory_utilization)},
                        {"name": "GPU_COUNT", "value": str(gpu_count)},
                    ],
                    "secrets": [{"name": "HF_TOKEN", "valueFrom": args[1]}],
                    "command": [
                        "--model",
                        model,
                        "--dtype",
                        "bfloat16",
                        "--max-model-len",
                        str(max_model_len),
                        "--gpu-memory-utilization",
                        str(gpu_memory_utilization),
                        "--tensor-parallel-size",
                        str(gpu_count),
                        "--port",
                        "8000",
                        "--host",
                        "0.0.0.0",
                        "--trust-remote-code",
                    ],
                    "resourceRequirements": [{"type": "GPU", "value": str(gpu_count)}],
                    "mountPoints": [
                        {
                            "sourceVolume": "hf-cache",
                            "containerPath": "/root/.cache/huggingface",
                            "readOnly": False,
                        }
                    ],
                    "linuxParameters": {"sharedMemorySize": 2048},
                    "logConfiguration": {
                        "logDriver": "awslogs",
                        "options": {
                            "awslogs-group": args[2],
                            "awslogs-region": region,
                            "awslogs-stream-prefix": "vllm",
                        },
                    },
                    "healthCheck": {
                        "command": ["CMD-SHELL", "curl -f http://localhost:8000/health || exit 1"],
                        "interval": 30,
                        "timeout": 10,
                        "retries": 3,
                        "startPeriod": 300,
                    },
                    "stopTimeout": 120,
                }
            ]
        )
    )

    volume_config = pulumi.Output.all(efs_filesystem_id, efs_access_point_id).apply(
        lambda args: [
            aws.ecs.TaskDefinitionVolumeArgs(
                name="hf-cache",
                efs_volume_configuration=aws.ecs.TaskDefinitionVolumeEfsVolumeConfigurationArgs(
                    file_system_id=args[0],
                    transit_encryption="ENABLED",
                    authorization_config=aws.ecs.TaskDefinitionVolumeEfsVolumeConfigurationAuthorizationConfigArgs(
                        access_point_id=args[1],
                        iam="ENABLED",
                    ),
                ),
            )
        ]
    )

    task_definition = aws.ecs.TaskDefinition(
        "gemma-4-it-task-def",
        family="llm-powerhouse-gemma-4-it",
        network_mode="bridge",
        requires_compatibilities=["EC2"],
        execution_role_arn=execution_role_arn,
        task_role_arn=task_role_arn,
        container_definitions=container_def,
        volumes=volume_config,
        tags=make_tags(tag_cfg, "llm-powerhouse-gemma-4-it-task-def"),
    )

    service = aws.ecs.Service(
        "llm-powerhouse-gemma-4-it",
        name="llm-powerhouse-gemma-4-it",
        cluster=cluster_arn,
        task_definition=task_definition.arn,
        desired_count=1,
        capacity_provider_strategies=[
            aws.ecs.ServiceCapacityProviderStrategyArgs(
                capacity_provider=capacity_provider_name,
                weight=100,
                base=1,
            )
        ],
        load_balancers=[
            aws.ecs.ServiceLoadBalancerArgs(
                target_group_arn=target_group_arn,
                container_name="vllm",
                container_port=8000,
            )
        ],
        deployment_maximum_percent=200,
        deployment_minimum_healthy_percent=100,
        health_check_grace_period_seconds=300,
        force_new_deployment=True,
        deployment_circuit_breaker=aws.ecs.ServiceDeploymentCircuitBreakerArgs(
            enable=True, rollback=True
        ),
        ordered_placement_strategies=[
            aws.ecs.ServiceOrderedPlacementStrategyArgs(type="spread", field="instanceId")
        ],
        tags=make_tags(tag_cfg, "llm-powerhouse-gemma-4-it"),
    )

    return EcsServiceOutputs(
        service=service, task_definition=task_definition, log_group_name=log_group.name
    )
