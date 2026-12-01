# 2026-11-30: backend image that processes uploads (backend-deploy spec)

- **Who / role:** Zahran (Role 3)
- **Kiro feature:** spec
- **Prompt (verbatim):** first prompt, which asked for the spec and the build

> You are working in the FlightMind repo (current folder), on branch role3/backend-image. It is main plus Ata's commit 9fe88bb, which added `services/intel/Dockerfile` (the image for the Railway backend). Read `.kiro/steering/*.md` first, and `.kiro/specs/api-deploy/` for the spec format and tone this team uses. Do not commit, push, or switch branches. Do not touch `.kiro/agents/` or `.kiro/specs/agent-mcp/.spec-state.json`.
>
> # Task: spec and build the backend image that can process uploads (BUG-001, BUG-002, BUG-006)
>
> The public demo is a Vercel web UI talking to a backend on Railway built from `services/intel/Dockerfile`. That image runs the real API (`FLIGHTMIND_API_APP=real_api.app:app`), but uploads never reach `ready`: the image has no `flightmind_pipeline` package and no ASTERIX decoder, so the upload worker cannot decode, and uploads are written to a folder that a redeploy wipes. Judges must be able to upload `fixtures/adsb_sample_500.pcap` on the public site and see it reach `ready`.
>
> ## 1. Write the spec first: `.kiro/specs/backend-deploy/`
>
> `requirements.md`, `design.md`, `tasks.md`, in the same style as `.kiro/specs/api-deploy/` (numbered requirements with acceptance criteria, a design with the decisions and why, tasks with `_Requirements:_` links and a **Result** line filled in as each task is done). Cover what follows. Keep it short: this is one Dockerfile, a small smoke-check change and docs.
>
> ## 2. Build: `services/intel/Dockerfile` (extend Ata's file, keep his header comment style)
>
> - Stage 1 `debian:bookworm-slim`: install `git make g++ libexpat1-dev ca-certificates` and run the existing `services/pipeline/scripts/build_asterix.sh /opt/asterix` (it pins tag v2.8.10 and checks the commit). Do not write a second copy of that build logic.
> - Stage 2 `python:3.12-slim-bookworm` (same Debian release, so expat and libstdc++ match): install only `libexpat1 libstdc++6` with apt, copy `/opt/asterix` from stage 1 (binary, `config/`, `COPYING`), set `FLIGHTMIND_ASTERIX_BIN=/opt/asterix/asterix` and `FLIGHTMIND_ASTERIX_CONFIG=/opt/asterix/config/asterix.ini` (these are the names `services/pipeline/flightmind_pipeline/pcap_source.py` reads on Linux; check them).
> - `pip install` the pipeline package from `services/pipeline` (copy `pyproject.toml` and the package before the rest so the layer caches), and the API dependencies without the test and dev ones: add `services/intel/requirements-api.txt` = `-r requirements-serve.txt` plus `psycopg[binary]` with the same floor as `requirements.txt`. Leave `requirements.txt` and `requirements-serve.txt` unchanged.
> - Keep the layout Ata chose: code at `/app/services/intel`, `contracts/` at `/app/contracts` (real_api finds the repo root as `parents[3]` of its own file; check it still resolves to `/app`).
> - `FLIGHTMIND_UPLOAD_DIR=/data/uploads`, `FLIGHTMIND_REPORT_DIR=/data/reports`, created in the image. `/data` is where the Railway volume is mounted, so uploads survive a redeploy.
> - Run as a non-root user (uid 10001, as the root Dockerfile does) owning `/data`. Railway mounts volumes as root; document in the design and the README that a Railway service with a volume needs the variable `RAILWAY_RUN_UID=0`, and why.
> - Keep `CMD` on `${PORT:-8000}` with `exec` so uvicorn gets the stop signal. One process only (the upload worker is per process).
> - Put the decoder licence in the image (its `COPYING`) and say in a comment that the decoder is GPL, built from the pinned upstream tag, and its source is not stored in this repo.
> - Do not change the root `Dockerfile` (it is the mock image for the public replay site) and do not add `railway.json` or `railway.toml`.
>
> ## 3. Smoke check: `infra/smoke.py`
>
> The backend serves the API only (the web UI is on Vercel), so the first check (`/` must be text/html) fails against it. Add `--api-only`, which skips that one check. Update the usage line and the module docstring. Add or extend a test if `services/intel/tests` already tests smoke.py; otherwise do not add a test file just for this.
>
> ## 4. Docs: `infra/README.md`
>
> Add a section "Backend on Railway (BUG-001/002/006)": build command, the Railway settings that live only in Railway (Dockerfile path `services/intel/Dockerfile`, build context repo root, volume mounted at `/data`, `RAILWAY_RUN_UID=0`, `FLIGHTMIND_DSN`, `FLIGHTMIND_CORS_ORIGINS` with the Vercel origin, `ANTHROPIC_API_KEY` set by the project owner in the dashboard and never in the repo, optional `FLIGHTMIND_DEFAULT_RECORDING`), then redeploy, run `python infra/smoke.py <backend-url> --api-only --upload`, and re-upload the demo recording. No secrets, no real hostnames other than what is already in the README.
>
> ## 5. Check it for real (this is part of the task)
>
> Docker Desktop is running, with a Postgres container `fm-test-db` on host port 55432 (user, password and database `flightmind`).
> 1. `docker build -f services/intel/Dockerfile -t flightmind-api .` from the repo root (it clones and compiles the decoder; allow several minutes). Record the image size.
> 2. `docker run --rm flightmind-api id -u` prints 10001; `docker run --rm flightmind-api /opt/asterix/asterix --version` (or `-h`) runs.
> 3. Make a scratch database for this check only: `docker exec fm-test-db psql -U flightmind -c "CREATE DATABASE flightmind_deploy_check"`, then load `infra/db/init/00_extensions.sql` and `contracts/schema.sql` into it with `docker exec -i fm-test-db psql -U flightmind -d flightmind_deploy_check < file`.
> 4. Run the image: `docker run -d --name fm-api-check -p 8090:8000 -e FLIGHTMIND_DSN=postgresql://flightmind:flightmind@host.docker.internal:55432/flightmind_deploy_check -v fm-api-check-data:/data flightmind-api`.
> 5. `python infra/smoke.py http://localhost:8090 --api-only --upload` must exit 0 (the fixture upload reaches `ready` inside the container, which proves the decoder and the pipeline work there).
> 6. `docker restart fm-api-check`, then `GET http://localhost:8090/api/recordings` still lists the upload as `ready` and its file is still under `/data/uploads` (the volume keeps it).
> 7. Clean up: `docker rm -f fm-api-check`, `docker volume rm fm-api-check-data`, `docker exec fm-test-db psql -U flightmind -c "DROP DATABASE flightmind_deploy_check"`. Leave `fm-test-db` running.
> 8. From `services/intel`: `<temp> -m pytest -q -p no:cacheprovider` with `FLIGHTMIND_TEST_DSN=postgresql://flightmind:flightmind@127.0.0.1:55432/flightmind` must still pass (275 or more).
>
> If a step fails, fix the cause, not the check. If something cannot be done on this PC, say so in the task's Result line instead of claiming it.
>
> ## Rules
>
> - Keep each file's existing line endings (the files named here are LF; the Dockerfile and `.sh` files must stay LF because they run on Linux).
> - No new runtime dependencies beyond the ones named here. Python 3.12.
> - Tick each task in `tasks.md` with its Result as you finish it.
> - Add one line at the end of the log table in `KIRO.md`, in the format of the rows above it: `2026-11-30 | Role 3 | backend-deploy/1-N | <what you built and the check results, with numbers> | by hand: <write "nothing" unless something was>`.
> - When done, print a short summary: files changed, check results, anything you could not do.

  Review follow-up prompt:

