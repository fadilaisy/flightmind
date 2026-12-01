# Tasks: backend image that processes uploads (BUG-001, BUG-002, BUG-006)

Implements `requirements.md` and `design.md` in this folder. All paths are relative to the repo root. Do not edit anything under `web/`, `contracts/` or `services/pipeline/`, and do not change the root `Dockerfile`. Do not add `railway.json` or `railway.toml`. The Dockerfile and `.sh` files stay LF in the repo.

- [x] 1. Extend `services/intel/Dockerfile` and add `services/intel/requirements-api.txt`
  - Stage 1 `debian:bookworm-slim` runs `build_asterix.sh /opt/asterix`; stage 2 `python:3.12-slim-bookworm` with `libexpat1 libstdc++6`, `/opt/asterix`, the decoder variables, `requirements-api.txt`, the pipeline package, the API code, `/data/uploads` and `/data/reports` owned by uid 10001, and `CMD` with `exec` on `${PORT:-8000}`. Keep Ata's header comment style and add the GPL comment.
  - Done when `docker build -f services/intel/Dockerfile -t flightmind-api .` succeeds from the repo root.
  - **Result (2026-11-30):** Built on Zahran's PC (Docker Desktop, linux/amd64). Image 284 MB (283,820,589 bytes). The working tree here has `build_asterix.sh` with CRLF (Git for Windows sets `core.autocrlf=true`; the repo stores LF), so stage 1 strips `\r` from its copy before running it. Ata's whole-folder copy of `services/intel` is narrowed to `serve.py`, `agent/`, `mock_api/` and `real_api/`. After review, the `VOLUME /data` line was removed, because Railway refuses to build a Dockerfile with the `VOLUME` keyword (docs.railway.com/volumes); `/data/uploads` and `/data/reports` are still created and owned by uid 10001, and a comment says why there is no `VOLUME` line.
  - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 2.1, 3.1, 3.2, 3.4, 3.5, 3.6, 3.7_

- [x] 2. Add `--api-only` to `infra/smoke.py`
  - Skip the `/` text/html check when the option is given; update the usage line and the module docstring.
  - Extend `services/intel/tests/test_smoke_upload.py`: without the option the mock API alone fails on `/`; with it the run passes and starts at `/api/meta`; `--api-only` with no URL exits 2.
  - Done when `test_smoke_upload.py` passes.
  - **Result (2026-11-30):** `test_smoke_upload.py`: 11 passed (one new test, one new bad-usage case).
  - _Requirements: 4.1, 4.2, 4.3_

- [x] 3. Write the section "Backend on Railway (BUG-001/002/006)" in `infra/README.md`
  - Build command, the Railway-only settings table, redeploy, `smoke.py --api-only --upload`, re-upload the demo recording. Explain `RAILWAY_RUN_UID=0`.
  - Done when the section has every setting in requirement 5.1 and no secret or new hostname.
  - **Result (2026-11-30):** Section added before "Run the full app with upload (SCRUM-65)", with the local check results from task 4. Hostnames are placeholders only (`<name>.vercel.app`, `<backend>.up.railway.app`).
  - _Requirements: 3.3, 5.1, 5.2_

- [x] 4. Check the image for real
  - `id -u` and the decoder in the image; a scratch database `flightmind_deploy_check` with `infra/db/init/00_extensions.sql` and `contracts/schema.sql`; run the image with a named volume at `/data`; `smoke.py --api-only --upload`; `docker restart`, then the upload is still `ready` and its file is under `/data/uploads`; remove the container, the volume and the scratch database.
  - Done when every step gives the stated result and `fm-test-db` is still running.
  - **Result (2026-11-30):** `id -u` printed 10001; `/opt/asterix/asterix --version` printed `Asterix 2.8.10`; `/opt/asterix` holds `asterix`, `config/` and `COPYING`; `REPO_ROOT` in the image is `/app`. `smoke.py http://localhost:8097 --api-only --upload` exited 0: the fixture (500 records, 55,508 bytes) uploaded as `rf295ef01e9` and was `ready` 2.1 s after the upload, with 383 telemetry rows stored and 0 events (the fixture has none). After `docker restart` the recording was still `ready` in `/api/recordings` and `/data/uploads` still held `rf295ef01e9.pcap` and its `.clean.json`. Port 8090 from the task could not be used on this PC: a Wondershare helper and a WSL relay also listen on it, and `localhost` reached one of them (501), so the check used 8097. Container, volume and scratch database removed; `fm-test-db` still running. Not checked here: the Railway deploy itself and `RAILWAY_RUN_UID=0` on a Railway volume.
  - _Requirements: 1.7, 2.3, 6.1, 6.2, 6.3_

- [x] 5. Run the `services/intel` tests
  - From `services/intel` with `FLIGHTMIND_TEST_DSN=postgresql://flightmind:flightmind@127.0.0.1:55432/flightmind`: `python -m pytest -q -p no:cacheprovider`.
  - Done when 275 or more pass and none fail.
  - **Result (2026-11-30):** 277 passed, 0 failed, 0 skipped (Python 3.12 venv).
  - _Requirements: 6.4_

- [ ] 6. Deploy on Railway (project owner)
  - In the Railway dashboard: the settings table in `infra/README.md`, then redeploy, run `python infra/smoke.py <backend-url> --api-only --upload`, and re-upload the demo recording from the Vercel site.
  - Done when the smoke check exits 0 against the Railway URL and the result is noted in `infra/README.md` with its date.
  - _Requirements: 1.7, 2.3, 3.3_
