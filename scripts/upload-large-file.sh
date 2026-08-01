#!/usr/bin/env bash
#
# Multipart upload of a large model archive to S3 using only the AWS CLI.
#
# The Python equivalent (scripts/upload-model.py) is resumable and generally
# preferable; this exists for environments where boto3 and tqdm are not
# available.
#
# Usage:
#   scripts/upload-large-file.sh <file> <bucket> <key> [chunk-size]
#
# Credentials come from the standard AWS chain. Set AWS_PROFILE to use a
# named profile.

# Deliberately not `set -e`: the upload loop below inspects $? after each part
# so it can report which part failed. `set -e` would abort before that runs.
set -uo pipefail

if [ "$#" -lt 3 ]; then
  echo "Usage: $0 <file> <bucket> <key> [chunk-size, default 500M]" >&2
  exit 1
fi

FILE="$1"
BUCKET="$2"
KEY="$3"
CHUNK_SIZE="${4:-500M}"
TMP_DIR="$(mktemp -d)"

if [ ! -f "$FILE" ]; then
  echo "ERROR: file not found: $FILE" >&2
  exit 1
fi

# The chunk directory is temporary; clean it up however we exit.
trap 'rm -rf "$TMP_DIR"' EXIT

# Function to print progress bar
print_progress() {
    local current=$1
    local total=$2
    local percent=$(( current * 100 / total ))
    local bar_size=40
    local completed=$(( percent * bar_size / 100 ))
    local remaining=$(( bar_size - completed ))

    # Build the bar string [##########----------]
    local bar=$(printf "%${completed}s" | tr ' ' '#')
    local spaces=$(printf "%${remaining}s" | tr ' ' '-')

    # \r returns the cursor to the start of the line
    printf "\rProgress: [%s%s] %d%% (%d/%d parts completed)" "$bar" "$spaces" "$percent" "$current" "$total"
}

# 1. Split the file if not already done
if [ "$(ls -A $TMP_DIR)" ]; then
    echo "Using existing chunks in $TMP_DIR..."
else
    echo "Splitting file into $CHUNK_SIZE chunks..."
    split -b $CHUNK_SIZE "$FILE" "$TMP_DIR/part_"
fi

# Get total number of parts for progress calculation
TOTAL_PARTS=$(ls -1 "$TMP_DIR"/part_* | wc -l)

# 2. Initiate Multipart Upload
echo "Initiating multipart upload..."
UPLOAD_ID=$(aws s3api create-multipart-upload --bucket "$BUCKET" --key "$KEY" --query 'UploadId' --output text)

if [ -z "$UPLOAD_ID" ]; then
    echo "Failed to initiate upload. Exiting."
    exit 1
fi

echo "Upload ID: $UPLOAD_ID"
echo "Total parts to upload: $TOTAL_PARTS"
echo "--------------------------------------------------"

# 3. Upload Parts
PART_NUMBER=1
PARTS_JSON='{"Parts":[]}'

# Use a sorted list to ensure parts are uploaded in order
for PART_FILE in $(ls -v "$TMP_DIR"/part_*); do
    echo "Uploading part $PART_NUMBER..."

    # Upload and capture ETag
    ETAG=$(aws s3api upload-part \
        --bucket "$BUCKET" \
        --key "$KEY" \
        --part-number $PART_NUMBER \
        --body "$PART_FILE" \
        --upload-id "$UPLOAD_ID" \
        --query 'ETag' --output text)

    if [ $? -eq 0 ]; then
        # Append to JSON list for completion
        PARTS_JSON=$(echo $PARTS_JSON | jq ".Parts += [{\"ETag\": \"$ETAG\", \"PartNumber\": $PART_NUMBER}]")

        # Update Progress Bar
        print_progress $PART_NUMBER $TOTAL_PARTS

        ((PART_NUMBER++))
    else
        echo -e "\nError uploading $PART_FILE"
        exit 1
    fi
done

echo -e "\n--------------------------------------------------"
# 4. Save parts info and Complete
echo "$PARTS_JSON" > final_parts.json
echo "Completing multipart upload..."

aws s3api complete-multipart-upload \
    --multipart-upload file://final_parts.json \
    --bucket "$BUCKET" \
    --key "$KEY" \
    --upload-id "$UPLOAD_ID"

if [ $? -eq 0 ]; then
    echo "Upload Complete successfully!"
    # rm -rf "$TMP_DIR" final_parts.json # Uncomment to cleanup
else
    echo "Upload failed during completion phase."
fi
