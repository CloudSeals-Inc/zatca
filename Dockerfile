# Multi-stage: build wheels, then a minimal non-root runtime.
FROM python:3.12-slim AS builder
WORKDIR /build
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

FROM python:3.12-slim
RUN groupadd -r app && useradd -r -g app -u 10001 app
COPY --from=builder /install /usr/local
WORKDIR /app
COPY src/ ./src/
ENV PYTHONPATH=/app/src \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
USER app
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
  CMD python -c "import urllib.request;urllib.request.urlopen('http://localhost:8080/healthz')"
CMD exec uvicorn zatca_assurance.api.main:app --host 0.0.0.0 --port ${PORT:-8080} --workers 2
