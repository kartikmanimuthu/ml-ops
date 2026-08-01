from dataclasses import dataclass

import pulumi
import pulumi_aws as aws

from llm_powerhouse.tags import TagConfig, make_tags


@dataclass
class EfsOutputs:
    filesystem: aws.efs.FileSystem
    filesystem_id: pulumi.Output
    gemma_4_it_access_point_id: pulumi.Output
    custom_gemma_4_access_point_id: pulumi.Output


def create_efs(
    private_subnet_ids: pulumi.Output,
    efs_sg_id: pulumi.Output,
    performance_mode: str,
    throughput_mode: str,
    tag_cfg: TagConfig,
) -> EfsOutputs:
    filesystem = aws.efs.FileSystem(
        "llm-powerhouse-efs",
        performance_mode=performance_mode,
        throughput_mode=throughput_mode,
        encrypted=True,
        lifecycle_policies=[
            aws.efs.FileSystemLifecyclePolicyArgs(transition_to_ia="AFTER_30_DAYS"),
        ],
        tags=make_tags(tag_cfg, "llm-powerhouse-efs"),
    )

    private_subnet_ids.apply(
        lambda subnet_ids: [
            aws.efs.MountTarget(
                f"efs-mount-{i}",
                file_system_id=filesystem.id,
                subnet_id=subnet_id,
                security_groups=[efs_sg_id],
            )
            for i, subnet_id in enumerate(subnet_ids)
        ]
    )

    gemma_4_it_ap = aws.efs.AccessPoint(
        "gemma-4-it-cache-ap",
        file_system_id=filesystem.id,
        posix_user=aws.efs.AccessPointPosixUserArgs(uid=0, gid=0),
        root_directory=aws.efs.AccessPointRootDirectoryArgs(
            path="/gemma-4-it-cache",
            creation_info=aws.efs.AccessPointRootDirectoryCreationInfoArgs(
                owner_uid=0,
                owner_gid=0,
                permissions="755",
            ),
        ),
        tags=make_tags(tag_cfg, "llm-powerhouse-gemma-4-it-cache-ap"),
    )

    custom_gemma_4_ap = aws.efs.AccessPoint(
        "custom-gemma-4-cache-ap",
        file_system_id=filesystem.id,
        posix_user=aws.efs.AccessPointPosixUserArgs(uid=0, gid=0),
        root_directory=aws.efs.AccessPointRootDirectoryArgs(
            path="/custom-gemma-4-cache",
            creation_info=aws.efs.AccessPointRootDirectoryCreationInfoArgs(
                owner_uid=0,
                owner_gid=0,
                permissions="755",
            ),
        ),
        tags=make_tags(tag_cfg, "llm-powerhouse-custom-gemma-4-cache-ap"),
    )

    return EfsOutputs(
        filesystem=filesystem,
        filesystem_id=filesystem.id,
        gemma_4_it_access_point_id=gemma_4_it_ap.id,
        custom_gemma_4_access_point_id=custom_gemma_4_ap.id,
    )
