# Design: the real API and the upload backend

This spec was written on 2026-11-30 from code that already existed, to record what it must do and to drive the remaining work; it is not a plan the code was built from.

Implements `requirements.md` in this folder. It describes the code as it is in `services/intel/real_api/`, plus the one fix made in task 2.

## Overview

```
Browser (web/, same origin)              infra/smoke.py --upload
      |                                          |
      v                                          v
serve.py  (FLIGHTMIND_API_APP=real_api.app:app, one uvicorn process)
      |
      v
real_api.app:app  -------------------------------------------------.
  |  read endpoints: meta, events, events/{id}, tracks, raw,        |
  |  compression, stream, ask                                       |
  |                                                                 |
  '-- uploads.router: /api/recordings/...                           |
        |  create, parts, complete, process,                        |
        |  preview, recipe, quarantine, export                      |
        |                                                           |
        |  wake()                                                   |
        v                                                           v
   worker thread (one per process) ----> run_recording()  ---->  Postgres
        |  scan: scan_streams + clean.dry_run                (recording_files,
        |        -> <id>.clean.json                           telemetry, events,
        '  process: flightmind_pipeline.run_recording         uploads)
                                                                    ^
FLIGHTMIND_UPLOAD_DIR/<id>.<ext>  <---- raw_file.read_block ---------'
FLIGHTMIND_UPLOAD_DIR/<id>.clean.json   (bytes read on demand by raw_ref)
FLIGHTMIND_REPORT_DIR/<id>.compression.json  (CLI loads only)
```

## Modules

| Module | What it does |
| --- | --- |
| `real_api/app.py` | The FastAPI app. Read endpoints, the recording filter and default recording (`ready_files_sql`, `default_recording`, `_resolve`), the compression report (`load_report`), `/api/ask` behind `AskGuard`, CORS from `FLIGHTMIND_CORS_ORIGINS`, and the lifespan that starts the worker. Includes `uploads.router`. |
| `real_api/db.py` | `dsn()` (503 when `FLIGHTMIND_DSN` is unset), `connect()` (one autocommit `psycopg` connection with dict rows, 5 s connect timeout, 503 when unreachable; `psycopg` imported lazily), `prefix_clause(column)` (the `<id>:` prefix test, which takes the id twice). |
| `real_api/raw_file.py` | Reads one ASTERIX block back from a pcap, pcapng or raw file (`read_block`), walks record offsets (`iter_offsets`), strips Ethernet/VLAN/Linux SLL/raw-IP and IPv4/UDP headers (`udp_ipv4`, `udp_with_ends`), and gives pcap capture times for the preview (`packet_times`). Every failure is `RawFileError` with a message that is safe to show. |
| `real_api/uploads.py` | The upload endpoints, the file checks (`sniff`, `MISMATCH`), the stream scan (`scan_streams`), the worker (`ensure_worker`, `_loop`, `run_pending_once`, `_scan`, `_process`, `_fail_processing`, `recover`, `sweep_stale`), user-facing errors (`one_sentence`), and preview, recipe, quarantine and export. `uploads.runner` is a seam for tests; `None` means `flightmind_pipeline.run_recording`. |
| `real_api/clean.py` | The cleaning dry run over one stream (`dry_run`), the sidecar (`sidecar_path`, `save`, `load`, `remove_files`), and pure views built from it (`field_quality`, `preview_records`, `quarantine_items`, `recipe`, `page`). |
| `real_api/cat021.py` | A CAT021 FSPEC reader (`fspec_items`, `items_of_block`) and a value reader up to I021/170 (`values_of_block`) with the keys, units and rounding of the pipeline's `points.point_from_block`. No dependencies. |
| `scripts/run-upload-demo.ps1` | The SCRUM-65 local demo: prerequisites, compose database, upload tables for older databases, web build, one uvicorn process, Cloudflare quick tunnel. |
| `infra/smoke.py` | Read checks, and with `--upload` / `--upload-file` the upload lifecycle against a running server. |

## Database tables

All from `contracts/schema.sql` (read only here).

