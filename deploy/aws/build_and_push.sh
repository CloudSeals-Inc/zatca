#!/usr/bin/env bash
# Build the Lambda container image, push it to the ECR repository created by this
# stack, and — if the functions already exist — roll them onto the new image.
#
#   ./build_and_push.sh [tag]
#
# Run from deploy/aws after a successful terraform apply.
set -euo pipefail

TAG="${1:-$(date +%Y-%m-%d-%H%M)}"
REPO="$(terraform output -raw ecr_repository_url)"
REGION="$(terraform output -raw region)"
PLATFORM="$(terraform output -raw docker_platform)"
REGISTRY="${REPO%%/*}"

echo "==> repository ${REPO}"
echo "==> tag        ${TAG}"
echo "==> platform   ${PLATFORM}"

aws ecr get-login-password --region "${REGION}" \
  | docker login --username AWS --password-stdin "${REGISTRY}"

# --provenance=false keeps the manifest a plain image rather than an index.
# Lambda rejects an OCI image index outright, with an error that does not say so.
docker buildx build \
  --platform "${PLATFORM}" \
  --provenance=false \
  -t "${REPO}:${TAG}" \
  -f ../../Dockerfile \
  ../.. \
  --push

echo "==> pushed ${REPO}:${TAG}"

# Terraform owns image_uri, so the tag must be recorded there or the next apply
# will roll the functions back to whatever container_image still says.
echo
echo "Next:"
echo "  terraform apply -var container_image=${REPO}:${TAG}"
echo
echo "Then, once it reports the URL:"
echo "  terraform output -raw public_url"
