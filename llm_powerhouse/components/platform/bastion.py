from dataclasses import dataclass

import pulumi
import pulumi_aws as aws

from llm_powerhouse.tags import TagConfig, make_tags


@dataclass
class BastionOutputs:
    instance: aws.ec2.Instance
    instance_id: pulumi.Output


def create_bastion(
    public_subnet_ids: pulumi.Output,
    bastion_sg_id: pulumi.Output,
    bastion_instance_profile_name: pulumi.Output,
    tag_cfg: TagConfig,
) -> BastionOutputs:
    # Resolve latest Amazon Linux 2023 AMI via SSM parameter (no hardcoded AMI ID)
    al2023_ami = aws.ssm.get_parameter(
        name="/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
    )

    instance = aws.ec2.Instance(
        "llm-powerhouse-bastion",
        ami=al2023_ami.value,
        instance_type="t3.small",
        subnet_id=public_subnet_ids.apply(lambda ids: ids[0]),
        vpc_security_group_ids=[bastion_sg_id],
        iam_instance_profile=bastion_instance_profile_name,
        metadata_options=aws.ec2.InstanceMetadataOptionsArgs(
            http_endpoint="enabled",
            http_tokens="required",  # IMDSv2
        ),
        root_block_device=aws.ec2.InstanceRootBlockDeviceArgs(
            volume_size=20,
            volume_type="gp3",
            encrypted=True,
            delete_on_termination=True,
        ),
        tags=make_tags(tag_cfg, "llm-powerhouse-bastion"),
    )

    return BastionOutputs(instance=instance, instance_id=instance.id)