| Table | Read by | Written by | Notes |
| --- | --- | --- | --- |
| `recording_files` | meta, default recording, raw (`uri`), compression (`size_bytes`), upload view (`first_ts`, `last_ts` when ready) | pipeline | A row with no `uploads` row is a CLI load and counts as ready. |
| `telemetry` | tracks, raw (`raw_offset`, decoded columns), stream, compression (`events_kept`), preview (stored values), quarantine (`_kept_refs`), export (`cleaned.csv`) | pipeline | Belongs to a recording by `raw_ref` prefix. |
| `events` | events, event detail, meta (`airports`), stream, compression, export (`events.csv`) | pipeline | Belongs to a recording by the prefix of `raw_refs[1]`. |
| `uploads` (C7) | every upload endpoint, meta and the default recording (status), `_resolve` (not-ready uploads), compression (`report`) | the upload endpoints and the worker | `uploads_sha256_ok` is unique on `sha256` where status is not `failed`, which settles a concurrent duplicate complete. |
| `quarantine` (C8) | not used | not used | The quarantine endpoint reads the sidecar instead; see Not done in `tasks.md`. |

`app.py` checks `to_regclass('public.uploads')` before it joins `uploads`, so a database from before contract 1.2 still serves the read endpoints.

## Recording filter

`_resolve(conn, recording)`:

