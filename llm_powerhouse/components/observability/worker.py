import json
from dataclasses import dataclass

import pulumi
import pulumi_aws as aws

from llm_powerhouse.tags import TagConfig, make_tags


@dataclass
class LangfuseWorkerOutputs:
    service: aws.ecs.Service
    task_definition: aws.ecs.TaskDefinition
    log_group_name: pulumi.Output


def create_langfuse_worker(
    cluster_arn: pulumi.Output,
    execution_role_arn: pulumi.Output,
    task_role_arn: pulumi.Output,
    worker_sg_id: pulumi.Output,
    clickhouse_client_sg_id: pulumi.Output,
    elasticache_sg_id: pulumi.Output,
    private_subnet_ids: pulumi.Output,
    ecr_image_uri: pulumi.Output,
    db_url_secret_arn: pulumi.Output,
    salt_secret_arn: pulumi.Output,
    encryption_key_secret_arn: pulumi.Output,
    clickhouse_password_secret_arn: pulumi.Output,
    elasticache_endpoint: pulumi.Output,
    blob_bucket_name: pulumi.Output,
    event_bucket_name: pulumi.Output,
    cpu: str,
    memory: str,
    region: str,
    tag_cfg: TagConfig,
) -> LangfuseWorkerOutputs:

    log_group = aws.cloudwatch.LogGroup(
        "langfuse-worker-log-group",
        name="/ecs/llm-powerhouse-langfuse-worker",
        retention_in_days=7,
        tags=make_tags(tag_cfg, "llm-powerhouse-langfuse-worker-logs"),
    )

    container_def = pulumi.Output.all(
        ecr_image_uri,
        db_url_secret_arn,
        salt_secret_arn,
        encryption_key_secret_arn,
        clickhouse_password_secret_arn,
        elasticache_endpoint,
        blob_bucket_name,
        event_bucket_name,
        log_group.name,
    ).apply(
        lambda args: json.dumps(
            [
                {
                    "name": "langfuse-worker",
                    "image": f"{args[0]}:latest",
                    "essential": True,
                    "portMappings": [{"containerPort": 3030, "protocol": "tcp"}],
                    "environment": [
                        {"name": "NODE_ENV", "value": "production"},
                        {
                            "name": "CLICKHOUSE_MIGRATION_URL",
                            "value": "clickhouse://clickhouse.langfuse.local:9000",
                        },
                        {
                            "name": "CLICKHOUSE_URL",
                            "value": "http://clickhouse.langfuse.local:8123",
                        },
                        {"name": "CLICKHOUSE_DB", "value": "langfuse"},
                        {"name": "CLICKHOUSE_USER", "value": "clickhouse"},
                        {"name": "CLICKHOUSE_CLUSTER_ENABLED", "value": "false"},
                        {"name": "REDIS_CONNECTION_STRING", "value": f"redis://{args[5]}:6379"},
                        {"name": "LANGFUSE_S3_EVENT_UPLOAD_BUCKET", "value": args[7]},
                        {"name": "LANGFUSE_S3_EVENT_UPLOAD_PREFIX", "value": "events/"},
                        {"name": "LANGFUSE_S3_EVENT_UPLOAD_REGION", "value": region},
                        {"name": "LANGFUSE_S3_MEDIA_UPLOAD_BUCKET", "value": args[6]},
                        {"name": "LANGFUSE_S3_MEDIA_UPLOAD_ENABLED", "value": "true"},
                        {"name": "LANGFUSE_S3_BATCH_EXPORT_ENABLED", "value": "true"},
                        {"name": "LANGFUSE_S3_BATCH_EXPORT_BUCKET", "value": args[7]},
                        {"name": "LANGFUSE_S3_BATCH_EXPORT_PREFIX", "value": "exports/"},
                        {"name": "LANGFUSE_S3_BATCH_EXPORT_REGION", "value": region},
                        {"name": "TELEMETRY_ENABLED", "value": "true"},
                        {"name": "LANGFUSE_ENABLE_EXPERIMENTAL_FEATURES", "value": "true"},
                        {"name": "LANGFUSE_READ_FROM_CLICKHOUSE_ONLY", "value": "true"},
                        {"name": "LANGFUSE_RETURN_FROM_CLICKHOUSE", "value": "true"},
                    ],
                    "secrets": [
                        {"name": "DATABASE_URL", "valueFrom": args[1]},
                        {"name": "SALT", "valueFrom": args[2]},
                        {"name": "ENCRYPTION_KEY", "valueFrom": args[3]},
                        {"name": "CLICKHOUSE_PASSWORD", "valueFrom": args[4]},
                    ],
                    "logConfiguration": {
                        "logDriver": "awslogs",
                        "options": {
                            "awslogs-group": args[8],
                            "awslogs-region": region,
                            "awslogs-stream-prefix": "langfuse-worker",
                        },
                    },
                }
            ]
        )
    )

    task_definition = aws.ecs.TaskDefinition(
        "langfuse-worker-task-def",
        family="llm-powerhouse-langfuse-worker",
        network_mode="awsvpc",
        requires_compatibilities=["FARGATE"],
        execution_role_arn=execution_role_arn,
        task_role_arn=task_role_arn,
        cpu=cpu,
        memory=memory,
        container_definitions=container_def,
        tags=make_tags(tag_cfg, "llm-powerhouse-langfuse-worker-task-def"),
    )

    service = aws.ecs.Service(
        "langfuse-worker",
        name="llm-powerhouse-langfuse-worker",
        cluster=cluster_arn,
        task_definition=task_definition.arn,
        desired_count=1,
        launch_type="FARGATE",
        network_configuration=aws.ecs.ServiceNetworkConfigurationArgs(
            subnets=private_subnet_ids,
            security_groups=[worker_sg_id, clickhouse_client_sg_id, elasticache_sg_id],
            assign_public_ip=False,
        ),
        deployment_maximum_percent=200,
        deployment_minimum_healthy_percent=50,
        force_new_deployment=True,
        deployment_circuit_breaker=aws.ecs.ServiceDeploymentCircuitBreakerArgs(
            enable=True,
            rollback=True,
        ),
        tags=make_tags(tag_cfg, "llm-powerhouse-langfuse-worker"),
    )

    return LangfuseWorkerOutputs(
        service=service,
        task_definition=task_definition,
        log_group_name=log_group.name,
    )
