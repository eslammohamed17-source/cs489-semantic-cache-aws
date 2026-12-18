#!/usr/bin/env bash
# Deletes everything: the stack, then the (retained, versioned) S3 bucket with all object versions.
#   ./infra/aws/teardown.sh --yes-delete-everything
source "$(dirname "$0")/common.sh"
[ "${1:-}" = "--yes-delete-everything" ] || { echo "refusing: pass --yes-delete-everything"; exit 1; }
B="$(bucket || true)"
aws cloudformation delete-stack --stack-name "$STACK"
aws cloudformation wait stack-delete-complete --stack-name "$STACK"
if [ -n "$B" ] && [ "$B" != "None" ]; then
  python3 - "$B" <<'EOF'
import sys, boto3
b = boto3.resource("s3").Bucket(sys.argv[1])
b.object_versions.delete()
b.delete()
print("deleted bucket", sys.argv[1])
EOF
fi
echo "stack $STACK and its data deleted"
