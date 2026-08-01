"""Resumable multipart upload of a large model archive to S3.

Model weights are commonly tens of gigabytes, and a failed single-shot upload
means starting over. This performs a threaded multipart upload and records the
upload id and completed parts to a state file, so an interrupted run resumes
where it stopped.

Usage:
    python scripts/upload-model.py \\
        --file ./custom-model.tar.gz \\
        --bucket my-model-weights \\
        --key models/custom-model.tar.gz \\
        [--profile my-profile] [--chunk-size-mb 50] [--threads 10]
"""

import argparse
import json
import logging
import math
import os
from concurrent.futures import ThreadPoolExecutor, as_completed

import boto3
from botocore.exceptions import ClientError
from tqdm import tqdm

# --- 1. CONFIGURATION ---
# Bound at startup from CLI arguments; see main().
FILE_PATH = ""
BUCKET_NAME = ""
OBJECT_KEY = ""
AWS_PROFILE = None
STATE_FILE = "upload_state.json"

# 50MB balances memory use against per-part network overhead.
CHUNK_SIZE_MB = 50
CHUNK_BYTES = CHUNK_SIZE_MB * 1024 * 1024
MAX_THREADS = 10

# --- 2. LOGGING SETUP ---
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s", datefmt="%H:%M:%S"
)
logger = logging.getLogger(__name__)


# --- 3. STATE MANAGEMENT ---
def load_state():
    """Loads the upload state from a local JSON file if it exists."""
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE) as f:
                return json.load(f)
        except Exception as e:
            logger.warning(f"Could not read state file: {e}")
    return None


def save_state(upload_id):
    """Saves the active Upload ID to a local JSON file."""
    state = {
        "file_path": FILE_PATH,
        "bucket": BUCKET_NAME,
        "key": OBJECT_KEY,
        "upload_id": upload_id,
    }
    with open(STATE_FILE, "w") as f:
        json.dump(state, f)


def clear_state():
    """Removes the state file upon successful completion."""
    if os.path.exists(STATE_FILE):
        os.remove(STATE_FILE)


# --- 4. S3 UPLOAD LOGIC ---
def get_uploaded_parts(s3_client, upload_id):
    """Fetches already uploaded parts from S3 to avoid re-uploading."""
    uploaded_parts = {}
    try:
        paginator = s3_client.get_paginator("list_parts")
        for page in paginator.paginate(Bucket=BUCKET_NAME, Key=OBJECT_KEY, UploadId=upload_id):
            if "Parts" in page:
                for part in page["Parts"]:
                    uploaded_parts[part["PartNumber"]] = part["ETag"]
        return uploaded_parts
    except ClientError as e:
        error_code = e.response["Error"]["Code"]
        if error_code == "NoSuchUpload":
            logger.warning("Upload ID no longer exists on S3. Starting fresh.")
            return None
        raise e


def upload_part(s3_client, upload_id, part_number, offset, size):
    """Reads a specific chunk from the file and uploads it."""
    with open(FILE_PATH, "rb") as f:
        f.seek(offset)
        data = f.read(size)

    response = s3_client.upload_part(
        Bucket=BUCKET_NAME, Key=OBJECT_KEY, PartNumber=part_number, UploadId=upload_id, Body=data
    )
    return {"PartNumber": part_number, "ETag": response["ETag"]}, size


