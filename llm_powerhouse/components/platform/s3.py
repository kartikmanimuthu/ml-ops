from dataclasses import dataclass

import pulumi
import pulumi_aws as aws

from llm_powerhouse.tags import TagConfig, make_tags


@dataclass
class S3Outputs:
    bucket: aws.s3.BucketV2
    bucket_name: pulumi.Output


def create_model_bucket(account_id: str, tag_cfg: TagConfig) -> S3Outputs:
    bucket_name = f"llm-powerhouse-models-{account_id}"

    bucket = aws.s3.BucketV2(
        "model-weights-bucket",
        bucket=bucket_name,
        tags=make_tags(tag_cfg, "llm-powerhouse-models"),
    )

    aws.s3.BucketServerSideEncryptionConfigurationV2(
        "model-bucket-sse",
        bucket=bucket.id,
        rules=[
            aws.s3.BucketServerSideEncryptionConfigurationV2RuleArgs(
                apply_server_side_encryption_by_default=aws.s3.BucketServerSideEncryptionConfigurationV2RuleApplyServerSideEncryptionByDefaultArgs(
                    sse_algorithm="AES256",
                ),
            )
        ],
    )

    aws.s3.BucketPublicAccessBlock(
        "model-bucket-public-access-block",
        bucket=bucket.id,
        block_public_acls=True,
        block_public_policy=True,
        ignore_public_acls=True,
        restrict_public_buckets=True,
    )

    return S3Outputs(bucket=bucket, bucket_name=bucket.bucket)
