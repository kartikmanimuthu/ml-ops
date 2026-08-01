from dataclasses import dataclass

import pulumi
import pulumi_aws as aws

from llm_powerhouse.tags import TagConfig, make_tags


@dataclass
class RdsOutputs:
    instance: aws.rds.Instance
    endpoint: pulumi.Output


def create_rds(
    vpc_id: pulumi.Output,
    db_subnet_ids: pulumi.Output,
    litellm_sg_id: pulumi.Output,
    db_password: pulumi.Output,
    db_instance_class: str,
    tag_cfg: TagConfig,
) -> RdsOutputs:

    subnet_group = db_subnet_ids.apply(
        lambda ids: aws.rds.SubnetGroup(
            "llm-powerhouse-db-subnet-group",
            subnet_ids=ids,
            description="llm-powerhouse RDS subnet group (isolated db subnets)",
            tags=make_tags(tag_cfg, "llm-powerhouse-db-subnet-group"),
        )
    )

    instance = aws.rds.Instance(
        "llm-powerhouse-postgres",
        identifier="llm-powerhouse-postgres",
        engine="postgres",
        engine_version="16",
        instance_class=db_instance_class,
        allocated_storage=20,
        storage_type="gp3",
        storage_encrypted=True,
        db_name="litellm",
        username="litellm",
        password=db_password,
        # apply() over a resource narrows to Never in the stubs; the runtime
        # value is the subnet group's name Output.
        db_subnet_group_name=subnet_group.apply(lambda sg: sg.name),  # type: ignore[arg-type,return-value]
        vpc_security_group_ids=[litellm_sg_id],
        multi_az=False,
        publicly_accessible=False,
        skip_final_snapshot=True,
        deletion_protection=False,
        tags=make_tags(tag_cfg, "llm-powerhouse-postgres"),
    )

    return RdsOutputs(instance=instance, endpoint=instance.endpoint)
