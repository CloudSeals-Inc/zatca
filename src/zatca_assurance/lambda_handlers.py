"""Lambda entry points.

Two handlers over one image:

    api_handler  — the FastAPI application, served through a Function URL. Mangum
                   translates the Function URL's payload-format-2.0 event into an
                   ASGI scope, so the application itself is unchanged and still
                   runs under uvicorn locally.

    job_handler  — the daily reconciliation, invoked by EventBridge Scheduler. It
                   wraps the existing CLI rather than reimplementing it: the
                   scheduled run and a hand-run backfill therefore execute the
                   same code path, and the CLI's exit codes stay the single
                   definition of what a failed reconciliation means.

The job handler distinguishes the two non-zero exit codes, because they mean
opposite things. Exit 1 is a reconciliation that ran correctly and found
exceptions -- that is the product working, and retrying it would only find the
same exceptions again. Exit 2 is a reconciliation that could not run, and that
one raises: a Lambda that returns successfully after a failed run is invisible,
Scheduler will not retry it, the dead letter queue stays empty, and the alarm
never fires. A reconciliation that silently did not run is worse than one that
failed loudly.
"""
from __future__ import annotations

import logging
import os

from mangum import Mangum

from .api.main import app
from .jobs.cli import EXIT_CLEAN, EXIT_EXCEPTIONS, EXIT_FAILED, main as run_cli

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
log = logging.getLogger("zatca.lambda")

# lifespan="off": FastAPI startup/shutdown events would run on every cold start
# and there is nothing here that needs them. Connections are opened per request
# by the adapter that needs one.
api_handler = Mangum(app, lifespan="off")


class ReconciliationFailed(RuntimeError):
    """Raised so the invocation is recorded as an error, not a success."""


def job_handler(event, context):
    """Scheduled reconciliation.

    The event shapes the period, so the same function serves the daily schedule
    and an ad-hoc backfill without a second deployment:

        {"period": "yesterday"}
        {"period": "last-month"}
        {"start": "2026-07-01", "end": "2026-07-31"}
        {"properties": "RUH01,JED02"}
    """
    event = event or {}
    argv: list[str] = []

    if event.get("start"):
        argv += ["--start", str(event["start"])]
        if event.get("end"):
            argv += ["--end", str(event["end"])]
    else:
        argv += ["--period", str(event.get("period", "month-to-date"))]

    if event.get("properties"):
        argv += ["--properties", str(event["properties"])]

    request_id = getattr(context, "aws_request_id", "local")
    log.info("reconciliation starting request_id=%s argv=%s", request_id, argv)

    exit_code = run_cli(argv)

    if exit_code == EXIT_FAILED:
        # The run did not complete. Raise so the invocation is recorded as an
        # error, Scheduler retries, and a persistent failure lands in the DLQ.
        raise ReconciliationFailed(
            f"reconciliation could not run (exit {exit_code}, "
            f"request_id={request_id}) -- see the log group for the cause"
        )

    status = {EXIT_CLEAN: "clean", EXIT_EXCEPTIONS: "exceptions"}[exit_code]
    log.info("reconciliation complete request_id=%s status=%s", request_id, status)

    # Exceptions found is a successful invocation with a finding, not a failure.
    # Retrying it would re-run the same period and produce the same result.
    return {"status": status, "exitCode": exit_code, "requestId": request_id, "argv": argv}
