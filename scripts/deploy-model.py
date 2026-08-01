"""Deploy custom model weights to a SageMaker real-time endpoint.

This is an ALTERNATIVE to the ECS stack in this repository, not part of it. Use
it when you want a managed endpoint instead of running vLLM on your own ECS
cluster. Nothing in the Pulumi program depends on this script.

Every account-specific value is a required argument or environment variable.

Usage:
    python scripts/deploy-model.py \\
        --execution-role arn:aws:iam::<account-id>:role/<sagemaker-role> \\
        --bucket my-model-weights \\
        --key models/custom-model.tar.gz \\
        --local-tar ./custom-model.tar.gz \\
        [--region us-east-1] [--profile my-profile] \\
        [--upload-only | --skip-upload | --delete]
"""

import argparse
import contextlib
import json
import os

import boto3

# ── Defaults ──────────────────────────────────────────────────────────────────
# ml.g5.2xlarge is 1x A10G 24GB, which fits a merged 4B model comfortably.
DEFAULT_INSTANCE_TYPE = "ml.g5.2xlarge"
DEFAULT_MODEL_NAME = "custom-model"
DEFAULT_REGION = "us-east-1"

# Populated by _configure() from CLI arguments before anything else runs.
PROFILE: str | None = None
REGION = DEFAULT_REGION
EXECUTION_ROLE = ""
S3_BUCKET = ""
S3_KEY = ""
LOCAL_MODEL_TAR = ""
MODEL_NAME = DEFAULT_MODEL_NAME
ENDPOINT_CONFIG = ""
ENDPOINT_NAME = ""
INSTANCE_TYPE = DEFAULT_INSTANCE_TYPE


def _configure(args) -> None:
    """Bind CLI arguments to the module-level configuration."""
    global PROFILE, REGION, EXECUTION_ROLE, S3_BUCKET, S3_KEY, LOCAL_MODEL_TAR
    global MODEL_NAME, ENDPOINT_CONFIG, ENDPOINT_NAME, INSTANCE_TYPE

    PROFILE = args.profile or os.environ.get("AWS_PROFILE")
    REGION = args.region
    EXECUTION_ROLE = args.execution_role
    S3_BUCKET = args.bucket
    S3_KEY = args.key
    LOCAL_MODEL_TAR = args.local_tar
    MODEL_NAME = args.model_name
    ENDPOINT_CONFIG = args.endpoint_config or f"{args.model_name}-config"
    ENDPOINT_NAME = args.endpoint_name or f"{args.model_name}-endpoint"
    INSTANCE_TYPE = args.instance_type


# AWS LMI (Large Model Inference) container with vLLM backend — supports Gemma 4
# TGI 2.2.0 does NOT support model_type=gemma4; LMI vLLM does.
LMI_IMAGE = "763104351884.dkr.ecr.us-east-1.amazonaws.com/djl-inference:0.36.0-lmi24.0.0-cu129-v1.1"

LMI_ENV = {
    "HF_MODEL_ID": "/opt/ml/model",
    "OPTION_ROLLING_BATCH": "vllm",
    "OPTION_TENSOR_PARALLEL_DEGREE": "1",
    "OPTION_MAX_MODEL_LEN": "8192",
    "OPTION_DTYPE": "bf16",
    "OPTION_TRUST_REMOTE_CODE": "true",
    "HF_HUB_OFFLINE": "1",  # block HF Hub model downloads (use local weights)
    # TRANSFORMERS_OFFLINE intentionally omitted — model.py needs pip to upgrade transformers
}


def get_session():
    # profile_name=None falls back to the default credential chain, which is
    # what you want in CI or on an instance role.
    return boto3.Session(profile_name=PROFILE, region_name=REGION)


def upload_model(s3):
    print(f"\n[1/4] Uploading model to s3://{S3_BUCKET}/{S3_KEY}")
    print(f"      Source : {LOCAL_MODEL_TAR}")
    print("      This may take several minutes (~12 GB)...")

    s3.upload_file(
        LOCAL_MODEL_TAR,
        S3_BUCKET,
        S3_KEY,
        Callback=ProgressCallback(LOCAL_MODEL_TAR),
        ExtraArgs={"ContentType": "application/x-tar"},
    )
    print("\n      Upload complete.")
    return f"s3://{S3_BUCKET}/{S3_KEY}"


