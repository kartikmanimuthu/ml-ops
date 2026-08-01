import base64
from dataclasses import dataclass

import pulumi
import pulumi_aws as aws

from llm_powerhouse.tags import TagConfig, make_tags


@dataclass
class ClusterOutputs:
    cluster: aws.ecs.Cluster
    cluster_arn: pulumi.Output
    cluster_name: pulumi.Output
    spot_capacity_provider: aws.ecs.CapacityProvider
    spot_capacity_provider_name: pulumi.Output
    ondemand_capacity_provider: aws.ecs.CapacityProvider
    ondemand_capacity_provider_name: pulumi.Output
    spot_asg_name: pulumi.Output
    ondemand_asg_name: pulumi.Output
    ondemand_asg_arn: pulumi.Output
    asg_arn: pulumi.Output  # spot ASG arn (kept for monitoring compat)


def create_cluster(
    instance_type: str,
    # Either a literal AMI id from config, or an Output resolved from SSM.
    ami_id: pulumi.Input,
    root_volume_size_gb: int,
    min_capacity: int,
    max_capacity: int,
    desired_capacity: int,
    private_subnet_ids: pulumi.Output,
    gpu_ecs_sg_id: pulumi.Output,
    instance_profile_arn: pulumi.Output,
    tag_cfg: TagConfig,
    use_spot: bool = False,
    on_demand_base_capacity: int = 0,
) -> ClusterOutputs:
    cluster_name = "llm-powerhouse-gpu-cluster"

    cluster = aws.ecs.Cluster(
        "llm-powerhouse-gpu-cluster",
        name=cluster_name,
        settings=[
            aws.ecs.ClusterSettingArgs(name="containerInsights", value="enabled"),
        ],
        tags=make_tags(tag_cfg, cluster_name),
    )

    user_data = base64.b64encode(
        f"""#!/bin/bash
echo "ECS_CLUSTER={cluster_name}" >> /etc/ecs/ecs.config
echo "ECS_ENABLE_GPU_SUPPORT=true" >> /etc/ecs/ecs.config
echo "ECS_ENABLE_SPOT_INSTANCE_DRAINING=true" >> /etc/ecs/ecs.config
echo "ECS_CONTAINER_STOP_TIMEOUT=120s" >> /etc/ecs/ecs.config
""".encode()
    ).decode()

    launch_template = aws.ec2.LaunchTemplate(
        "llm-powerhouse-gpu-lt",
        image_id=ami_id,
        instance_type=instance_type,
        iam_instance_profile=aws.ec2.LaunchTemplateIamInstanceProfileArgs(
            arn=instance_profile_arn,
        ),
        user_data=user_data,
        vpc_security_group_ids=[gpu_ecs_sg_id],
        block_device_mappings=[
            aws.ec2.LaunchTemplateBlockDeviceMappingArgs(
                device_name="/dev/xvda",
                ebs=aws.ec2.LaunchTemplateBlockDeviceMappingEbsArgs(
                    volume_size=root_volume_size_gb,
                    volume_type="gp3",
                    # Pulumi's generated stubs type these as str; the provider
                    # accepts and expects real booleans here.
                    delete_on_termination=True,  # type: ignore[arg-type]
                    encrypted=True,  # type: ignore[arg-type]
                ),
            )
        ],
        metadata_options=aws.ec2.LaunchTemplateMetadataOptionsArgs(
            http_endpoint="enabled",
            http_tokens="required",
            http_put_response_hop_limit=2,
        ),
        monitoring=aws.ec2.LaunchTemplateMonitoringArgs(enabled=True),
        tag_specifications=[
            aws.ec2.LaunchTemplateTagSpecificationArgs(
                resource_type="instance",
                tags=make_tags(tag_cfg, "llm-powerhouse-gpu-instance"),
            ),
            aws.ec2.LaunchTemplateTagSpecificationArgs(
                resource_type="volume",
                tags=make_tags(tag_cfg, "llm-powerhouse-gpu-volume"),
            ),
        ],
        tags=make_tags(tag_cfg, "llm-powerhouse-gpu-lt"),
    )

    spot_asg = aws.autoscaling.Group(
        "llm-powerhouse-gpu-spot-asg",
        min_size=0,
        max_size=max_capacity,
        desired_capacity=0,
        vpc_zone_identifiers=private_subnet_ids,
        protect_from_scale_in=True,
        health_check_type="EC2",
        health_check_grace_period=300,
        mixed_instances_policy=aws.autoscaling.GroupMixedInstancesPolicyArgs(
            launch_template=aws.autoscaling.GroupMixedInstancesPolicyLaunchTemplateArgs(
                launch_template_specification=aws.autoscaling.GroupMixedInstancesPolicyLaunchTemplateLaunchTemplateSpecificationArgs(
                    launch_template_id=launch_template.id,
                    version="$Latest",
                ),
                overrides=[
                    aws.autoscaling.GroupMixedInstancesPolicyLaunchTemplateOverrideArgs(
                        instance_type=instance_type,
                    ),
                ],
            ),
            instances_distribution=aws.autoscaling.GroupMixedInstancesPolicyInstancesDistributionArgs(
                on_demand_base_capacity=0,
                on_demand_percentage_above_base_capacity=0,
                spot_allocation_strategy="capacity-optimized",
            ),
        ),
        tags=[
            aws.autoscaling.GroupTagArgs(
                key="AmazonECSManaged", value="true", propagate_at_launch=True
            ),
            aws.autoscaling.GroupTagArgs(
                key="Name", value="llm-powerhouse-gpu-spot-instance", propagate_at_launch=True
            ),
            aws.autoscaling.GroupTagArgs(
                key="Project", value="llm-powerhouse", propagate_at_launch=True
            ),
            aws.autoscaling.GroupTagArgs(key="SpotPool", value="true", propagate_at_launch=True),
        ],
    )

    ondemand_asg = aws.autoscaling.Group(
        "llm-powerhouse-gpu-ondemand-asg",
        min_size=0,
        max_size=max_capacity,
        desired_capacity=0,
        vpc_zone_identifiers=private_subnet_ids,
        protect_from_scale_in=True,
        health_check_type="EC2",
        health_check_grace_period=300,
        launch_template=aws.autoscaling.GroupLaunchTemplateArgs(
            id=launch_template.id,
            version="$Latest",
        ),
        tags=[
            aws.autoscaling.GroupTagArgs(
                key="AmazonECSManaged", value="true", propagate_at_launch=True
            ),
            aws.autoscaling.GroupTagArgs(
                key="Name", value="llm-powerhouse-gpu-ondemand-instance", propagate_at_launch=True
            ),
            aws.autoscaling.GroupTagArgs(
                key="Project", value="llm-powerhouse", propagate_at_launch=True
            ),
            aws.autoscaling.GroupTagArgs(
                key="OnDemandFallback", value="true", propagate_at_launch=True
            ),
        ],
    )

    spot_cp = aws.ecs.CapacityProvider(
        "llm-powerhouse-gpu-spot-cp",
        auto_scaling_group_provider=aws.ecs.CapacityProviderAutoScalingGroupProviderArgs(
            auto_scaling_group_arn=spot_asg.arn,
            managed_scaling=aws.ecs.CapacityProviderAutoScalingGroupProviderManagedScalingArgs(
                status="ENABLED",
                target_capacity=100,
                minimum_scaling_step_size=1,
                maximum_scaling_step_size=1,
                instance_warmup_period=300,
            ),
            managed_termination_protection="ENABLED",
        ),
        tags=make_tags(tag_cfg, "llm-powerhouse-gpu-spot-cp"),
    )

    ondemand_cp = aws.ecs.CapacityProvider(
        "llm-powerhouse-gpu-ondemand-cp",
        auto_scaling_group_provider=aws.ecs.CapacityProviderAutoScalingGroupProviderArgs(
            auto_scaling_group_arn=ondemand_asg.arn,
            managed_scaling=aws.ecs.CapacityProviderAutoScalingGroupProviderManagedScalingArgs(
                status="ENABLED",
                target_capacity=100,
                minimum_scaling_step_size=1,
                maximum_scaling_step_size=1,
                instance_warmup_period=300,
            ),
            managed_termination_protection="ENABLED",
        ),
        tags=make_tags(tag_cfg, "llm-powerhouse-gpu-ondemand-cp"),
    )

    aws.ecs.ClusterCapacityProviders(
        "llm-powerhouse-gpu-cluster-cps",
        cluster_name=cluster.name,
        capacity_providers=[spot_cp.name, ondemand_cp.name],
        default_capacity_provider_strategies=[
            aws.ecs.ClusterCapacityProvidersDefaultCapacityProviderStrategyArgs(
                capacity_provider=spot_cp.name,
                weight=100,
                base=1,
            ),
            aws.ecs.ClusterCapacityProvidersDefaultCapacityProviderStrategyArgs(
                capacity_provider=ondemand_cp.name,
                weight=0,
                base=0,
            ),
        ],
    )

    return ClusterOutputs(
        cluster=cluster,
        cluster_arn=cluster.arn,
        cluster_name=cluster.name,
        spot_capacity_provider=spot_cp,
        spot_capacity_provider_name=spot_cp.name,
        ondemand_capacity_provider=ondemand_cp,
        ondemand_capacity_provider_name=ondemand_cp.name,
        spot_asg_name=spot_asg.name,
        ondemand_asg_name=ondemand_asg.name,
        ondemand_asg_arn=ondemand_asg.arn,
        asg_arn=spot_asg.arn,
    )
