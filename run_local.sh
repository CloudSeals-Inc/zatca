#!/usr/bin/env bash
# Run the assurance service locally against the synthetic extracts in ./data.
#
#   ./run_local.sh [port]
#
# Nothing here touches AWS. There is no bucket, so evidence is not persisted, and
# the signer is the local development one — which is why ENVIRONMENT is dev: the
# code refuses to run in prod without KMS, and it is right to.
set -euo pipefail

PORT="${1:-8080}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

# The Lambda base image is python:3.12, and this pins to it rather than warning
# about a mismatch. That is not fussiness: pydantic-core ships no wheel past
# cp313, so a 3.14 interpreter sends pip to build it from source through Rust,
# where PyO3 0.22 refuses anything newer than 3.13. The failure arrives four
# minutes into a cargo build with a message about `pyo3-ffi`, which is a long way
# from "your interpreter is too new". Better to say so in one line, here.
WANT="3.12"
PY=""
for cand in "python${WANT}" python3.13 python3.11 python3; do
  command -v "$cand" >/dev/null 2>&1 || continue
  ver="$("$cand" -c 'import sys; print("%d%02d" % sys.version_info[:2])')"
  # 3.11 <= version <= 3.13. Anything newer has no wheels for this dependency set.
  if [ "$ver" -ge 311 ] && [ "$ver" -le 313 ]; then PY="$(command -v "$cand")"; break; fi
done

if [ -z "$PY" ]; then
  have="$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null || echo none)"
  cat >&2 <<MSG
No usable Python found. Need ${WANT} (the deployed runtime); 3.11 or 3.13 also work.
Found: python3 = ${have}

3.14 cannot be used: pydantic-core has no wheel for it, and building from source
fails because PyO3 0.22 supports up to 3.13.

    brew install python@${WANT}
    rm -rf .venv
    ./run_local.sh
MSG
  exit 1
fi

PYVER="$("$PY" -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
if [ "$PYVER" != "$WANT" ]; then
  echo "==> Python ${PYVER} (deployed runtime is ${WANT}; close enough to run, not to trust a release)"
fi

# A venv built by a different interpreter cannot be reused — its site-packages
# path carries the version. Rebuild rather than fail confusingly.
if [ -d .venv ]; then
  HAVE="$(./.venv/bin/python -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null || echo none)"
  if [ "$HAVE" != "$PYVER" ]; then
    echo "==> .venv was built with Python ${HAVE}, rebuilding for ${PYVER}"
    rm -rf .venv
  fi
fi

if [ ! -d .venv ]; then
  echo "==> creating .venv with Python ${PYVER}"
  "$PY" -m venv .venv
fi

echo "==> installing dependencies"
./.venv/bin/python -m pip install --quiet --upgrade pip
./.venv/bin/python -m pip install --quiet -r requirements.txt

# Every source reads a different filename out of the same directory, so one
# location serves all four: invoices.csv, generation.csv, submissions.csv,
# ledger.csv.
export TENANT_ID="elect-group"
export ENVIRONMENT="dev"
export AWS_REGION="eu-west-1"
export OPERA_LOCATION="./data"
export EGS_LOCATION="./data"
export ZATCA_LOCATION="./data"
export LEDGER_LOCATION="./data"
export LOG_LEVEL="INFO"
export PYTHONPATH="$ROOT/src"

echo
echo "==> http://127.0.0.1:${PORT}"
echo "    the page runs a reconciliation on load; Ctrl-C to stop"
echo

exec ./.venv/bin/uvicorn zatca_assurance.api.main:app \
  --host 127.0.0.1 --port "${PORT}" --reload --reload-dir src