def create_model(sm, model_data_url):
    print(f"\n[2/4] Creating SageMaker model: {MODEL_NAME}")
    with contextlib.suppress(sm.exceptions.ClientError):
        sm.delete_model(ModelName=MODEL_NAME)
        print(f"      Deleted existing model {MODEL_NAME}")

    resp = sm.create_model(
        ModelName=MODEL_NAME,
        ExecutionRoleArn=EXECUTION_ROLE,
        PrimaryContainer={
            "Image": LMI_IMAGE,
            "ModelDataUrl": model_data_url,
            "Environment": LMI_ENV,
        },
    )
    print(f"      Model ARN: {resp['ModelArn']}")
    return resp["ModelArn"]


def create_endpoint_config(sm):
    print(f"\n[3/4] Creating endpoint config: {ENDPOINT_CONFIG}")
    with contextlib.suppress(sm.exceptions.ClientError):
        sm.delete_endpoint_config(EndpointConfigName=ENDPOINT_CONFIG)
        print(f"      Deleted existing config {ENDPOINT_CONFIG}")

    resp = sm.create_endpoint_config(
        EndpointConfigName=ENDPOINT_CONFIG,
        ProductionVariants=[
            {
                "VariantName": "AllTraffic",
                "ModelName": MODEL_NAME,
                "InstanceType": INSTANCE_TYPE,
                "InitialInstanceCount": 1,
                "InitialVariantWeight": 1.0,
                "ContainerStartupHealthCheckTimeoutInSeconds": 600,
            }
        ],
    )
    print(f"      Config ARN: {resp['EndpointConfigArn']}")


def create_endpoint(sm):
    print(f"\n[4/4] Creating endpoint: {ENDPOINT_NAME}")

    existing = None
    with contextlib.suppress(sm.exceptions.ClientError):
        existing = sm.describe_endpoint(EndpointName=ENDPOINT_NAME)

    if existing:
        status = existing["EndpointStatus"]
        if status == "Failed":
            print("      Endpoint in Failed state — deleting and recreating...")
            sm.delete_endpoint(EndpointName=ENDPOINT_NAME)
            waiter = sm.get_waiter("endpoint_deleted")
            waiter.wait(EndpointName=ENDPOINT_NAME, WaiterConfig={"Delay": 15, "MaxAttempts": 40})
            sm.create_endpoint(EndpointName=ENDPOINT_NAME, EndpointConfigName=ENDPOINT_CONFIG)
        else:
            print(f"      Endpoint exists (status: {status}). Updating...")
            sm.update_endpoint(EndpointName=ENDPOINT_NAME, EndpointConfigName=ENDPOINT_CONFIG)
    else:
        sm.create_endpoint(
            EndpointName=ENDPOINT_NAME,
            EndpointConfigName=ENDPOINT_CONFIG,
        )

    print("      Waiting for endpoint to be InService (can take 10-15 min)...")
    waiter = sm.get_waiter("endpoint_in_service")
    waiter.wait(
        EndpointName=ENDPOINT_NAME,
        WaiterConfig={"Delay": 30, "MaxAttempts": 40},
    )

    info = sm.describe_endpoint(EndpointName=ENDPOINT_NAME)
    print("\n  Endpoint is InService!")
    print(f"  Name   : {info['EndpointName']}")
    print(f"  ARN    : {info['EndpointArn']}")
    print(f"  Status : {info['EndpointStatus']}")
    return info["EndpointArn"]


def delete_all(sm):
    print("Deleting endpoint, config, and model...")
    for fn, kwargs in [
        (sm.delete_endpoint, {"EndpointName": ENDPOINT_NAME}),
        (sm.delete_endpoint_config, {"EndpointConfigName": ENDPOINT_CONFIG}),
        (sm.delete_model, {"ModelName": MODEL_NAME}),
    ]:
        try:
            fn(**kwargs)
            print(f"  Deleted: {list(kwargs.values())[0]}")
        except Exception as e:
            print(f"  Skip ({e})")


