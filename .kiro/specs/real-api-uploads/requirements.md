# Requirements: the real API and the upload backend (SCRUM-37, SCRUM-62, SCRUM-64, SCRUM-65, SCRUM-68, BUG-005)

This spec was written on 2026-11-30 from code that already existed, to record what it must do and to drive the remaining work; it is not a plan the code was built from.

Source: `contracts/openapi.yaml` 1.2.0, `.kiro/steering/data-contracts.md` (C5, C7, C8), tickets SCRUM-37 (real API), SCRUM-62 (upload contract), SCRUM-64 (upload worker), SCRUM-65 (local demo with a tunnel), SCRUM-68 (preview, recipe, quarantine, export) and BUG-005 (preview values), and the docstrings and tests of the code below. Owner: Role 3 (Zahran). Folders: `services/intel/real_api/`, `services/intel/tests/`, `scripts/run-upload-demo.ps1`, `infra/smoke.py`, `.kiro/specs/real-api-uploads/`. Nothing under `web/`, `contracts/` or `services/pipeline/` is edited.

## Introduction

The real API is the FastAPI app `real_api.app:app`. It serves the paths of `contracts/openapi.yaml` from one Postgres loaded with `contracts/schema.sql`. The pipeline (`services/pipeline`) writes `recording_files`, `telemetry` and `events`, either from its CLI or from an upload. The API reads those tables and reads raw bytes back from the recording file on demand.

An analyst can also upload a recording through the API. The file arrives in 50 MB parts, the server scans it for ASTERIX streams, the analyst picks the CAT021 stream, and one worker thread runs the pipeline job on it. Before and after processing, the analyst can preview decoded records, read the cleaning recipe, page through the quarantine, and, once ready, export a zip.

The local demo runs this app on a Windows PC behind a Cloudflare quick tunnel, so the 100 MB request limit of the tunnel sets the part size.

In this file, "upload" means a row in `uploads`, and "CLI load" means a `recording_files` row with no `uploads` row. A recording is "ready" when it is a CLI load or an upload with status `ready`.

## Requirements

### 1. Read endpoints serve the contract from Postgres

**User story:** As an analyst, I want the event list, tracks and raw records of a recorded file, so that I can check every event against the CAT021 records behind it.

