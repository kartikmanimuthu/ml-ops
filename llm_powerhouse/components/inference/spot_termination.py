import json
from dataclasses import dataclass

import pulumi
import pulumi_aws as aws

from llm_powerhouse.tags import TagConfig, make_tags


@dataclass
class SpotTerminationOutputs:
    drain_lambda: aws.lambda_.Function
    switcher_lambda: aws.lambda_.Function


DRAIN_LAMBDA_CODE = """
import boto3
import os
import logging

logger = logging.getLogger()
logger.setLevel(logging.INFO)

ecs = boto3.client("ecs")
asg_client = boto3.client("autoscaling")

CLUSTER_NAME = os.environ["CLUSTER_NAME"]
SPOT_ASG_NAME = os.environ["SPOT_ASG_NAME"]
SPOT_CP_NAME = os.environ["SPOT_CP_NAME"]
ONDEMAND_CP_NAME = os.environ["ONDEMAND_CP_NAME"]
ONDEMAND_ASG_NAME = os.environ["ONDEMAND_ASG_NAME"]
SERVICE_NAMES = os.environ["SERVICE_NAMES"].split(",")


def handler(event, context):
    instance_id = event["detail"]["instance-id"]
    logger.info(f"Spot interruption for instance {instance_id}")

    # Verify instance belongs to our spot ASG before acting
    try:
        resp = asg_client.describe_auto_scaling_instances(InstanceIds=[instance_id])
        instances = resp.get("AutoScalingInstances", [])
        if not instances or instances[0]["AutoScalingGroupName"] != SPOT_ASG_NAME:
            logger.info(f"Instance {instance_id} not in {SPOT_ASG_NAME}, ignoring")
            return
    except Exception as e:
        logger.warning(f"Could not verify ASG membership for {instance_id}: {e}, proceeding anyway")

    try:
        # Find container instance ARN
        paginator = ecs.get_paginator("list_container_instances")
        container_instance_arn = None
        for page in paginator.paginate(cluster=CLUSTER_NAME):
            if not page["containerInstanceArns"]:
                continue
            details = ecs.describe_container_instances(
                cluster=CLUSTER_NAME,
                containerInstances=page["containerInstanceArns"],
            )["containerInstances"]
            for ci in details:
                if ci.get("ec2InstanceId") == instance_id:
                    container_instance_arn = ci["containerInstanceArn"]
                    break
            if container_instance_arn:
                break

        if not container_instance_arn:
            logger.warning(f"No container instance found for {instance_id}, skipping drain")
        else:
            ecs.update_container_instances_state(
                cluster=CLUSTER_NAME,
                containerInstances=[container_instance_arn],
                status="DRAINING",
            )
            logger.info(f"Marked {container_instance_arn} as DRAINING")

        # Flip cluster default strategy to on-demand
        ecs.put_cluster_capacity_providers(
            cluster=CLUSTER_NAME,
            capacityProviders=[SPOT_CP_NAME, ONDEMAND_CP_NAME],
            defaultCapacityProviderStrategy=[
                {"capacityProvider": SPOT_CP_NAME, "weight": 0, "base": 0},
                {"capacityProvider": ONDEMAND_CP_NAME, "weight": 100, "base": 1},
            ],
        )
        logger.info("Flipped cluster default strategy to on-demand")

        # Flip each service's capacity provider strategy to on-demand
        for svc in SERVICE_NAMES:
            svc = svc.strip()
            if not svc:
                continue
            ecs.update_service(
                cluster=CLUSTER_NAME,
                service=svc,
                capacityProviderStrategy=[
                    {"capacityProvider": ONDEMAND_CP_NAME, "weight": 100, "base": 1},
                ],
            )
            logger.info(f"Updated service {svc} to use on-demand CP")

        # Scale up on-demand ASG
        asg_client.set_desired_capacity(
            AutoScalingGroupName=ONDEMAND_ASG_NAME,
            DesiredCapacity=1,
        )
        logger.info(f"Set {ONDEMAND_ASG_NAME} desired_capacity=1")

    except Exception as e:
        logger.error(f"Drain handler failed: {e}", exc_info=True)
        raise
"""

