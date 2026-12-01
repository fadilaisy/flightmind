# Design: backend image that processes uploads (BUG-001, BUG-002, BUG-006)

Implements `requirements.md` in this folder. Decisions taken: extend Ata's `services/intel/Dockerfile` instead of a new file; build the decoder with the pipeline's own script; keep uploads on a volume at `/data`; one process.

## Overview

```
Judge's browser
      |  https://<name>.vercel.app          (web UI, Vercel)
      v
Railway backend: services/intel/Dockerfile  (API only, CORS allows the Vercel origin)
      |-- uvicorn serve:app -> real_api.app:app (one process, upload worker inside)
      |-- worker -> flightmind_pipeline.run_recording -> /opt/asterix/asterix -P -d ... -j -f <file>
      |-- uploads and reports on the volume at /data
      '-- Postgres (FLIGHTMIND_DSN)
```

## Files

| Path | Change |
| --- | --- |
| `services/intel/Dockerfile` | Two stages: decoder build, then runtime with the pipeline, the API and `/data`. |
| `services/intel/requirements-api.txt` | New. `-r requirements-serve.txt` plus `psycopg[binary]>=3.1`. |
| `infra/smoke.py` | New option `--api-only`. |
| `services/intel/tests/test_smoke_upload.py` | One test for `--api-only` and one bad-usage case. |
| `infra/README.md` | New section "Backend on Railway (BUG-001/002/006)". |

Not changed: the root `Dockerfile`, `.dockerignore`, `requirements.txt`, `requirements-serve.txt`, `services/pipeline/`, `contracts/`, `web/`. No `railway.json` or `railway.toml`.

## Decisions

**Decoder build in its own stage, with the existing script.** `build_asterix.sh` already pins tag v2.8.10, checks the commit and copies the binary, `config/` and `COPYING`. Stage 1 runs it, so there is one copy of that logic. The compiler and the expat headers stay in stage 1. A Windows checkout with `core.autocrlf=true` (this PC) has the script with CRLF line endings even though the repo stores LF, and bash then fails on `set -euo pipefail\r`. Stage 1 strips `\r` from its own copy of the script before running it; on a Linux checkout (Railway builds from Git) that is a no-op.

**Same Debian release in both stages.** Stage 1 is `debian:bookworm-slim` and stage 2 `python:3.12-slim-bookworm`, so the binary links against the same `libexpat1` and `libstdc++6` it was built with. `python:3.12-slim` without a suffix would follow Debian's newest release and could drift from stage 1.

**Dependencies before code.** `requirements-serve.txt` and `requirements-api.txt` are copied and installed first, then the pipeline's `pyproject.toml` and package, then the API code. A change in `real_api/` reuses both install layers. The pipeline needs only `psycopg[binary]`, which `requirements-api.txt` already installs. `requirements-api.txt` exists because `requirements.txt` carries `pytest`, `jsonschema`, `pyyaml` and `mcp`, which the server does not import, and `requirements-serve.txt` has no `psycopg`, because the mock image needs none.

**What is copied from `services/intel`.** `serve.py`, `agent/`, `mock_api/` and `real_api/`. Ata's file copied the whole folder; tests and `mcp_server/` are not needed at runtime and are left out. `mock_api/` stays because it is `serve.py`'s default when `FLIGHTMIND_API_APP` is unset. `contracts/` is copied to `/app/contracts` as in Ata's layout. The server does not read it at runtime today; keeping it means the layout matches the repo, and `parents[3]` of `/app/services/intel/real_api/app.py` is `/app`.

**Uploads on a volume at `/data`.** `FLIGHTMIND_UPLOAD_DIR=/data/uploads` and `FLIGHTMIND_REPORT_DIR=/data/reports`. Without them both default to `/app/data/...` inside the container, which a redeploy wipes (BUG-006), while the `uploads` rows in Postgres stay, so the API would list recordings whose files are gone. `/data/uploads` and `/data/reports` are created in the image and owned by uid 10001. A Docker named volume copies that ownership on first mount, so locally the non-root user can write. The Dockerfile has no `VOLUME /data` line, because Railway refuses to build a Dockerfile with the `VOLUME` keyword and attaches the volume in its dashboard instead.

**Non-root, and `RAILWAY_RUN_UID=0` on Railway.** The image runs as uid 10001, as the root `Dockerfile` does. Railway mounts a volume as a root-owned folder and does not copy the image's ownership, so uid 10001 cannot write to `/data` there. Railway's documented fix is the service variable `RAILWAY_RUN_UID=0`, which runs the container as root. It lives in Railway, not in the image, so local runs and other hosts keep the non-root user.

**One process.** `CMD ["sh", "-c", "exec uvicorn serve:app --host 0.0.0.0 --port ${PORT:-8000}"]`. `sh -c` expands `PORT`; `exec` replaces the shell so uvicorn gets SIGTERM on a redeploy. No `--workers`: each process starts its own upload worker and marks the other's running jobs as failed on start (see `real_api/uploads.py`). The Railway service keeps one replica.

**Licence.** The decoder is Croatia Control's program under GPL-3.0-or-later. It is cloned from the pinned upstream tag at build time; its source is not stored in this repo. `COPYING` ships in the image at `/opt/asterix/COPYING`, and the Dockerfile says this in a comment.

**`smoke.py --api-only`.** The backend serves no web UI at `/` (that is on Vercel), so the first check fails against it. `--api-only` skips only that check; the rest, including `--upload`, are unchanged. The existing `test_smoke_upload.py` runs the mock API alone on a socket, which is exactly that case, so the new test goes there.

## Risks

- **Railway build time.** The decoder is cloned and compiled on every build where stage 1's cache is cold. It is a few minutes, well inside Railway's build limit.
- **GitHub reachable at build time.** Stage 1 clones from GitHub. If GitHub is down, the build fails; the running deployment is not affected.
- **`/api/ask` cost.** The backend holds `ANTHROPIC_API_KEY`, so the rate limit (SCRUM-36) and the Console spend limit in `tech.md` apply to it.
