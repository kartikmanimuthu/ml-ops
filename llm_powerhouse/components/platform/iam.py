from dataclasses import dataclass

import pulumi
import pulumi_aws as aws

from llm_powerhouse.tags import TagConfig, make_tags


@dataclass
class IamOutputs:
    execution_role: aws.iam.Role
    task_role: aws.iam.Role
    instance_profile: aws.iam.InstanceProfile
    custom_vllm_task_role: aws.iam.Role
    litellm_execution_role: aws.iam.Role
    litellm_task_role: aws.iam.Role
    bastion_instance_profile: aws.iam.InstanceProfile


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


def _ec2_assume_policy() -> str:
    return aws.iam.get_policy_document(
        statements=[
            aws.iam.GetPolicyDocumentStatementArgs(
                actions=["sts:AssumeRole"],
                principals=[
                    aws.iam.GetPolicyDocumentStatementPrincipalArgs(
                        type="Service",
                        identifiers=["ec2.amazonaws.com"],
                    )
                ],
            )
        ]
    ).json


def create_iam_roles(
    hf_secret_arn: pulumi.Output,
    model_bucket_arn: pulumi.Output,
    litellm_master_key_arn: pulumi.Output,
    litellm_salt_key_arn: pulumi.Output,
    litellm_db_secret_arn: pulumi.Output,
    ecr_repo_arns: list,
    tag_cfg: TagConfig,
) -> IamOutputs:

    # ── ECS Execution Role (base vLLM) ────────────────────────────────────────
    execution_role = aws.iam.Role(
        "ecs-execution-role",
        assume_role_policy=_ecs_assume_policy(),
        tags=make_tags(tag_cfg, "llm-powerhouse-ecs-execution-role"),
    )
    aws.iam.RolePolicy(
        "execution-role-ecs-policy",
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
        "execution-role-secrets-policy",
        role=execution_role.id,
        policy=hf_secret_arn.apply(
            lambda arn: (
                aws.iam.get_policy_document(
                    statements=[
                        aws.iam.GetPolicyDocumentStatementArgs(
                            actions=["secretsmanager:GetSecretValue"],
                            resources=[arn],
                        )
                    ]
                ).json
            )
        ),
    )

    # ── ECS Task Role (base vLLM — EFS mount) ─────────────────────────────────
    task_role = aws.iam.Role(
        "ecs-task-role",
        assume_role_policy=_ecs_assume_policy(),
        tags=make_tags(tag_cfg, "llm-powerhouse-ecs-task-role"),
    )
    aws.iam.RolePolicy(
        "task-role-efs-policy",
        role=task_role.id,
        policy=aws.iam.get_policy_document(
            statements=[
                aws.iam.GetPolicyDocumentStatementArgs(
                    actions=[
                        "elasticfilesystem:ClientMount",
                        "elasticfilesystem:ClientWrite",
                        "elasticfilesystem:ClientRootAccess",
                    ],
                    resources=["*"],
                )
            ]
        ).json,
    )

    # ── EC2 Instance Role (GPU ECS instances) ─────────────────────────────────
    instance_role = aws.iam.Role(
        "ecs-instance-role",
        assume_role_policy=_ec2_assume_policy(),
        tags=make_tags(tag_cfg, "llm-powerhouse-ec2-instance-role"),
    )
    aws.iam.RolePolicy(
        "instance-role-ecs-policy",
        role=instance_role.id,
        policy=aws.iam.get_policy_document(
            statements=[
                aws.iam.GetPolicyDocumentStatementArgs(
                    actions=[
                        "ecs:CreateCluster",
                        "ecs:DeregisterContainerInstance",
                        "ecs:DiscoverPollEndpoint",
                        "ecs:Poll",
                        "ecs:RegisterContainerInstance",
                        "ecs:StartTelemetrySession",
                        "ecs:Submit*",
                        "ecs:UpdateContainerInstancesState",
                    ],
                    resources=["*"],
                ),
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
                        "logs:DescribeLogStreams",
                    ],
                    resources=["*"],
                ),
            ]
        ).json,
    )
    aws.iam.RolePolicy(
        "instance-role-ssm-policy",
        role=instance_role.id,
        policy=aws.iam.get_policy_document(
            statements=[
                aws.iam.GetPolicyDocumentStatementArgs(
                    actions=[
                        "ssm:DescribeAssociation",
                        "ssm:GetDeployablePatchSnapshotForInstance",
                        "ssm:GetDocument",
                        "ssm:DescribeDocument",
                        "ssm:GetManifest",
                        "ssm:GetParameter",
                        "ssm:GetParameters",
                        "ssm:ListAssociations",
                        "ssm:ListInstanceAssociations",
                        "ssm:PutInventory",
                        "ssm:PutComplianceItems",
                        "ssm:PutConfigurePackageResult",
                        "ssm:UpdateAssociationStatus",
                        "ssm:UpdateInstanceAssociationStatus",
                        "ssm:UpdateInstanceInformation",
                    ],
                    resources=["*"],
                ),
                aws.iam.GetPolicyDocumentStatementArgs(
                    actions=[
                        "ssmmessages:CreateControlChannel",
                        "ssmmessages:CreateDataChannel",
                        "ssmmessages:OpenControlChannel",
                        "ssmmessages:OpenDataChannel",
                    ],
                    resources=["*"],
                ),
                aws.iam.GetPolicyDocumentStatementArgs(
                    actions=[
                        "ec2messages:AcknowledgeMessage",
                        "ec2messages:DeleteMessage",
                        "ec2messages:FailMessage",
                        "ec2messages:GetEndpoint",
                        "ec2messages:GetMessages",
                        "ec2messages:SendReply",
                    ],
                    resources=["*"],
                ),
            ]
        ).json,
    )
    aws.iam.RolePolicy(
        "instance-role-cloudwatch-policy",
        role=instance_role.id,
        policy=aws.iam.get_policy_document(
            statements=[
                aws.iam.GetPolicyDocumentStatementArgs(
                    actions=[
                        "cloudwatch:PutMetricData",
                        "ec2:DescribeVolumes",
                        "ec2:DescribeTags",
                        "logs:PutLogEvents",
                        "logs:DescribeLogStreams",
                        "logs:DescribeLogGroups",
                        "logs:CreateLogStream",
                        "logs:CreateLogGroup",
                    ],
                    resources=["*"],
                ),
                aws.iam.GetPolicyDocumentStatementArgs(
                    actions=["ssm:GetParameter"],
                    resources=["arn:aws:ssm:*:*:parameter/AmazonCloudWatch-*"],
                ),
            ]
        ).json,
    )
    instance_profile = aws.iam.InstanceProfile(
        "ecs-instance-profile",
        role=instance_role.name,
        tags=make_tags(tag_cfg, "llm-powerhouse-ecs-instance-profile"),
    )

    # ── Custom vLLM Task Role (S3 model download + EFS) ───────────────────────
    custom_vllm_task_role = aws.iam.Role(
        "custom-vllm-task-role",
        assume_role_policy=_ecs_assume_policy(),
        tags=make_tags(tag_cfg, "llm-powerhouse-custom-vllm-task-role"),
    )
    aws.iam.RolePolicy(
        "custom-vllm-task-s3-policy",
        role=custom_vllm_task_role.id,
        policy=model_bucket_arn.apply(
            lambda arn: (
                aws.iam.get_policy_document(
                    statements=[
                        aws.iam.GetPolicyDocumentStatementArgs(
                            actions=["s3:GetObject"],
                            resources=[f"{arn}/*"],
                        )
                    ]
                ).json
            )
        ),
    )
    aws.iam.RolePolicy(
        "custom-vllm-task-efs-policy",
        role=custom_vllm_task_role.id,
        policy=aws.iam.get_policy_document(
            statements=[
                aws.iam.GetPolicyDocumentStatementArgs(
                    actions=[
                        "elasticfilesystem:ClientMount",
                        "elasticfilesystem:ClientWrite",
                        "elasticfilesystem:ClientRootAccess",
                    ],
                    resources=["*"],
                )
            ]
        ).json,
    )

    # ── LiteLLM Execution Role ─────────────────────────────────────────────────
    litellm_execution_role = aws.iam.Role(
        "litellm-execution-role",
        assume_role_policy=_ecs_assume_policy(),
        tags=make_tags(tag_cfg, "llm-powerhouse-litellm-execution-role"),
    )
    aws.iam.RolePolicy(
        "litellm-execution-ecs-policy",
        role=litellm_execution_role.id,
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
        "litellm-execution-secrets-policy",
        role=litellm_execution_role.id,
        policy=pulumi.Output.all(
            litellm_master_key_arn, litellm_salt_key_arn, litellm_db_secret_arn
        ).apply(
            lambda arns: (
                aws.iam.get_policy_document(
                    statements=[
                        aws.iam.GetPolicyDocumentStatementArgs(
                            actions=["secretsmanager:GetSecretValue"],
                            resources=arns,
                        )
                    ]
                ).json
            )
        ),
    )

    # ── LiteLLM Task Role ─────────────────────────────────────────────────────
    litellm_task_role = aws.iam.Role(
        "litellm-task-role",
        assume_role_policy=_ecs_assume_policy(),
        tags=make_tags(tag_cfg, "llm-powerhouse-litellm-task-role"),
    )

    # ── Bastion Role (SSM + ECR push + S3 model bucket) ───────────────────────
    bastion_role = aws.iam.Role(
        "bastion-role",
        assume_role_policy=_ec2_assume_policy(),
        tags=make_tags(tag_cfg, "llm-powerhouse-bastion-role"),
    )
    aws.iam.RolePolicy(
        "bastion-ssm-policy",
        role=bastion_role.id,
        policy=aws.iam.get_policy_document(
            statements=[
                aws.iam.GetPolicyDocumentStatementArgs(
                    actions=[
                        "ssm:DescribeAssociation",
                        "ssm:GetDeployablePatchSnapshotForInstance",
                        "ssm:GetDocument",
                        "ssm:DescribeDocument",
                        "ssm:GetManifest",
                        "ssm:GetParameter",
                        "ssm:GetParameters",
                        "ssm:ListAssociations",
                        "ssm:ListInstanceAssociations",
                        "ssm:PutInventory",
                        "ssm:PutComplianceItems",
                        "ssm:PutConfigurePackageResult",
                        "ssm:UpdateAssociationStatus",
                        "ssm:UpdateInstanceAssociationStatus",
                        "ssm:UpdateInstanceInformation",
                    ],
                    resources=["*"],
                ),
                aws.iam.GetPolicyDocumentStatementArgs(
                    actions=[
                        "ssmmessages:CreateControlChannel",
                        "ssmmessages:CreateDataChannel",
                        "ssmmessages:OpenControlChannel",
                        "ssmmessages:OpenDataChannel",
                    ],
                    resources=["*"],
                ),
                aws.iam.GetPolicyDocumentStatementArgs(
                    actions=[
                        "ec2messages:AcknowledgeMessage",
                        "ec2messages:DeleteMessage",
                        "ec2messages:FailMessage",
                        "ec2messages:GetEndpoint",
                        "ec2messages:GetMessages",
                        "ec2messages:SendReply",
                    ],
                    resources=["*"],
                ),
            ]
        ).json,
    )
    aws.iam.RolePolicy(
        "bastion-ecr-policy",
        role=bastion_role.id,
        policy=pulumi.Output.all(*ecr_repo_arns).apply(
            lambda arns: (
                aws.iam.get_policy_document(
                    statements=[
                        aws.iam.GetPolicyDocumentStatementArgs(
                            actions=["ecr:GetAuthorizationToken"],
                            resources=["*"],
                        ),
                        aws.iam.GetPolicyDocumentStatementArgs(
                            actions=[
                                "ecr:BatchGetImage",
                                "ecr:InitiateLayerUpload",
                                "ecr:UploadLayerPart",
                                "ecr:CompleteLayerUpload",
                                "ecr:PutImage",
                                "ecr:BatchCheckLayerAvailability",
                            ],
                            resources=list(arns),
                        ),
                    ]
                ).json
            )
        ),
    )
    aws.iam.RolePolicy(
        "bastion-s3-policy",
        role=bastion_role.id,
        policy=model_bucket_arn.apply(
            lambda arn: (
                aws.iam.get_policy_document(
                    statements=[
                        aws.iam.GetPolicyDocumentStatementArgs(
                            actions=["s3:PutObject", "s3:GetObject", "s3:ListBucket"],
                            resources=[arn, f"{arn}/*"],
                        )
                    ]
                ).json
            )
        ),
    )
    bastion_instance_profile = aws.iam.InstanceProfile(
        "bastion-instance-profile",
        role=bastion_role.name,
        tags=make_tags(tag_cfg, "llm-powerhouse-bastion-instance-profile"),
    )

    return IamOutputs(
        execution_role=execution_role,
        task_role=task_role,
        instance_profile=instance_profile,
        custom_vllm_task_role=custom_vllm_task_role,
        litellm_execution_role=litellm_execution_role,
        litellm_task_role=litellm_task_role,
        bastion_instance_profile=bastion_instance_profile,
    )
