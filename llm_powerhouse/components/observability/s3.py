from dataclasses import dataclass

import pulumi
import pulumi_aws as aws

from llm_powerhouse.tags import TagConfig, make_tags


@dataclass
class LangfuseS3Outputs:
    blob_bucket: aws.s3.BucketV2
    blob_bucket_name: pulumi.Output
    event_bucket: aws.s3.BucketV2
    event_bucket_name: pulumi.Output


def create_langfuse_s3(
    account_id: str,
    region: str,
    tag_cfg: TagConfig,
) -> LangfuseS3Outputs:

    def _bucket(resource_name: str, bucket_name: str, tag_name: str) -> aws.s3.BucketV2:
        bucket = aws.s3.BucketV2(
            resource_name,
            bucket=bucket_name,
            force_destroy=True,
            tags=make_tags(tag_cfg, tag_name),
        )
        aws.s3.BucketServerSideEncryptionConfigurationV2(
            f"{resource_name}-sse",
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
            f"{resource_name}-public-access-block",
            bucket=bucket.id,
            block_public_acls=True,
            block_public_policy=True,
            ignore_public_acls=True,
            restrict_public_buckets=True,
        )
        return bucket

    blob_bucket = _bucket(
        "langfuse-blob-bucket",
        f"llm-powerhouse-langfuse-blob-{region}-{account_id}",
        "llm-powerhouse-langfuse-blob",
    )

    event_bucket = _bucket(
        "langfuse-event-bucket",
        f"llm-powerhouse-langfuse-event-{region}-{account_id}",
        "llm-powerhouse-langfuse-event",
    )

    return LangfuseS3Outputs(
        blob_bucket=blob_bucket,
        blob_bucket_name=blob_bucket.bucket,
        event_bucket=event_bucket,
        event_bucket_name=event_bucket.bucket,
    )