SWITCHER_LAMBDA_CODE = """
import boto3
import os
import logging

logger = logging.getLogger()
logger.setLevel(logging.INFO)

ecs = boto3.client("ecs")
asg_client = boto3.client("autoscaling")

CLUSTER_NAME = os.environ["CLUSTER_NAME"]
SPOT_ASG_NAME = os.environ["SPOT_ASG_NAME"]
ONDEMAND_ASG_NAME = os.environ["ONDEMAND_ASG_NAME"]
SPOT_CP_NAME = os.environ["SPOT_CP_NAME"]
ONDEMAND_CP_NAME = os.environ["ONDEMAND_CP_NAME"]
SERVICE_NAMES = os.environ["SERVICE_NAMES"].split(",")


def handler(event, context):
    try:
        # Check current cluster strategy - exit if already on spot
        cluster = ecs.describe_clusters(clusters=[CLUSTER_NAME])["clusters"][0]
        strategy = {
            s["capacityProvider"]: s
            for s in cluster.get("defaultCapacityProviderStrategy", [])
        }
        spot_weight = strategy.get(SPOT_CP_NAME, {}).get("weight", 0)
        if spot_weight > 0:
            logger.info("Cluster already on spot, nothing to do")
            return

        # Check spot ASG for a healthy InService instance
        resp = asg_client.describe_auto_scaling_groups(AutoScalingGroupNames=[SPOT_ASG_NAME])
        instances = resp["AutoScalingGroups"][0].get("Instances", [])
        inservice = [i for i in instances if i["LifecycleState"] == "InService"]
        if not inservice:
            logger.info("No InService spot instances yet, will retry")
            return

        # Verify at least one is ACTIVE in ECS with agent connected
        spot_instance_ids = {i["InstanceId"] for i in inservice}
        paginator = ecs.get_paginator("list_container_instances")
        healthy = False
        for page in paginator.paginate(cluster=CLUSTER_NAME, status="ACTIVE"):
            if not page["containerInstanceArns"]:
                continue
            details = ecs.describe_container_instances(
                cluster=CLUSTER_NAME,
                containerInstances=page["containerInstanceArns"],
            )["containerInstances"]
            for ci in details:
                if ci.get("ec2InstanceId") in spot_instance_ids and ci.get("agentConnected"):
                    healthy = True
                    break
            if healthy:
                break

        if not healthy:
            logger.info("Spot instance not yet ACTIVE in ECS, will retry")
            return

        # Flip cluster default strategy back to spot
        ecs.put_cluster_capacity_providers(
            cluster=CLUSTER_NAME,
            capacityProviders=[SPOT_CP_NAME, ONDEMAND_CP_NAME],
            defaultCapacityProviderStrategy=[
                {"capacityProvider": SPOT_CP_NAME, "weight": 100, "base": 1},
                {"capacityProvider": ONDEMAND_CP_NAME, "weight": 0, "base": 0},
            ],
        )
        logger.info("Flipped cluster default strategy back to spot")

        # Flip each service's capacity provider strategy back to spot
        for svc in SERVICE_NAMES:
            svc = svc.strip()
            if not svc:
                continue
            ecs.update_service(
                cluster=CLUSTER_NAME,
                service=svc,
                capacityProviderStrategy=[
                    {"capacityProvider": SPOT_CP_NAME, "weight": 100, "base": 1},
                ],
            )
            logger.info(f"Updated service {svc} back to spot CP")

        # Scale down on-demand ASG (ECS drains tasks before EC2 terminates)
        asg_client.set_desired_capacity(
            AutoScalingGroupName=ONDEMAND_ASG_NAME,
            DesiredCapacity=0,
        )
        logger.info(f"Set {ONDEMAND_ASG_NAME} desired_capacity=0")

    except Exception as e:
        logger.error(f"Switcher handler failed: {e}", exc_info=True)
        raise
"""