def main():
    if not os.path.exists(FILE_PATH):
        logger.error(f"File not found: {FILE_PATH}")
        return

    file_size = os.path.getsize(FILE_PATH)
    total_parts = math.ceil(file_size / CHUNK_BYTES)

    logger.info(f"Authenticating with AWS profile: {AWS_PROFILE}")
    session = boto3.Session(profile_name=AWS_PROFILE)
    s3_client = session.client("s3")

    upload_id = None
    uploaded_parts = {}

    # 1. Check for existing state to resume
    state = load_state()
    if state and state.get("file_path") == FILE_PATH and state.get("bucket") == BUCKET_NAME:
        logger.info(
            f"Found existing state file. Attempting to resume upload ID: {state['upload_id']}"
        )
        uploaded_parts_check = get_uploaded_parts(s3_client, state["upload_id"])

        if uploaded_parts_check is not None:
            upload_id = state["upload_id"]
            uploaded_parts = uploaded_parts_check
            logger.info(f"Successfully recovered {len(uploaded_parts)} completed parts from S3.")
        else:
            clear_state()  # Stale Upload ID

    # 2. Start a new upload if no valid state exists
    if not upload_id:
        logger.info("Initiating a new multipart upload...")
        response = s3_client.create_multipart_upload(Bucket=BUCKET_NAME, Key=OBJECT_KEY)
        upload_id = response["UploadId"]
        save_state(upload_id)
        logger.info(f"New Upload ID created: {upload_id}")

    # 3. Identify missing parts
    parts_to_upload = []
    for part_number in range(1, total_parts + 1):
        if part_number not in uploaded_parts:
            offset = (part_number - 1) * CHUNK_BYTES
            size = min(CHUNK_BYTES, file_size - offset)
            parts_to_upload.append((part_number, offset, size))

    if not parts_to_upload:
        logger.info("All parts are already uploaded. Proceeding to assembly.")
    else:
        logger.info(f"{len(parts_to_upload)} parts remaining to be uploaded.")

    # 4. Upload missing parts with ThreadPool + Progress Bar
    # Calculate bytes already uploaded for accurate progress tracking
    initial_bytes = sum(
        min(CHUNK_BYTES, file_size - ((p - 1) * CHUNK_BYTES)) for p in uploaded_parts
    )

    with (
        tqdm(
            total=file_size, initial=initial_bytes, unit="B", unit_scale=True, desc="Uploading"
        ) as pbar,
        ThreadPoolExecutor(max_workers=MAX_THREADS) as executor,
    ):
        # Submit tasks
        future_to_part = {
            executor.submit(upload_part, s3_client, upload_id, part_num, offset, size): part_num
            for part_num, offset, size in parts_to_upload
        }

        # Process completed tasks
        for future in as_completed(future_to_part):
            try:
                part_info, uploaded_size = future.result()
                uploaded_parts[part_info["PartNumber"]] = part_info["ETag"]
                pbar.update(uploaded_size)
            except Exception as e:
                logger.error(f"Part upload failed: {e}")
                logger.error(
                    "Upload process interrupted. State has been saved. Rerun the script to resume."
                )
                return  # Exit gracefully, state is saved

    # 5. Complete Multipart Upload
    logger.info("All parts uploaded! Sending completion request to S3 to assemble the file...")

    # S3 requires the parts list to be sorted by PartNumber
    sorted_parts = [
        {"PartNumber": k, "ETag": uploaded_parts[k]} for k in sorted(uploaded_parts.keys())
    ]

    try:
        s3_client.complete_multipart_upload(
            Bucket=BUCKET_NAME,
            Key=OBJECT_KEY,
            UploadId=upload_id,
            MultipartUpload={"Parts": sorted_parts},
        )
        logger.info("File successfully assembled on S3!")
        clear_state()  # Cleanup state file

    except Exception as e:
        logger.error(f"Failed to complete multipart upload: {e}")


def _parse_args():
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--file", required=True, help="Local archive to upload")
    parser.add_argument("--bucket", required=True, help="Destination S3 bucket")
    parser.add_argument("--key", required=True, help="Destination S3 key")
    parser.add_argument(
        "--profile",
        default="",
        help="AWS profile; falls back to AWS_PROFILE, then the default chain",
    )
    parser.add_argument("--chunk-size-mb", type=int, default=CHUNK_SIZE_MB)
    parser.add_argument("--threads", type=int, default=MAX_THREADS)
    parser.add_argument(
        "--state-file",
        default=STATE_FILE,
        help="Where to record the upload id so an interrupted run can resume",
    )
    return parser.parse_args()


if __name__ == "__main__":
    _args = _parse_args()
    FILE_PATH = _args.file
    BUCKET_NAME = _args.bucket
    OBJECT_KEY = _args.key
    AWS_PROFILE = _args.profile or os.environ.get("AWS_PROFILE")
    CHUNK_SIZE_MB = _args.chunk_size_mb
    CHUNK_BYTES = CHUNK_SIZE_MB * 1024 * 1024
    MAX_THREADS = _args.threads
    STATE_FILE = _args.state_file
    main()
