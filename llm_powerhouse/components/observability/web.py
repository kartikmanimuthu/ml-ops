import json
from dataclasses import dataclass

import pulumi
import pulumi_aws as aws

from llm_powerhouse.tags import TagConfig, make_tags


@dataclass
class LangfuseWebOutputs:
    service: aws.ecs.Service
    task_definition: aws.ecs.TaskDefinition
    log_group_name: pulumi.Output


def create_langfuse_web(
    cluster_arn: pulumi.Output,
    target_group_arn: pulumi.Output,
    execution_role_arn: pulumi.Output,
    task_role_arn: pulumi.Output,
    web_sg_id: pulumi.Output,
    clickhouse_client_sg_id: pulumi.Output,
    elasticache_sg_id: pulumi.Output,
    private_subnet_ids: pulumi.Output,
    ecr_image_uri: pulumi.Output,
    db_url_secret_arn: pulumi.Output,
    alb_dns_name: pulumi.Output,
    nextauth_secret_arn: pulumi.Output,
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
) -> LangfuseWebOutputs:

    log_group = aws.cloudwatch.LogGroup(
        "langfuse-web-log-group",
        name="/ecs/llm-powerhouse-langfuse-web",
        retention_in_days=7,
        tags=make_tags(tag_cfg, "llm-powerhouse-langfuse-web-logs"),
    )

    container_def = pulumi.Output.all(
        ecr_image_uri,
        db_url_secret_arn,
        alb_dns_name,
        nextauth_secret_arn,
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
                    "name": "langfuse-web",
                    "image": f"{args[0]}:latest",
                    "essential": True,
                    "portMappings": [{"containerPort": 3000, "protocol": "tcp"}],
                    "environment": [
                        {"name": "NODE_ENV", "value": "production"},
                        {"name": "NEXTAUTH_URL", "value": f"http://{args[2]}"},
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
                        {"name": "REDIS_CONNECTION_STRING", "value": f"redis://{args[7]}:6379"},
                        {"name": "LANGFUSE_S3_EVENT_UPLOAD_BUCKET", "value": args[9]},
                        {"name": "LANGFUSE_S3_EVENT_UPLOAD_PREFIX", "value": "events/"},
                        {"name": "LANGFUSE_S3_EVENT_UPLOAD_REGION", "value": region},
                        {"name": "LANGFUSE_S3_MEDIA_UPLOAD_BUCKET", "value": args[8]},
                        {"name": "LANGFUSE_S3_MEDIA_UPLOAD_ENABLED", "value": "true"},
                        {"name": "LANGFUSE_S3_BATCH_EXPORT_ENABLED", "value": "true"},
                        {"name": "LANGFUSE_S3_BATCH_EXPORT_BUCKET", "value": args[9]},
                        {"name": "LANGFUSE_S3_BATCH_EXPORT_PREFIX", "value": "exports/"},
                        {"name": "LANGFUSE_S3_BATCH_EXPORT_REGION", "value": region},
                        {
                            "name": "LANGFUSE_S3_MEDIA_DOWNLOAD_URL_EXPIRY_SECONDS",
                            "value": "604800",
                        },
                        {"name": "HOSTNAME", "value": "0.0.0.0"},
                        {"name": "TELEMETRY_ENABLED", "value": "true"},
                        {"name": "LANGFUSE_ENABLE_EXPERIMENTAL_FEATURES", "value": "true"},
                        {"name": "LANGFUSE_READ_FROM_CLICKHOUSE_ONLY", "value": "true"},
                        {"name": "LANGFUSE_RETURN_FROM_CLICKHOUSE", "value": "true"},
                    ],
                    "secrets": [
                        {"name": "DATABASE_URL", "valueFrom": args[1]},
                        {"name": "NEXTAUTH_SECRET", "valueFrom": args[3]},
                        {"name": "SALT", "valueFrom": args[4]},
                        {"name": "ENCRYPTION_KEY", "valueFrom": args[5]},
                        {"name": "CLICKHOUSE_PASSWORD", "valueFrom": args[6]},
                    ],
                    "logConfiguration": {
                        "logDriver": "awslogs",
                        "options": {
                            "awslogs-group": args[10],
                            "awslogs-region": region,
                            "awslogs-stream-prefix": "langfuse-web",
                        },
                    },
                    "healthCheck": {
                        "command": [
                            "CMD-SHELL",
                            "wget --no-verbose --tries=1 --spider http://localhost:3000/api/public/health || exit 1",
                        ],
                        "interval": 30,
                        "timeout": 10,
                        "retries": 3,
                        "startPeriod": 120,
                    },
                }
            ]
        )
    )

    task_definition = aws.ecs.TaskDefinition(
        "langfuse-web-task-def",
        family="llm-powerhouse-langfuse-web",
        network_mode="awsvpc",
        requires_compatibilities=["FARGATE"],
        execution_role_arn=execution_role_arn,
        task_role_arn=task_role_arn,
        cpu=cpu,
        memory=memory,
        container_definitions=container_def,
        tags=make_tags(tag_cfg, "llm-powerhouse-langfuse-web-task-def"),
    )

    service = aws.ecs.Service(
        "langfuse-web",
        name="llm-powerhouse-langfuse-web",
        cluster=cluster_arn,
        task_definition=task_definition.arn,
        desired_count=1,
        launch_type="FARGATE",
        network_configuration=aws.ecs.ServiceNetworkConfigurationArgs(
            subnets=private_subnet_ids,
            security_groups=[web_sg_id, clickhouse_client_sg_id, elasticache_sg_id],
            assign_public_ip=False,
        ),
        load_balancers=[
            aws.ecs.ServiceLoadBalancerArgs(
                target_group_arn=target_group_arn,
                container_name="langfuse-web",
                container_port=3000,
            ),
        ],
        deployment_maximum_percent=200,
        deployment_minimum_healthy_percent=50,
        health_check_grace_period_seconds=120,
        force_new_deployment=True,
        deployment_circuit_breaker=aws.ecs.ServiceDeploymentCircuitBreakerArgs(
            enable=True,
            rollback=True,
        ),
        tags=make_tags(tag_cfg, "llm-powerhouse-langfuse-web"),
    )

    scaling_target = aws.appautoscaling.Target(
        "langfuse-web-scaling-target",
        max_capacity=2,
        min_capacity=1,
        resource_id=pulumi.Output.all(cluster_arn, service.name).apply(
            lambda args: f"service/{args[0].split('/')[-1]}/{args[1]}"
        ),
        scalable_dimension="ecs:service:DesiredCount",
        service_namespace="ecs",
    )

    aws.appautoscaling.Policy(
        "langfuse-web-cpu-scaling",
        name="langfuse-web-cpu-scaling",
        policy_type="TargetTrackingScaling",
        resource_id=scaling_target.resource_id,
        scalable_dimension=scaling_target.scalable_dimension,
        service_namespace=scaling_target.service_namespace,
        target_tracking_scaling_policy_configuration=aws.appautoscaling.PolicyTargetTrackingScalingPolicyConfigurationArgs(
            predefined_metric_specification=aws.appautoscaling.PolicyTargetTrackingScalingPolicyConfigurationPredefinedMetricSpecificationArgs(
                predefined_metric_type="ECSServiceAverageCPUUtilization",
            ),
            target_value=70.0,
            scale_in_cooldown=60,
            scale_out_cooldown=60,
        ),
    )

    return LangfuseWebOutputs(
        service=service,
        task_definition=task_definition,
        log_group_name=log_group.name,
    )