def create_spot_termination_handler(
    cluster_name: pulumi.Output,
    spot_asg_name: pulumi.Output,
    ondemand_asg_name: pulumi.Output,
    spot_cp_name: pulumi.Output,
    ondemand_cp_name: pulumi.Output,
    cluster_arn: pulumi.Output,
    spot_asg_arn: pulumi.Output,
    ondemand_asg_arn: pulumi.Output,
    tag_cfg: TagConfig,
) -> SpotTerminationOutputs:

    lambda_role = aws.iam.Role(
        "spot-termination-lambda-role",
        assume_role_policy=aws.iam.get_policy_document(
            statements=[
                aws.iam.GetPolicyDocumentStatementArgs(
                    actions=["sts:AssumeRole"],
                    principals=[
                        aws.iam.GetPolicyDocumentStatementPrincipalArgs(
                            type="Service",
                            identifiers=["lambda.amazonaws.com"],
                        )
                    ],
                )
            ]
        ).json,
        tags=make_tags(tag_cfg, "llm-powerhouse-spot-termination-lambda-role"),
    )

    aws.iam.RolePolicy(
        "spot-termination-lambda-policy",
        role=lambda_role.id,
        policy=pulumi.Output.all(cluster_arn, spot_asg_arn, ondemand_asg_arn).apply(
            lambda args: (
                aws.iam.get_policy_document(
                    statements=[
                        aws.iam.GetPolicyDocumentStatementArgs(
                            actions=[
                                "ecs:ListContainerInstances",
                                "ecs:DescribeContainerInstances",
                                "ecs:UpdateContainerInstancesState",
                                "ecs:PutClusterCapacityProviders",
                                "ecs:DescribeClusters",
                            ],
                            resources=[args[0], f"{args[0]}/*"],
                        ),
                        aws.iam.GetPolicyDocumentStatementArgs(
                            actions=["ecs:UpdateService"],
                            resources=["*"],
                        ),
                        aws.iam.GetPolicyDocumentStatementArgs(
                            actions=["autoscaling:SetDesiredCapacity"],
                            resources=[args[1], args[2]],
                        ),
                        aws.iam.GetPolicyDocumentStatementArgs(
                            actions=[
                                "autoscaling:DescribeAutoScalingGroups",
                                "autoscaling:DescribeAutoScalingInstances",
                            ],
                            resources=["*"],
                        ),
                        aws.iam.GetPolicyDocumentStatementArgs(
                            actions=[
                                "logs:CreateLogGroup",
                                "logs:CreateLogStream",
                                "logs:PutLogEvents",
                            ],
                            resources=["arn:aws:logs:*:*:*"],
                        ),
                    ]
                ).json
            )
        ),
    )

    drain_lambda = aws.lambda_.Function(
        "spot-drain-lambda",
        name="llm-powerhouse-spot-drain",
        runtime="python3.12",
        handler="index.handler",
        role=lambda_role.arn,
        code=pulumi.AssetArchive(
            {
                "index.py": pulumi.StringAsset(DRAIN_LAMBDA_CODE),
            }
        ),
        timeout=30,
        memory_size=128,
        environment=aws.lambda_.FunctionEnvironmentArgs(
            variables=pulumi.Output.all(
                cluster_name, spot_asg_name, spot_cp_name, ondemand_cp_name, ondemand_asg_name
            ).apply(
                lambda args: {
                    "CLUSTER_NAME": args[0],
                    "SPOT_ASG_NAME": args[1],
                    "SPOT_CP_NAME": args[2],
                    "ONDEMAND_CP_NAME": args[3],
                    "ONDEMAND_ASG_NAME": args[4],
                    "SERVICE_NAMES": "llm-powerhouse-gemma-4-it,llm-powerhouse-custom-gemma-4",
                }
            ),
        ),
        tags=make_tags(tag_cfg, "llm-powerhouse-spot-drain"),
    )

    switcher_lambda = aws.lambda_.Function(
        "spot-switcher-lambda",
        name="llm-powerhouse-spot-switcher",
        runtime="python3.12",
        handler="index.handler",
        role=lambda_role.arn,
        code=pulumi.AssetArchive(
            {
                "index.py": pulumi.StringAsset(SWITCHER_LAMBDA_CODE),
            }
        ),
        timeout=30,
        memory_size=128,
        environment=aws.lambda_.FunctionEnvironmentArgs(
            variables=pulumi.Output.all(
                cluster_name, spot_asg_name, ondemand_asg_name, spot_cp_name, ondemand_cp_name
            ).apply(
                lambda args: {
                    "CLUSTER_NAME": args[0],
                    "SPOT_ASG_NAME": args[1],
                    "ONDEMAND_ASG_NAME": args[2],
                    "SPOT_CP_NAME": args[3],
                    "ONDEMAND_CP_NAME": args[4],
                    "SERVICE_NAMES": "llm-powerhouse-gemma-4-it,llm-powerhouse-custom-gemma-4",
                }
            ),
        ),
        tags=make_tags(tag_cfg, "llm-powerhouse-spot-switcher"),
    )

    drain_rule = aws.cloudwatch.EventRule(
        "spot-interruption-rule",
        name="llm-powerhouse-spot-interruption",
        event_pattern=json.dumps(
            {
                "source": ["aws.ec2"],
                "detail-type": ["EC2 Spot Instance Interruption Warning"],
            }
        ),
        tags=make_tags(tag_cfg, "llm-powerhouse-spot-interruption-rule"),
    )

    aws.cloudwatch.EventTarget(
        "spot-interruption-target",
        rule=drain_rule.name,
        arn=drain_lambda.arn,
    )

    aws.lambda_.Permission(
        "spot-drain-lambda-permission",
        action="lambda:InvokeFunction",
        function=drain_lambda.name,
        principal="events.amazonaws.com",
        source_arn=drain_rule.arn,
    )

    switcher_rule = aws.cloudwatch.EventRule(
        "spot-switcher-rule",
        name="llm-powerhouse-spot-switcher",
        schedule_expression="rate(5 minutes)",
        tags=make_tags(tag_cfg, "llm-powerhouse-spot-switcher-rule"),
    )

    aws.cloudwatch.EventTarget(
        "spot-switcher-target",
        rule=switcher_rule.name,
        arn=switcher_lambda.arn,
    )

    aws.lambda_.Permission(
        "spot-switcher-lambda-permission",
        action="lambda:InvokeFunction",
        function=switcher_lambda.name,
        principal="events.amazonaws.com",
        source_arn=switcher_rule.arn,
    )

    return SpotTerminationOutputs(
        drain_lambda=drain_lambda,
        switcher_lambda=switcher_lambda,
    )
