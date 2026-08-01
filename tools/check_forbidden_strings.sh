#!/usr/bin/env bash
#
# Fails when deployment-specific identifiers appear in tracked files.
#
# This repository is a reference stack: every account-specific value belongs in
# Pulumi config or a CLI argument, never in the source. This check enforces that
# for the categories that actually leak — AWS account ids, real deployed
# hostnames, developer home paths, and hardcoded credential profiles.
#
# It deliberately matches CLASSES of identifier rather than a list of specific
# strings. A denylist of real values would have to contain those values, which
# means publishing the very thing it exists to remove.
#
# Only git-tracked files are scanned. A developer's gitignored local state is
# not this check's business, and flagging it produces failures nobody can act on.

set -uo pipefail

# AWS-owned public registries. These are account ids, but they are AWS's own and
# are meant to appear in source.
ALLOWED_ACCOUNTS='763104351884'   # Deep Learning Containers

PATTERNS=(
  # AWS account id: 12 consecutive digits.
  '\b[0-9]{12}\b'
  # A real deployed load balancer, i.e. someone pasted their own endpoint.
  '[a-z0-9-]+\.[a-z0-9-]+\.elb\.amazonaws\.com'
  # Developer home directories.
  '/Users/[a-z]'
  '/home/[a-z]'
  # A credential profile baked into a command instead of taken from config.
  # Narrowed to values carrying two or more capitals, which is what real SSO
  # profile names tend to look like (ACME-PROD, EXAMPLE-ADMIN). Without that, this
  # fires on the `--profile my-profile` placeholders in our own --help text,
  # and a check that flags its own documentation gets switched off.
  '--profile[= ][A-Za-z0-9_-]*[A-Z]{2,}[A-Za-z0-9_-]*'
)

SELF="tools/$(basename "$0")"
STATUS=0

for pattern in "${PATTERNS[@]}"; do
  hits=$(
    git ls-files -z \
      | grep -zZv "^${SELF}$" \
      | xargs -0 grep -InE -e "$pattern" -- 2>/dev/null \
      | grep -vE "$ALLOWED_ACCOUNTS"
  )
  if [ -n "$hits" ]; then
    echo "$hits"
    STATUS=1
  fi
done

if [ "$STATUS" -ne 0 ]; then
  echo
  echo "ERROR: deployment-specific identifiers found above."
  echo "Move the value into Pulumi config or a CLI argument. If a match is a"
  echo "genuine false positive, narrow the pattern in ${SELF}."
  exit 1
fi

echo "OK: no deployment-specific identifiers in tracked files"