> You are in the FlightMind repo on branch role3/backend-image, continuing the backend-deploy spec (.kiro/specs/backend-deploy/). Do not commit, push or switch branches. Review found two problems in your work; fix only these:
> 1. services/intel/Dockerfile has `VOLUME /data`. Railway refuses to build any Dockerfile with the VOLUME keyword ("The VOLUME keyword is banned in Dockerfiles. Use Railway volumes instead.", docs.railway.com/volumes). Remove that line. Keep `mkdir -p /data/uploads /data/reports && chown -R app:app /data`: a Docker named volume mounted at /data still takes that ownership on first use, and on Railway the volume is attached in the dashboard. Add a short comment saying why there is no VOLUME line. Add this to design.md (one sentence in the decisions) and to the Result of task 1 in tasks.md, and add "no VOLUME keyword in the Dockerfile" as an acceptance criterion in requirements.md.
> 2. infra/README.md: the new section "Backend on Railway (BUG-001/002/006)" has no blank line before the next heading "## Run the full app with upload (SCRUM-65)". Add it.
> Then rebuild with `docker build -f services/intel/Dockerfile -t flightmind-api .` and confirm it builds. Update your KIRO.md line (the backend-deploy/1-5 row) to say the VOLUME line was removed after review, keeping the format. Keep LF line endings. Print a two-line summary.

