#!/usr/bin/env bash
#
# Create an S3 bucket to hold Pulumi state, with versioning, encryption and
# public access blocked.
#
# Usage:
#   scripts/bootstrap-state.sh [bucket-name]
#
# With no argument the bucket is named llm-powerhouse-pulumi-state-<account-id>.
# Bucket names are globally unique across all of AWS, so pass your own name if
# that one is taken.
#
# Credentials come from the standard AWS chain; set AWS_PROFILE to use a named
# profile and AWS_DEFAULT_REGION to choose the region.

set -euo pipefail

REGION="${AWS_DEFAULT_REGION:-us-east-1}"
ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
BUCKET="${1:-llm-powerhouse-pulumi-state-${ACCOUNT_ID}}"

echo "Creating Pulumi state bucket: $BUCKET (region: $REGION)"

# us-east-1 rejects a LocationConstraint; every other region requires one.
if [ "$REGION" = "us-east-1" ]; then
  aws s3api create-bucket --bucket "$BUCKET" --region "$REGION" \
    2>/dev/null || echo "Bucket already exists, continuing..."
else
  aws s3api create-bucket --bucket "$BUCKET" --region "$REGION" \
    --create-bucket-configuration "LocationConstraint=$REGION" \
    2>/dev/null || echo "Bucket already exists, continuing..."
fi

aws s3api put-bucket-versioning \
  --bucket "$BUCKET" \
  --versioning-configuration Status=Enabled

aws s3api put-bucket-encryption \
  --bucket "$BUCKET" \
  --server-side-encryption-configuration \
    '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'

aws s3api put-public-access-block \
  --bucket "$BUCKET" \
  --public-access-block-configuration \
    "BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true"

echo ""
echo "Done. Now run:"
echo "  pulumi login s3://$BUCKET"
echo "  pulumi stack init dev"
echo ""
echo "State lives in this bucket, not in Pulumi's hosted service. Keep the"
echo "bucket — losing it means losing the record of what is deployed."
