# Backend image for Railway (and local tests). Build from the REPO ROOT, because the API reads
# contracts/openapi.yaml from the repo root at runtime:
#   docker build -f services/intel/Dockerfile -t flightmind-api .
# Runtime environment (set in Railway, never in this file):
#   FLIGHTMIND_DSN              Postgres connection string (required for the real API)
#   FLIGHTMIND_CORS_ORIGINS     comma-separated web origins, e.g. https://your-app.vercel.app
#   FLIGHTMIND_UPLOAD_WORKER    "off" to disable the background upload worker
#   PORT                        set by Railway; defaults to 8000
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    FLIGHTMIND_API_APP=real_api.app:app

WORKDIR /app
COPY contracts /app/contracts
COPY services/intel /app/services/intel

WORKDIR /app/services/intel
RUN pip install --no-cache-dir -r requirements.txt

CMD ["sh", "-c", "uvicorn serve:app --host 0.0.0.0 --port ${PORT:-8000}"]