def test_endpoint(sm_runtime):
    print("\nTesting endpoint with a sample prompt...")
    payload = {
        "prompt": "Explain what a load balancer does, in two sentences.",
        "max_new_tokens": 256,
        "temperature": 0.7,
    }
    resp = sm_runtime.invoke_endpoint(
        EndpointName=ENDPOINT_NAME,
        ContentType="application/json",
        Body=json.dumps(payload),
    )
    result = json.loads(resp["Body"].read())
    print(f"  Response: {json.dumps(result, indent=2)}")


class ProgressCallback:
    def __init__(self, filepath):
        self._size = os.path.getsize(filepath)
        self._seen = 0
        self._last_pct = -1

    def __call__(self, bytes_amount):
        self._seen += bytes_amount
        pct = int(self._seen / self._size * 100)
        if pct != self._last_pct and pct % 5 == 0:
            bar = "#" * (pct // 5) + "-" * (20 - pct // 5)
            print(
                f"\r      [{bar}] {pct}%  ({self._seen / 1e9:.1f}/{self._size / 1e9:.1f} GB)",
                end="",
                flush=True,
            )
            self._last_pct = pct


def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--execution-role", required=True, help="SageMaker execution role ARN")
    parser.add_argument("--bucket", required=True, help="S3 bucket holding the model archive")
    parser.add_argument(
        "--key", required=True, help="S3 key for the model archive, e.g. models/custom-model.tar.gz"
    )
    parser.add_argument(
        "--local-tar", default="", help="Local .tar.gz to upload; required unless --skip-upload"
    )
    parser.add_argument("--region", default=DEFAULT_REGION)
    parser.add_argument(
        "--profile",
        default="",
        help="AWS profile; falls back to AWS_PROFILE, then the default chain",
    )
    parser.add_argument("--model-name", default=DEFAULT_MODEL_NAME)
    parser.add_argument("--endpoint-config", default="", help="Defaults to <model-name>-config")
    parser.add_argument("--endpoint-name", default="", help="Defaults to <model-name>-endpoint")
    parser.add_argument("--instance-type", default=DEFAULT_INSTANCE_TYPE)
    parser.add_argument("--upload-only", action="store_true", help="Only upload model to S3")
    parser.add_argument(
        "--skip-upload", action="store_true", help="Skip S3 upload (model already there)"
    )
    parser.add_argument("--delete", action="store_true", help="Delete endpoint, config, and model")
    parser.add_argument("--test", action="store_true", help="Test the deployed endpoint")
    args = parser.parse_args()

    if not args.skip_upload and not args.delete and not args.test and not args.local_tar:
        parser.error("--local-tar is required unless --skip-upload, --delete or --test is given")

    _configure(args)

    session = get_session()
    s3 = session.client("s3")
    sm = session.client("sagemaker")
    sm_runtime = session.client("sagemaker-runtime")

    if args.delete:
        delete_all(sm)
        return

    if args.test:
        test_endpoint(sm_runtime)
        return

    model_data_url = f"s3://{S3_BUCKET}/{S3_KEY}"

    if not args.skip_upload:
        # Check if already uploaded
        try:
            s3.head_object(Bucket=S3_BUCKET, Key=S3_KEY)
            print(f"Model already in S3 at s3://{S3_BUCKET}/{S3_KEY} — skipping upload.")
            print(
                "  (Use --skip-upload to suppress this check, or delete the S3 object to re-upload)"
            )
        except s3.exceptions.ClientError:
            upload_model(s3)
    else:
        print(f"Skipping upload. Using s3://{S3_BUCKET}/{S3_KEY}")

    if args.upload_only:
        print("Upload-only mode. Done.")
        return

    create_model(sm, model_data_url)
    create_endpoint_config(sm)
    create_endpoint(sm)

    print("\nDeployment complete.")
    print(f"Endpoint : {ENDPOINT_NAME}")
    print("Test with: python scripts/deploy-model.py --test ...")


if __name__ == "__main__":
    main()
