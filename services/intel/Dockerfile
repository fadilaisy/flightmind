# Backend image for Railway (and local tests). Build from the REPO ROOT, because the image needs
# services/pipeline and contracts/ next to services/intel:
#   docker build -f services/intel/Dockerfile -t flightmind-api .
# Spec: .kiro/specs/backend-deploy/ (BUG-001, BUG-002, BUG-006).
# Runtime environment (set in Railway, never in this file):
#   FLIGHTMIND_DSN                Postgres connection string (required for the real API)
#   FLIGHTMIND_CORS_ORIGINS       comma-separated web origins, e.g. https://your-app.vercel.app
#   FLIGHTMIND_DEFAULT_RECORDING  recording opened when a request names none (optional)
#   ANTHROPIC_API_KEY             set by the project owner in the Railway dashboard only
#   FLIGHTMIND_UPLOAD_WORKER      "off" to disable the background upload worker
#   PORT                          set by Railway; defaults to 8000
#   RAILWAY_RUN_UID=0             needed on Railway when a volume is mounted at /data: Railway
#                                 mounts volumes owned by root, so uid 10001 cannot write there

# Stage 1: build the ASTERIX decoder with the pipeline's own script (pinned tag, commit checked).
# The decoder is Croatia Control's GPL-3.0-or-later program. It is built here from the pinned
# upstream tag; its source is not stored in this repo, and its COPYING goes into the image.
FROM debian:bookworm-slim AS asterix
RUN apt-get update \
 && apt-get install -y --no-install-recommends git make g++ libexpat1-dev ca-certificates \
 && rm -rf /var/lib/apt/lists/*
COPY services/pipeline/scripts/build_asterix.sh /tmp/build_asterix.sh
# A Windows checkout with core.autocrlf=true has CRLF in the script; bash needs LF.
RUN sed -i 's/\r$//' /tmp/build_asterix.sh && bash /tmp/build_asterix.sh /opt/asterix

# Stage 2: runtime. Same Debian release as stage 1, so expat and libstdc++ match the binary.
FROM python:3.12-slim-bookworm

RUN apt-get update \
 && apt-get install -y --no-install-recommends libexpat1 libstdc++6 \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --create-home --uid 10001 app

# Binary, config/ and COPYING (the decoder licence).
COPY --from=asterix /opt/asterix /opt/asterix

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    FLIGHTMIND_API_APP=real_api.app:app \
    FLIGHTMIND_ASTERIX_BIN=/opt/asterix/asterix \
    FLIGHTMIND_ASTERIX_CONFIG=/opt/asterix/config/asterix.ini \
    FLIGHTMIND_UPLOAD_DIR=/data/uploads \
    FLIGHTMIND_REPORT_DIR=/data/reports

# Dependencies before sources, so a code change does not reinstall them.
COPY services/intel/requirements-serve.txt services/intel/requirements-api.txt /app/services/intel/
RUN pip install --no-cache-dir -r /app/services/intel/requirements-api.txt
COPY services/pipeline/pyproject.toml /app/services/pipeline/
COPY services/pipeline/flightmind_pipeline /app/services/pipeline/flightmind_pipeline
RUN pip install --no-cache-dir /app/services/pipeline

# real_api finds the repo root as parents[3] of real_api/app.py, which is /app.
WORKDIR /app
COPY contracts /app/contracts
COPY services/intel/serve.py /app/services/intel/
COPY services/intel/agent /app/services/intel/agent
COPY services/intel/mock_api /app/services/intel/mock_api
COPY services/intel/real_api /app/services/intel/real_api

# /data is where the Railway volume is mounted, so uploads and reports survive a redeploy.
# No VOLUME line: Railway refuses to build a Dockerfile with the VOLUME keyword and attaches
# the volume in its dashboard instead. A Docker named volume mounted at /data still takes this
# ownership on first use.
RUN mkdir -p /data/uploads /data/reports && chown -R app:app /data

WORKDIR /app/services/intel
USER app
# One process only: the upload worker lives inside it. sh -c so ${PORT:-8000} expands;
# exec so uvicorn gets the stop signal.
CMD ["sh", "-c", "exec uvicorn serve:app --host 0.0.0.0 --port ${PORT:-8000}"]
