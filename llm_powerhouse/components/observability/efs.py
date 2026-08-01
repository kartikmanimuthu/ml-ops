from dataclasses import dataclass

import pulumi
import pulumi_aws as aws

from llm_powerhouse.tags import TagConfig, make_tags


@dataclass
class LangfuseEfsOutputs:
    filesystem: aws.efs.FileSystem
    filesystem_id: pulumi.Output
    clickhouse_access_point_id: pulumi.Output


def create_langfuse_efs(
    private_subnet_ids: pulumi.Output,
    efs_sg_id: pulumi.Output,
    tag_cfg: TagConfig,
) -> LangfuseEfsOutputs:
    filesystem = aws.efs.FileSystem(
        "langfuse-clickhouse-efs",
        performance_mode="generalPurpose",
        throughput_mode="elastic",
        encrypted=True,
        tags=make_tags(tag_cfg, "llm-powerhouse-langfuse-clickhouse-efs"),
    )

    private_subnet_ids.apply(
        lambda subnet_ids: [
            aws.efs.MountTarget(
                f"langfuse-efs-mount-{i}",
                file_system_id=filesystem.id,
                subnet_id=subnet_id,
                security_groups=[efs_sg_id],
            )
            for i, subnet_id in enumerate(subnet_ids)
        ]
    )

    clickhouse_ap = aws.efs.AccessPoint(
        "langfuse-clickhouse-ap",
        file_system_id=filesystem.id,
        posix_user=aws.efs.AccessPointPosixUserArgs(uid=101, gid=101),
        root_directory=aws.efs.AccessPointRootDirectoryArgs(
            path="/var/lib/clickhouse",
            creation_info=aws.efs.AccessPointRootDirectoryCreationInfoArgs(
                owner_uid=101,
                owner_gid=101,
                permissions="755",
            ),
        ),
        tags=make_tags(tag_cfg, "llm-powerhouse-langfuse-clickhouse-ap"),
    )

    return LangfuseEfsOutputs(
        filesystem=filesystem,
        filesystem_id=filesystem.id,
        clickhouse_access_point_id=clickhouse_ap.id,
    )
