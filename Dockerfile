# Build the typed control-room frontend into the Python static package. Node is
# build-time tooling only and is not present in the Lambda runtime image.
FROM node:20-alpine AS frontend-builder
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./frontend/
RUN npm ci --prefix frontend
COPY frontend ./frontend
RUN npm run build --prefix frontend

# Lambda container image.
#
# One image, two entry points. The AWS base image ships the Runtime Interface
# Client, so the CMD is a handler path rather than a process to exec, and the
# Terraform stack overrides it per function: the API function points at
# api_handler, the scheduled job at job_handler. Two functions, one artifact,
# one build -- the API and the batch job can never drift apart.
#
# Nothing is copied into /var/task that is not needed at runtime, and the
# filesystem is read-only apart from /tmp, which Lambda provides.
FROM public.ecr.aws/lambda/python:3.12

# Dependencies first: this layer changes only when requirements.txt does, so an
# application-only change rebuilds in seconds rather than reinstalling psycopg
# and cryptography every time.
COPY requirements.txt ${LAMBDA_TASK_ROOT}/requirements.txt
RUN pip install --no-cache-dir \
      -r ${LAMBDA_TASK_ROOT}/requirements.txt \
      -t ${LAMBDA_TASK_ROOT}

COPY src/zatca_assurance ${LAMBDA_TASK_ROOT}/zatca_assurance
COPY --from=frontend-builder \
     /build/src/zatca_assurance/api/static \
     ${LAMBDA_TASK_ROOT}/zatca_assurance/api/static

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# Overridden by image_config.command in deploy/aws/lambda.tf. The default is the
# API so that `docker run` and the local RIE behave the way a reader expects.
CMD ["zatca_assurance.lambda_handlers.api_handler"]
