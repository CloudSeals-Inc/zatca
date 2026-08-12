#!/usr/bin/env bash
# Build the container image and push it to the ECR repository created by this
# stack. Run from deploy/aws after a successful terraform apply.
#
#   ./build_and_push.sh [tag]
set -euo pipefail

TAG="${1:-latest}"
REPO="$(terraform output -raw ecr_repository_url)"
REGION="$(terraform output -raw region)"
PLATFORM="$(terraform output -raw docker_platform)"
REGISTRY="${REPO%%/*}"

echo "==> repository ${REPO}"
echo "==> tag        ${TAG}"
echo "==> platform   ${PLATFORM}"

aws ecr get-login-password --region "${REGION}" \
  | docker login --username AWS --password-stdin "${REGISTRY}"

# --provenance=false keeps the manifest a plain image rather than an index,
# which Fargate handles without surprises.
docker buildx build \
  --platform "${PLATFORM}" \
  --provenance=false \
  -t "${REPO}:${TAG}" \
  -f ../../Dockerfile \
  ../.. \
  --push

echo "==> pushed ${REPO}:${TAG}"
echo
echo "Next:"
echo "  terraform apply -var container_image=${REPO}:${TAG}"