- no `recording`: `default_recording`, which is `FLIGHTMIND_DEFAULT_RECORDING` or the ready recording with the latest `ingested_at`;
- an upload whose status is not `ready`: `None`, so events and stream are empty and tracks are 404 (fixed in task 2; before, the id was used as is and a failed or storing upload's rows were served);
- anything else (a ready upload, a CLI load, an unknown id): the id itself; an unknown id simply matches no rows.

`/api/events/{id}`, `/api/raw/{raw_ref}` and `/api/compression/{id}` take no filter and are not limited to ready recordings.

## Upload lifecycle

| Status | Set by | Next |
| --- | --- | --- |
| `uploading` | `POST /api/recordings` | `scanning` on complete; deleted after one idle hour |
| `scanning` | `POST .../complete` (202) | `scanned`, or `failed` |
| `scanned` | worker `_scan` | `queued` |
| `queued` | `POST .../process` | `decoding` when the worker claims it |
| `decoding`, `filtering`, `detecting`, `storing` | worker, then `on_progress` | `ready`, or `failed` |
| `ready` | worker `_set_ready` | final |
| `failed` | worker, or `recover()` after a restart | final; the same file can be uploaded again |

Parts are appended in place: `_append` locks the row, checks the order and the length, writes at `bytes_received`, truncates, and updates `bytes_received` in the same transaction. The retry rule compares only the length of the last part; `complete` checks the sha256 of the whole file.

## Worker model

- One daemon thread per process, started by `ensure_worker()` under a lock. The app lifespan calls it when `FLIGHTMIND_DSN` is set and logs instead of failing when the database is down. `GET`/`POST /api/recordings` and `process` call it again (`_started`), so the worker also starts on the first upload request.
- `ensure_worker()` first runs `recover()`: rows in a processing stage become `failed` with `RESTART_ERROR`, and idle uploads are swept.
- `_loop` runs `run_pending_once()` until it is idle, then waits up to 2 s for `wake()`. Every 10 minutes it runs `sweep_stale()`. Any exception (database down) is logged and the loop waits.
- `run_pending_once()` claims one row with `FOR UPDATE SKIP LOCKED`, `scanning` first, then the oldest `queued`. A queued row is moved to `decoding` inside the claim, so no second process takes it.
- `_process` uses one connection for all progress updates of a job. `on_progress` drops unknown stages and throttles repeats within one stage to one every 0.5 s unless `done` reaches `total`.
- `_fail_processing` always opens a fresh connection, because the job's own connection may be the thing that dropped. A report already returned means `ready`. A failed job whose recording has no `recording_files` row has its file and sidecar deleted.
- Only one process may run: a second process's `recover()` would fail the first process's running job.

## The clean sidecar

`_scan` runs `clean.dry_run` on the first supported stream and saves `<upload_dir>/<id>.clean.json` atomically (write `.tmp`, then `os.replace`). The sidecar holds `records_total`, `item_counts` for 8 CAT021 items, the `quarantine` list (`raw_ref`, `step_code`, `reason`), the step counts, a sample of the first 200 records (`raw_ref`, `record_index`, byte `offset`, items, SAC/SIC, hex) and `stream_id`.

- Record numbers count every packet in the file, as `raw_file.iter_offsets` and the pipeline do, so the sidecar's `raw_ref`s match the stored ones.
- `_clean_of` loads the sidecar, or computes and saves it when it is missing; 409 when the upload has no supported stream or its file is gone.
- Before `ready`, recipe and quarantine come from the sidecar only. Once `ready`, `uploads.report` provides the real counts and the compression step, and `_kept_refs` removes `no_position` records that the pipeline stored anyway.
- `clean.remove_files` deletes the upload file, the sidecar and a leftover `.tmp`; every place that deletes an upload file calls it.

## Error responses

All errors are `{"detail": "<sentence>"}`.

| Code | When |
| --- | --- |
| 404 | Unknown event id or not a uuid; unknown aircraft in the recording; bad, unknown or unreadable raw_ref (including a recording file that is gone); unknown recording or no report or `raw_bytes` 0 for compression; unknown upload id |
| 409 | Part out of order, short, past `size_bytes`, or not uploading; complete when not uploading, bytes missing or the stored size differs; process when not scanned, unsupported stream or several CAT021 streams; preview, recipe and quarantine before `scanned` or when failed; preview of a stream that is not the sidecar's; export before `ready` |
| 413 | `size_bytes` over `FLIGHTMIND_MAX_UPLOAD_MB`; not enough free disk; a part over `part_size_bytes` |
| 415 | Unsupported extension; first bytes not pcap, pcapng or CAT021; raw bytes and extension do not match |
| 422 | `size_bytes` below 1; negative part number; preview or quarantine `limit` out of range; a question over 500 characters (agent on) |
| 429 | `AskGuard` refused the question |
| 503 | `FLIGHTMIND_DSN` unset; database unreachable |

A job's failure is never an HTTP error: it is `status` = `failed` with `error` from `one_sentence`.

## Testing

Tests run from `services/intel` with `python -m pytest -q`. Tests marked `db` need `FLIGHTMIND_TEST_DSN`; each module makes its own database from `contracts/schema.sql` (`tests/realdb.py`). The upload tests replace `uploads.runner` with a stand-in that runs the pipeline CLI on the uploaded bytes with the decoder output replayed from `fixtures/adsb_sample_500.decoded.jsonl`, so stored rows are real pipeline output. New tests from this spec are in `tests/test_real_api_spec.py`.

| Requirement | Test(s) |
| --- | --- |
| 1.1 | `test_real_api.py::test_meta_lists_the_fixture` |
| 1.2 | `test_real_api.py::test_events_default_and_filtered`; `since`: `test_real_api_spec.py::test_compression_404_with_no_data_since_filter_and_a_missing_raw_file` (task 9) |
| 1.3 | `test_real_api.py::test_event_detail_has_the_track` |
| 1.4 | `test_real_api.py::test_track_points_carry_raw_refs_and_event_flags` |
| 1.5 | `test_real_api.py::test_raw_reads_the_original_block_for_kept_and_dropped_records`, `test_real_uploads.py::test_upload_in_three_parts_then_process_to_ready`; file gone: `test_real_api_spec.py::test_compression_404_with_no_data_since_filter_and_a_missing_raw_file` (task 9) |
| 1.6 | `test_real_api_nodb.py` (pcap, pcapng both orders, raw, offset given, past the end, missing file), `test_real_review_fixes.py::test_truncated_record_is_a_raw_file_error`, `::test_non_udp_frames_are_raw_file_errors` |
| 1.7 | `test_real_api.py::test_compression_from_the_pipeline_report`, `test_real_uploads.py::test_upload_in_three_parts_then_process_to_ready`; `raw_bytes` 0 and no report: `test_real_api_spec.py::test_compression_404_with_no_data_since_filter_and_a_missing_raw_file` (task 9) |
| 1.8 | `test_real_api.py::test_stream_replays_positions` |
| 1.9 | `test_real_api_nodb.py::test_no_dsn_is_503`; unreachable: `test_real_api_spec.py::test_startup_goes_on_when_the_worker_cannot_start` (task 6) |
| 2.1 | `test_real_api.py::test_events_default_and_filtered`, `test_real_uploads.py::test_upload_in_three_parts_then_process_to_ready`, `test_real_review_fixes.py::test_agent_client_scopes_events_and_tracks_to_the_recording` |
| 2.2 | Newest ready recording: `test_real_api.py::test_events_default_and_filtered`. `FLIGHTMIND_DEFAULT_RECORDING`: none |
| 2.3 | `test_real_api.py::test_events_default_and_filtered`, `::test_track_points_carry_raw_refs_and_event_flags` |
| 2.4 | `test_real_api_spec.py::test_a_recording_that_is_not_ready_has_no_data` (task 2) |
| 2.5 | none |
| 3.1 | `test_real_api.py::test_ask_without_a_key_says_the_agent_is_off` |
| 3.2, 3.3, 3.4 | `test_real_api_spec.py::test_real_ask_checks_length_and_rate_and_passes_the_recording` (task 8) |
| 4.1, 4.6 | `test_real_uploads.py::test_upload_in_three_parts_then_process_to_ready`; unknown id: `test_real_api_spec.py::test_upload_refusals` (task 4) |
| 4.2 | `test_real_uploads.py::test_same_file_twice_returns_the_first_upload` (file in the upload folder); the id format: none |
| 4.3, 4.4 | `test_real_uploads.py::test_create_checks_extension_and_size` |
| 4.5 | `test_real_uploads.py::test_create_checks_extension_and_size`; disk space: `test_real_api_spec.py::test_upload_refusals` (task 4) |
| 4.7 | Schema checks in every `get()`; `test_real_api_spec.py::test_status_and_progress_move_through_the_stages_while_the_job_runs` (task 3) |
| 5.1, 5.3, 5.5 | `test_real_uploads.py::test_parts_must_be_in_order_and_full_size`; unknown id: `test_real_api_spec.py::test_upload_refusals` |
| 5.2 | none (the refusals leave `bytes_received` unchanged, which `test_parts_must_be_in_order_and_full_size` checks; a crash mid-write is not tested) |
| 5.4 | `test_real_uploads.py::test_parts_must_be_in_order_and_full_size`; not uploading: `test_real_api_spec.py::test_upload_refusals` (task 4) |
| 6.1 | `test_real_uploads.py::test_parts_must_be_in_order_and_full_size` (bytes missing); not uploading: `test_real_api_spec.py::test_upload_refusals` (task 4); stored size differs: none |
| 6.2 | `test_real_uploads.py::test_parts_must_be_in_order_and_full_size` (415) |
| 6.3 | `test_real_review_fixes.py::test_complete_refuses_raw_bytes_in_a_pcap_name`; capture in `.atx`: `test_real_api_spec.py::test_upload_refusals` (task 4) |
| 6.4 | `test_real_uploads.py::test_same_file_twice_returns_the_first_upload`, `test_real_review_fixes.py::test_a_failed_upload_does_not_block_the_same_file`; concurrent complete: none |
| 6.5 | `test_real_uploads.py::test_upload_in_three_parts_then_process_to_ready` |
| 7.1, 7.6 | `test_real_uploads.py::test_upload_in_three_parts_then_process_to_ready`; stages: `test_real_api_spec.py::test_status_and_progress_move_through_the_stages_while_the_job_runs` (task 3) |
| 7.2 | `test_real_uploads.py::test_upload_in_three_parts_then_process_to_ready`, `::test_raw_asterix_upload_has_one_raw_stream`, `::test_file_with_no_cat021_fails_at_scan`, `::test_failed_recording_is_409_and_its_sidecar_is_gone`, `test_real_review_fixes.py::test_scan_skips_truncated_and_non_ip_frames`, `::test_upload_with_junk_frames_scans_and_raw_404s` |
| 7.3 | `test_real_uploads.py::test_scanned_recording_serves_preview_recipe_and_quarantine_from_the_dry_run` |
| 7.4 | `test_real_uploads.py::test_process_needs_a_scanned_recording_and_a_cat021_stream`, `test_real_review_fixes.py::test_file_with_two_cat021_streams_cannot_be_processed_yet` |
| 7.5 | `test_real_api_spec.py::test_status_and_progress_move_through_the_stages_while_the_job_runs` (task 3) |
| 7.7 | `test_real_uploads.py::test_pipeline_error_fails_with_one_sentence`, `test_real_review_fixes.py::test_users_never_see_server_paths` (file deleted); file kept when rows were stored: none |
| 8.1 | `test_real_api_spec.py::test_one_worker_per_process_and_the_off_switch` (task 6) |
| 8.2 | `test_real_uploads.py::test_worker_thread_takes_an_upload_to_ready`; database down at startup: `test_real_api_spec.py::test_startup_goes_on_when_the_worker_cannot_start` (task 6) |
| 8.3 | `test_real_uploads.py::test_restart_fails_mid_processing_and_drops_stale_uploads`; the 10-minute sweep in `_loop`: none |
| 8.4 | `test_real_uploads.py::test_upload_in_three_parts_then_process_to_ready` (one job per call, idle after); scanning before queued: none |
| 8.5 | `test_real_review_fixes.py::test_a_dropped_job_connection_still_marks_the_upload_failed`, `::test_a_run_that_finished_stays_ready_when_its_connection_drops` |
| 8.6, 8.7 | none |
| 9.1 | `test_real_clean.py::test_dry_run_counts_match_the_decoder_output`, `::test_item_counts_and_sample`, `::test_raw_file_gives_the_same_numbers_with_the_same_numbering`, `::test_duplicates_are_flagged_and_not_counted_when_already_set_aside` |
| 9.2 | `test_real_clean.py::test_sidecar_round_trip_and_removal`, `test_real_uploads.py::test_scanned_recording_serves_preview_recipe_and_quarantine_from_the_dry_run`, `::test_failed_recording_is_409_and_its_sidecar_is_gone` |
| 9.3 | `test_real_uploads.py::test_unknown_id_is_404_and_a_recording_not_yet_scanned_is_409`, `::test_failed_recording_is_409_and_its_sidecar_is_gone`, `test_real_clean.py::test_not_scanned_or_failed_is_409`; queued and processing: `test_real_api_spec.py::test_recipe_quarantine_and_preview_work_while_queued_or_processing` (task 5) |
| 9.4 | `test_real_uploads.py::test_scanned_recording_serves_preview_recipe_and_quarantine_from_the_dry_run`, `test_real_clean.py::test_preview_records_follow_the_raw_record_shape`, `::test_field_quality_labels_order_and_percentages`, `::test_scanned_endpoints_without_a_database`; a stream other than the sidecar's: none |
| 9.5 | `test_real_uploads.py::test_preview_before_processing_shows_the_values_stored_after`, `test_cat021.py` (all tests), `test_real_clean.py::test_scanned_endpoints_without_a_database` |
| 9.6 | `test_real_clean.py::test_recipe_before_ready_chains_records_in_and_has_no_stored_size`, `::test_recipe_ready_adds_compression_and_uses_the_report`, `::test_recipe_prefers_the_report_and_quarantine_drops_records_the_pipeline_kept`, `test_real_uploads.py::test_ready_recording_adds_compression_and_exports_a_zip` |
| 9.7 | `test_real_clean.py::test_quarantine_paging`, `::test_recipe_prefers_the_report_and_quarantine_drops_records_the_pipeline_kept` |
| 10.1, 10.2, 10.3 | `test_real_uploads.py::test_ready_recording_adds_compression_and_exports_a_zip`, `::test_scanned_recording_serves_preview_recipe_and_quarantine_from_the_dry_run` (409), `test_real_clean.py::test_export_zip_without_a_database` |
| 11.1, 11.2, 11.3 | `test_real_review_fixes.py::test_error_text_hides_server_paths`, `::test_users_never_see_server_paths`, `test_real_uploads.py::test_pipeline_error_fails_with_one_sentence`, `::test_file_with_no_cat021_fails_at_scan` |
| 11.4 | Every 4xx assertion that reads `detail` |
| 12.1 | `test_real_api_nodb.py::test_no_dsn_is_503` |
| 12.2 | The `env` and `client` fixtures set `FLIGHTMIND_UPLOAD_DIR` and `FLIGHTMIND_REPORT_DIR`; `test_real_uploads.py::test_same_file_twice_returns_the_first_upload` checks the folder |
| 12.3 | `test_real_api_spec.py::test_cors_allows_only_the_listed_origins`, `::test_no_cors_origins_means_same_origin_only` (task 7) |
| 12.4 | `test_serve.py` (generic `FLIGHTMIND_API_APP` and lifespan tests, on test apps) |
| 13.1 to 13.4 | none (a PowerShell script with no automated test) |
| 13.5 | `test_smoke_upload.py` (against the mock API on a real socket) |
