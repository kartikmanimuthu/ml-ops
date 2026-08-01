#!/usr/bin/env bash
#
# Fails when an account-specific identifier reappears in the repository.
#
# This repository was extracted from a private deployment. These strings were
# scrubbed once; this hook is what stops them coming back.
#
# Only git-tracked files are scanned. Local, gitignored state (a developer's
# .claude/ or .venv/) is not this check's business, and scanning it produces
# failures nobody can act on.

set -uo pipefail

PATTERN='970547372609'
PATTERN+='|STX-CLOUD-PLATFORM'
PATTERN+='|STX-APPLICATION-PLATFORM-NON-PROD'
PATTERN+='|PLATFORM-ADMIN'
PATTERN+='|stoxkart'
PATTERN+='|HeadwearWreckerCapitolPassenger'
PATTERN+='|nucleus-pulumi-state'
PATTERN+='|chatbot-pulumi-state'
PATTERN+='|/Users/[a-z]'
PATTERN+='|/home/[a-z]'

SELF="tools/$(basename "$0")"

# -I skips binaries; -z/-Z pairing keeps paths with spaces intact.
if git ls-files -z \
     | grep -zZv "^${SELF}$" \
     | xargs -0 grep -In -E "$PATTERN" -- ; then
  echo
  echo "ERROR: account-specific identifiers found above. These must not be committed."
  echo "If a match is a false positive, narrow the pattern in ${SELF} rather than deleting it."
  exit 1
fi

echo "OK: no forbidden identifiers in tracked files"