- **What Kiro did:** wrote `.kiro/specs/backend-deploy/` (requirements, design, 6 tasks)
  and did tasks 1 to 5. `services/intel/Dockerfile`: stage 1 `debian:bookworm-slim` builds
  the ASTERIX decoder with `services/pipeline/scripts/build_asterix.sh` (v2.8.10, commit
  checked; CR stripped from the script because the Windows checkout has CRLF), stage 2
  `python:3.12-slim-bookworm` with `libexpat1` and `libstdc++6`, `/opt/asterix`, the
  decoder variables, the pipeline package and the new `requirements-api.txt`, uploads and
  reports under `/data` owned by uid 10001, one `exec uvicorn` process. `infra/smoke.py`
  got `--api-only` (one new test in `test_smoke_upload.py`), and `infra/README.md` got the
  section "Backend on Railway (BUG-001/002/006)". It ran the checks itself: image 284 MB,
  `id -u` 10001, decoder 2.8.10; `smoke.py --api-only --upload` exited 0 and the fixture
  was `ready` 2.1 s after upload (383 telemetry rows, 0 events); after `docker restart` the
  upload was still `ready` with its file under `/data/uploads`; scratch container, volume
  and database removed. Port 8090 was taken by other programs on this PC, so the check used
  8097. `services/intel` pytest: 277 passed. From the follow-up prompt it removed the
  `VOLUME /data` line (Railway refuses to build a Dockerfile with `VOLUME`), added the
  comment, the design sentence and the acceptance criterion, and the missing blank line in
  `infra/README.md`. Commit d884e89 (`Kiro: spec backend-deploy/1-5`), on top of Role 2's
  commit 9fe88bb.
- **What we fixed by hand:** nothing in the diff (`KIRO.md` row: "by hand: nothing"). The
  review that found the `VOLUME` line and the missing blank line was sent back to Kiro as
  the follow-up prompt. Task 6, the Railway deploy, is not ticked in the spec, but Role 2
  (Ata) deployed the backend on Railway. Checked on 2026-12-01:
  `GET https://flightmind-api-production.up.railway.app/api/recordings` listed two uploads
  with status `ready`, `adsb_5minute.pcap` (9,643,214 bytes, 86,660 records) and
  `flightmind-sample-cat021.pcap` (749,688 bytes, 6,576 records, 3 events).
- **Screenshot:** none
- **Worth using in:** write-up (the review that caught a line Railway would refuse, fixed
  in the spec as an acceptance criterion)
