from dataclasses import dataclass

import pulumi
import pulumi_aws as aws

from llm_powerhouse.tags import TagConfig, make_tags


@dataclass
class LangfuseIamOutputs:
    execution_role: aws.iam.Role
    task_role: aws.iam.Role
    clickhouse_task_role: aws.iam.Role


def _ecs_assume_policy() -> str:
    return aws.iam.get_policy_document(
        statements=[
            aws.iam.GetPolicyDocumentStatementArgs(
                actions=["sts:AssumeRole"],
                principals=[
                    aws.iam.GetPolicyDocumentStatementPrincipalArgs(
                        type="Service",
                        identifiers=["ecs-tasks.amazonaws.com"],
                    )
                ],
            )
        ]
    ).json


def create_langfuse_iam(
    secret_arns: list,
    blob_bucket_arn: pulumi.Output,
    event_bucket_arn: pulumi.Output,
    tag_cfg: TagConfig,
) -> LangfuseIamOutputs:

    execution_role = aws.iam.Role(
        "langfuse-execution-role",
        assume_role_policy=_ecs_assume_policy(),
        tags=make_tags(tag_cfg, "llm-powerhouse-langfuse-execution-role"),
    )
    aws.iam.RolePolicy(
        "langfuse-execution-ecs-policy",
        role=execution_role.id,
        policy=aws.iam.get_policy_document(
            statements=[
                aws.iam.GetPolicyDocumentStatementArgs(
                    actions=[
                        "ecr:GetAuthorizationToken",
                        "ecr:BatchCheckLayerAvailability",
                        "ecr:GetDownloadUrlForLayer",
                        "ecr:BatchGetImage",
                    ],
                    resources=["*"],
                ),
                aws.iam.GetPolicyDocumentStatementArgs(
                    actions=[
                        "logs:CreateLogGroup",
                        "logs:CreateLogStream",
                        "logs:PutLogEvents",
                    ],
                    resources=["*"],
                ),
            ]
        ).json,
    )
    aws.iam.RolePolicy(
        "langfuse-execution-secrets-policy",
        role=execution_role.id,
        policy=pulumi.Output.all(*secret_arns).apply(
            lambda arns: (
                aws.iam.get_policy_document(
                    statements=[
                        aws.iam.GetPolicyDocumentStatementArgs(
                            actions=["secretsmanager:GetSecretValue"],
                            resources=list(arns),
                        )
                    ]
                ).json
            )
        ),
    )

    task_role = aws.iam.Role(
        "langfuse-task-role",
        assume_role_policy=_ecs_assume_policy(),
        tags=make_tags(tag_cfg, "llm-powerhouse-langfuse-task-role"),
    )
    aws.iam.RolePolicy(
        "langfuse-task-secrets-policy",
        role=task_role.id,
        policy=pulumi.Output.all(*secret_arns).apply(
            lambda arns: (
                aws.iam.get_policy_document(
                    statements=[
                        aws.iam.GetPolicyDocumentStatementArgs(
                            actions=["secretsmanager:GetSecretValue"],
                            resources=list(arns),
                        )
                    ]
                ).json
            )
        ),
    )
    aws.iam.RolePolicy(
        "langfuse-task-s3-policy",
        role=task_role.id,
        policy=pulumi.Output.all(blob_bucket_arn, event_bucket_arn).apply(
            lambda arns: (
                aws.iam.get_policy_document(
                    statements=[
                        aws.iam.GetPolicyDocumentStatementArgs(
                            actions=[
                                "s3:GetObject",
                                "s3:PutObject",
                                "s3:DeleteObject",
                                "s3:ListBucket",
                            ],
                            resources=[arns[0], f"{arns[0]}/*", arns[1], f"{arns[1]}/*"],
                        )
                    ]
                ).json
            )
        ),
    )

    clickhouse_task_role = aws.iam.Role(
        "langfuse-clickhouse-task-role",
        assume_role_policy=_ecs_assume_policy(),
        tags=make_tags(tag_cfg, "llm-powerhouse-langfuse-clickhouse-task-role"),
    )
    aws.iam.RolePolicy(
        "langfuse-clickhouse-task-secrets-policy",
        role=clickhouse_task_role.id,
        policy=pulumi.Output.all(*secret_arns).apply(
            lambda arns: (
                aws.iam.get_policy_document(
                    statements=[
                        aws.iam.GetPolicyDocumentStatementArgs(
                            actions=["secretsmanager:GetSecretValue"],
                            resources=list(arns),
                        )
                    ]
                ).json
            )
        ),
    )
    aws.iam.RolePolicy(
        "langfuse-clickhouse-task-efs-policy",
        role=clickhouse_task_role.id,
        policy=aws.iam.get_policy_document(
            statements=[
                aws.iam.GetPolicyDocumentStatementArgs(
                    actions=[
                        "elasticfilesystem:ClientMount",
                        "elasticfilesystem:ClientWrite",
                    ],
                    resources=["*"],
                )
            ]
        ).json,
    )

    return LangfuseIamOutputs(
        execution_role=execution_role,
        task_role=task_role,
        clickhouse_task_role=clickhouse_task_role,
    )