Acceptance criteria:
1. `GET /api/meta` returns `mode` = `replay`, `recordings` = the ids of ready recordings in ingest order, `airports` = the distinct non-null event airports, and `sim_time` = the `last_ts` of the default recording.
2. `GET /api/events` returns the events of one recording, ordered by `start_ts`, with the optional filters `since` (start at or after), `type` and `airport`. Every event carries its `raw_refs`. `severity` is left out when it is null.
3. `GET /api/events/{id}` returns the event with its track (all stored points of that aircraft in the event's recording) and up to 5 other events of the same type. An id that is not a uuid, an unknown id, or an event with no `raw_refs` is 404.
4. `GET /api/tracks/{icao24}` returns the stored points of one aircraft in one recording, ordered by `ts`, with optional `from` and `to`. The ICAO24 address matches in either case. Points without lat or lon are left out. Each point has its `raw_ref` and `kept_for_event` (the `kept_for_event` flag on the row). An aircraft with no points in the recording is 404.
5. `GET /api/raw/{raw_ref}` returns the ASTERIX block of that record read from the recording file, as upper-case hex, with the link, IP and UDP headers removed. When the record has a telemetry row, `decoded` holds its stored values and `sac`/`sic`; when compression dropped it, `decoded` is `{"stored": false, "note": ...}` and the bytes are still returned. A malformed raw_ref, an index below 1 or past the end, an unknown recording, and a recording file that is gone are 404.
6. The raw reader handles classic pcap (both byte orders, micro- and nanosecond), pcapng (both byte orders) and raw ASTERIX files. It uses the stored `raw_offset` when there is one and walks the file headers otherwise. A truncated record or a frame that is not UDP over IPv4 is a 404 with a plain message, never a 500.
7. `GET /api/compression/{recording_id}` returns the `CompressionReport` from the pipeline report: `uploads.report` for an upload, else `<FLIGHTMIND_REPORT_DIR>/<id>.compression.json`. `ratio` = `stored_bytes / raw_bytes`. `events_kept` counts events whose cited records are all stored and never exceeds `events_total`. An unknown recording, a recording with no report, and a report with `raw_bytes` 0 are 404 (data-contracts C5).
8. `GET /api/stream` replays one recording as server-sent events: `position` for every stored point with a position, `event` at each event's `end_ts`, in time order, `FLIGHTMIND_STREAM_DELAY` seconds apart (default 0.05). The stream ends after the last item.
9. With no `FLIGHTMIND_DSN`, every endpoint that needs the database is 503 with a message naming `FLIGHTMIND_DSN`. A database that cannot be reached is 503.

### 2. Recording filter and the default recording

**User story:** As an analyst, I want to choose which recording I read, so that an upload does not mix with the recording I was looking at.

Acceptance criteria:
1. `/api/events`, `/api/tracks/{icao24}` and `/api/stream` take an optional `recording`. A row belongs to a recording when its `raw_ref` (for events, the first entry of `raw_refs`) starts with `<recording>:`.
2. With no `recording`, the default is `FLIGHTMIND_DEFAULT_RECORDING` when set, else the ready recording ingested last.
3. An unknown recording has no data: events and stream are empty, tracks are 404.
4. An upload that is not ready has no data, in the same way, even when a failed or still-storing job has already written rows. It is not listed in `/api/meta` `recordings` and is never the default unless `FLIGHTMIND_DEFAULT_RECORDING` names it.
5. With no recording at all, events and stream are empty and tracks are 404.

### 3. Ask on the real API

**User story:** As an analyst, I want to ask questions about one recording and get cited answers, so that I can trust what the agent says.

Acceptance criteria:
1. Without `ANTHROPIC_API_KEY`, `POST /api/ask` answers 200 with `status` = `not_enough_evidence`, a sentence saying the agent is off, and no citations.
2. With the agent on, a question over 500 characters is 422 and does not reach the model.
3. With the agent on, each client is rate-limited by `AskGuard` (SCRUM-36); a refused question is 429.
4. `recording_id` is passed to the agent, which limits its event and track calls to that recording.

### 4. Start an upload

**User story:** As an analyst, I want to send a recording of up to 2 GB, so that I can work on files the team has not loaded.

Acceptance criteria:
1. `POST /api/recordings` with `filename` and `size_bytes` (and `recording_date` for raw files) returns 201 and a `Recording` with status `uploading`, `bytes_received` 0 and `part_size_bytes` from `FLIGHTMIND_PART_SIZE_BYTES` (default 52428800).
2. The id is `r` followed by 10 random hex digits. An empty file `<id><ext>` is created in `FLIGHTMIND_UPLOAD_DIR` (default `<repo>/data/uploads`).
3. The filename is reduced to its base name (no folders, either slash).
4. An extension other than `.pcap`, `.pcapng`, `.atx`, `.ast` or `.bin` is 415.
5. `size_bytes` below 1 is 422. Above `FLIGHTMIND_MAX_UPLOAD_MB` (default 2048) it is 413. When the upload folder has less free space than the file plus 512 MB, it is 413.
6. `GET /api/recordings` lists every upload, newest first. `GET /api/recordings/{id}` returns one, 404 when unknown.
7. `record_count`, `event_count`, `first_ts` and `last_ts` are null until the upload is ready. `progress` is null until the job reports a total.

### 5. Send the parts

**User story:** As an analyst on a slow link, I want a lost response to be safe to retry, so that a 2 GB upload does not restart.

Acceptance criteria:
1. `PUT /api/recordings/{id}/parts/{n}` with raw bytes stores part `n` (0-based) and answers 204. Every part but the last is exactly `part_size_bytes`.
2. A part is written whole or not at all, under a row lock.
3. Sending the last stored part again with the same length is a no-op that answers 204.
4. A part out of order, a short part that is not the last, or parts that would pass `size_bytes` is 409. A part on an upload that is no longer `uploading` is 409.
5. A part longer than `part_size_bytes` is 413, refused from `Content-Length` or as soon as the body passes the limit. A negative `n` is 422. An unknown id is 404.

### 6. Complete the upload

**User story:** As an analyst, I want the server to check the file before it works on it, so that a wrong file fails at once with a clear reason.

Acceptance criteria:
1. `POST /api/recordings/{id}/complete` is 409 when the upload is not `uploading`, when fewer than `size_bytes` bytes arrived, or when the file on disk has another size.
2. The first bytes must be pcap, pcapng, or a CAT021 block (category 21 and a length between 3 and the file size); otherwise 415.
3. Raw ASTERIX bytes in a `.pcap`/`.pcapng` name, or a capture in a `.atx`/`.ast`/`.bin` name, is 415 with a sentence saying how to name the file, because only raw files get a `recording_date`.
4. When an earlier upload with the same sha256 did not fail, this upload and its file are deleted and the earlier one is returned with 200. A concurrent complete of the same bytes is resolved by the unique index `uploads_sha256_ok`.
5. Otherwise the sha256 and the sniffed format are stored, the status becomes `scanning`, the worker is woken and the answer is 202.

### 7. Scan, process and the statuses

**User story:** As an analyst, I want to see where my upload is, so that I know when I can open it.

Acceptance criteria:
1. Statuses run `uploading → scanning → scanned → queued → decoding → filtering → detecting → storing → ready`, or `failed` with a one-sentence `error`.
2. The scan groups the file's ASTERIX blocks by UDP source, destination and category, reading headers only, and stores them as `streams` (`s1`, `s2`, ... by frame count; one stream `raw` for a raw file). Only CAT021 is `supported`. Truncated frames and other traffic are skipped. A file with no CAT021 fails with "No CAT021 records found in <filename>." and its file and sidecar are deleted.
3. The scan also writes the clean sidecar (requirement 9). Then the status is `scanned`.
4. `POST /api/recordings/{id}/process` with a supported `stream_id` sets `queued` and answers 202. A recording that is not `scanned` or a stream that is not supported is 409. A file with more than one CAT021 stream is 409, because the pipeline job cannot be told which stream to read yet.
5. The job is `flightmind_pipeline.run_recording(path, recording_id, dsn, on_progress, recording_date)` (SCRUM-63). Its `on_progress(stage, done, total)` moves the row to that stage with `records_done`/`records_total`. Unknown stages are ignored. Within one stage, updates closer than 0.5 s apart are skipped unless `done` reaches `total`.
6. When the job returns its report, the report is saved and the row becomes `ready` with `records_done` = `records_total` = `raw_records`.
7. When the job raises, the row becomes `failed` with one sentence (requirement 11). When nothing was stored for it in `recording_files`, its file and sidecar are deleted.

### 8. The worker

**User story:** As the Role 3 developer, I want one predictable worker, so that a restart or a dropped connection never leaves an upload stuck.

Acceptance criteria:
1. There is one worker thread per process. Starting it twice does not start a second one. `FLIGHTMIND_UPLOAD_WORKER=off` keeps it from starting.
2. It starts with the app when `FLIGHTMIND_DSN` is set. When the database is not up yet, startup goes on and the worker starts on the first upload request.
3. On start, rows left in `decoding`..`storing` become `failed` with "Server restarted during processing. Upload again.", and uploads idle in `uploading` for over an hour are deleted with their files. The idle sweep also runs every 10 minutes.
4. It does one job at a time: a `scanning` upload first, else the oldest `queued` one, claimed with `FOR UPDATE SKIP LOCKED`.
5. When the job's own connection drops, the outcome is written on a fresh connection: `failed`, or `ready` when the job had already returned its report, because its data is stored.
6. A database that is down makes the worker wait and try again; it never stops the thread.
7. The server runs as one process (no `--workers 2`), since each process would fail the other's job on start.

### 9. Preview, recipe and quarantine

**User story:** As an analyst, I want to see what the cleaning will set aside before I apply it, so that I can decide whether the file is worth processing.

Acceptance criteria:
1. The scan writes `<upload_dir>/<id>.clean.json`: a dry run over the chosen stream that counts, from the file and with the pipeline's own rules, records with no I021/080 (`no_address`), records with I021/080 but no I021/130 (`no_position`), and byte-for-byte copies (`duplicates`, flagged and kept). It also keeps how often each of 8 CAT021 items is present and the first 200 records as a sample.
2. A sidecar that is missing (an upload from before it existed) is computed once and saved. It is deleted wherever the upload file is.
3. Preview, recipe and quarantine work from `scanned` on, including `queued` and the processing stages. `uploading`, `scanning` and `failed` are 409; an unknown id is 404.
4. `GET .../preview?stream=&limit=` (limit 1 to 200, default 8) returns the first sample records as `RawRecord` with `decoded.items`, and `field_quality`. A stream that is not supported, or not the one the sidecar was made from, is 409.
5. Preview values: a record with a stored telemetry row shows the stored values; any other record shows values read from its bytes with the pipeline's keys, units and rounding, and `ts` from the pcap capture time, so they equal the row stored later (BUG-005).
6. `GET .../recipe` returns the steps `no_address`, `no_position`, `duplicates` with `records_in` chained from the total. Before `ready`, the counts come from the dry run and `stored_bytes` and `ratio` are null. When `ready`, the pipeline report's counts win, a `compression` step is added, and `stored_bytes` and `ratio` come from the report.
7. `GET .../quarantine?offset=&limit=` (limit 1 to 500, default 50) pages the records set aside, in record order. Once ready, `no_position` records the pipeline stored anyway (an event pinned them) are left out.

### 10. Export

**User story:** As an analyst, I want the cleaned data in a file, so that I can open it in my own tools.

Acceptance criteria:
1. `GET .../export` is 409 unless the upload is `ready`, 404 when unknown.
2. It returns `application/zip` named `<filename stem>-flightmind.zip` holding `cleaned.csv` (every stored telemetry row of the recording), `events.csv`, `quarantine.csv` (the same items as the quarantine endpoint) and `recipe.json` (the same body as the recipe endpoint).
3. The zip is built in a temporary file with a server-side cursor, so memory does not grow with the recording, and the file is deleted after it is sent.

### 11. Errors shown to users

**User story:** As an analyst, I want a failed upload to tell me why in one sentence, so that I know what to fix.

Acceptance criteria:
1. `error` is one sentence ending in a full stop, at most about 300 characters, with line breaks folded.
2. Only `ValueError` and `RuntimeError` keep their text. Any other exception shows "Processing failed on the server. Try again, or upload the file again." and the traceback goes to the log.
3. Windows and POSIX paths in the text are reduced to the file name.
4. HTTP errors are FastAPI's `{"detail": "<sentence>"}`.

### 12. Configuration, files and CORS

**User story:** As the Role 3 developer, I want every setting in one place, so that the demo PC and the tests set the same things.

Acceptance criteria:
1. `FLIGHTMIND_DSN` is the Postgres connection. `psycopg` is imported only when a connection is made, so the mock needs none.
2. Uploaded files and their sidecars live in `FLIGHTMIND_UPLOAD_DIR` (default `<repo>/data/uploads`). CLI compression reports are read from `FLIGHTMIND_REPORT_DIR` (default `<repo>/data/reports`). Raw bytes stay in the recording file (`recording_files.uri`); the database holds only the id, record index and byte offset.
3. `FLIGHTMIND_CORS_ORIGINS` is a comma-separated list of origins allowed to call the API from another origin. Empty or unset means same origin only: no CORS header is sent.
4. The app is selected in `serve.py` with `FLIGHTMIND_API_APP=real_api.app:app`, and its lifespan (the worker start) runs through `serve.py`.

### 13. Local demo behind a tunnel

**User story:** As the PM, I want one command that runs the full app with upload on a Windows PC and gives a public URL, so that judges can try upload before the hosted database exists.

Acceptance criteria:
1. `scripts/run-upload-demo.ps1` checks Docker, cloudflared (unless `-NoTunnel`), Cygwin, the asterix decoder folder, a Python that imports `fastapi`, `uvicorn`, `psycopg` and `flightmind_pipeline` with `run_recording`, npm (unless `-SkipBuild`) and a free port, and stops with one plain sentence on the first missing one.
2. It starts the compose database, waits for `pg_isready`, and adds the `uploads` and `quarantine` tables from `contracts/schema.sql` when the database is older than contract 1.2.
3. It builds `web/` with `VITE_API_BASE=/.`, starts `uvicorn serve:app` as one process with `FLIGHTMIND_API_APP=real_api.app:app`, and puts uploads outside the repo by default (`%LOCALAPPDATA%\flightmind\uploads`).
4. It starts `cloudflared tunnel --url`, prints the `trycloudflare.com` URL, and says that anyone with the URL can upload. Ctrl+C stops the API and the tunnel; the database keeps running.
5. `python infra/smoke.py <url> --upload` runs the read checks, then uploads `fixtures/adsb_sample_500.pcap` in parts, processes its stream, waits for `ready` and reads that recording's events. A duplicate upload (200 on complete) is followed to the earlier recording. `--upload-file <path>` does the same with any recording and prints the upload time and the time to ready.

## Rules this spec follows

- `tech.md`: Python 3.12 with type hints, `pytest`; `raw_ref` is kept on every row and point; raw bytes stay in the recording file; no new dependencies.
- `data-contracts.md`: C5 (API and upload), C7 (`uploads`), C8 (`quarantine`); the contract files win where this spec and they disagree.
- `structure.md`: Role 3 owns `services/intel/` and `infra/`.

## Not in scope

- Any change to `contracts/`, `web/` or `services/pipeline/`.
- Processing one of several CAT021 streams (needs a stream argument on `run_recording`).
- Writing the C8 `quarantine` table; the quarantine endpoint reads the sidecar.
- Deleting an upload through the API: the contract has no DELETE. Uploads are deleted only by the idle sweep, by a duplicate complete, and by failure clean-up.
- The hosted database and the public URL (`.kiro/specs/api-deploy/`, phase 2).
