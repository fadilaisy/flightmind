# Requirements: backend image that processes uploads (BUG-001, BUG-002, BUG-006)

Source: BUG-001, BUG-002 and BUG-006 from the 2026-11-30 QA run, and Ata's commit 9fe88bb (`services/intel/Dockerfile`). Owner: Role 3 (Zahran). Files: `services/intel/Dockerfile`, `services/intel/requirements-api.txt`, `infra/smoke.py`, `services/intel/tests/test_smoke_upload.py`, `infra/README.md`, this folder. Nothing under `web/`, `contracts/` or `services/pipeline/` is edited. The root `Dockerfile` (the mock image) is not changed.

## Introduction

The public demo is the Vercel web UI talking to a backend on Railway built from `services/intel/Dockerfile`. That image runs the real API, but an upload never reaches `ready`:

- **BUG-001.** The image has no `flightmind_pipeline` package, so the upload worker cannot run a job.
- **BUG-002.** The image has no ASTERIX decoder, so the pipeline cannot decode a recording.
- **BUG-006.** Uploads are written to `<repo>/data/uploads` inside the container, which a redeploy wipes.

Judges must be able to upload `fixtures/adsb_sample_500.pcap` on the public site and see it reach `ready`.

## Requirements

### 1. The image decodes and processes an upload

**User story:** As a judge, I want an uploaded recording to reach `ready` on the public site, so that I can see FlightMind work on data I chose.

Acceptance criteria:
1. A first build stage based on `debian:bookworm-slim` installs `git make g++ libexpat1-dev ca-certificates` and runs `services/pipeline/scripts/build_asterix.sh /opt/asterix`. The build logic is not copied into the Dockerfile.
2. The runtime stage is `python:3.12-slim-bookworm` (the same Debian release, so expat and libstdc++ match the binary) and installs only `libexpat1 libstdc++6` with apt.
3. The runtime stage holds `/opt/asterix` from stage 1: the binary, `config/` and `COPYING`.
4. `FLIGHTMIND_ASTERIX_BIN=/opt/asterix/asterix` and `FLIGHTMIND_ASTERIX_CONFIG=/opt/asterix/config/asterix.ini` are set, the names `flightmind_pipeline/pcap_source.py` reads on Linux.
5. The pipeline package is installed with `pip` from `services/pipeline`. Its `pyproject.toml` and package folder are copied before the API code, so a change in the API does not reinstall it.
6. The API dependencies come from a new `services/intel/requirements-api.txt`: `-r requirements-serve.txt` plus `psycopg[binary]` with the floor of `requirements.txt` (`>=3.1`). No test or dev package is installed. `requirements.txt` and `requirements-serve.txt` are unchanged.
7. `fixtures/adsb_sample_500.pcap`, uploaded to a running container, reaches `ready`.

### 2. Uploads survive a redeploy

**User story:** As the demo owner, I want uploads kept across redeploys, so that the demo recording does not vanish when the backend restarts.

Acceptance criteria:
1. `FLIGHTMIND_UPLOAD_DIR=/data/uploads` and `FLIGHTMIND_REPORT_DIR=/data/reports` are set, and both folders exist in the image.
2. `/data` is where the Railway volume is mounted.
3. After a container restart with the same volume, the upload is still listed as `ready` and its file is still under `/data/uploads`.

### 3. Image layout and process

Acceptance criteria:
1. Code is at `/app/services/intel` and `contracts/` at `/app/contracts`, as in Ata's file. `real_api` resolves the repo root (`parents[3]` of `real_api/app.py`) to `/app`.
2. The image runs as a non-root user, uid 10001, which owns `/data`.
3. On Railway a service with a volume needs `RAILWAY_RUN_UID=0`, because Railway mounts the volume owned by root. The design and `infra/README.md` say so and why.
4. `CMD` starts `uvicorn serve:app` on `${PORT:-8000}` through `sh -c` with `exec`, so uvicorn gets the stop signal. One process only, because the upload worker lives in the process.
5. The decoder licence (`COPYING`) is in the image, and a comment says the decoder is GPL, built from the pinned upstream tag, with its source not stored in this repo.
6. There is no `railway.json` and no `railway.toml`. The root `Dockerfile` is not changed.
7. There is no `VOLUME` keyword in the Dockerfile, because Railway refuses to build a Dockerfile that has one.

### 4. Smoke check against an API-only backend

Acceptance criteria:
1. `infra/smoke.py --api-only` skips the first check (`/` must be `text/html`) and runs the rest unchanged. It combines with `--upload` and `--upload-file`.
2. The usage line and the module docstring name `--api-only`.
3. `services/intel/tests/test_smoke_upload.py` checks that, against the mock API alone, the run fails on `/` without the option and passes with it, and that `--api-only` without a URL is bad usage (exit 2).

### 5. Docs

Acceptance criteria:
1. `infra/README.md` has a section "Backend on Railway (BUG-001/002/006)": the build command; the settings that live only in Railway (Dockerfile path, build context, volume at `/data`, `RAILWAY_RUN_UID=0`, `FLIGHTMIND_DSN`, `FLIGHTMIND_CORS_ORIGINS` with the Vercel origin, `ANTHROPIC_API_KEY` set by the project owner in the dashboard only, optional `FLIGHTMIND_DEFAULT_RECORDING`); then redeploy, `python infra/smoke.py <backend-url> --api-only --upload`, and re-upload the demo recording.
2. No secret and no real hostname appear beyond what the README already has.

### 6. Checked for real

Acceptance criteria:
1. The image builds on this PC with `docker build -f services/intel/Dockerfile -t flightmind-api .` from the repo root; its size is recorded.
2. `id -u` in the image prints 10001, and the decoder runs.
3. Against a scratch database, `python infra/smoke.py <local-url> --api-only --upload` exits 0, the upload survives a restart (requirement 2.3), and the scratch container, volume and database are removed afterwards.
4. The `services/intel` tests still pass with `FLIGHTMIND_TEST_DSN` set (275 or more).
