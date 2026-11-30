# Tasks: the real API and the upload backend

Implements `requirements.md` and `design.md` in this folder. All paths are relative to the repo root. Run the tests from `services/intel` with `FLIGHTMIND_TEST_DSN` set to a Postgres that has TimescaleDB and pgvector (`python -m pytest -q -p no:cacheprovider`). Do not edit anything under `web/`, `contracts/` or `services/pipeline/`.

Task 1 is this spec. Tasks 2 to 9 are the gaps it found: a requirement with no test, or code that did not do what the contract says. Every new test is in `services/intel/tests/test_real_api_spec.py`; it reuses the upload fixtures of `test_real_uploads.py`.

- [x] 1. Write the spec from the existing code
  - Files: `.kiro/specs/real-api-uploads/requirements.md`, `design.md`, `tasks.md`.
  - Derive the requirements from `contracts/openapi.yaml` 1.2.0, `data-contracts.md`, the tickets (SCRUM-37, SCRUM-62, SCRUM-64, SCRUM-65, SCRUM-68, BUG-005), the docstrings and the existing tests. Map every requirement to the tests that cover it, or "none".
  - **Result (2026-11-30):** 13 requirements written; the testing table in design.md maps each acceptance criterion to its tests. Baseline before any change: `services/intel` pytest with `FLIGHTMIND_TEST_DSN`, 275 passed, 0 skipped. Gaps found: one place where the code disagreed with the contract (task 2) and seven requirements with no test (tasks 3 to 9). Smaller gaps are under Not done.
  - _Requirements: all_

- [x] 2. A recording that is not ready has no data
  - The contract (`RecordingFilter`) says an unknown or not-ready recording has no data: events and stream empty, tracks 404. `_resolve` in `real_api/app.py` used any `recording` as given, so an upload in `storing`, or a `failed` one whose job had already written rows, served its events, tracks and stream.
  - Test first, then the smallest fix in `_resolve`.
  - **Result (2026-11-30):** New `test_a_recording_that_is_not_ready_has_no_data[storing]` and `[failed]`: a ready upload with one hand-made event serves events, track and stream; after its status is set to `storing` or `failed`, it is not in `/api/meta`, events and stream are empty, the track is 404, and the default events do not include it. Both failed before the fix (`/api/events?recording=<id>` returned the event). Fix: `_resolve` returns `None` for a recording that has an `uploads` row whose status is not `ready`, checked only when the `uploads` table exists. CLI loads, ready uploads and unknown ids behave as before. 2 tests, both pass. `/api/ask` with `recording_id` goes through the same endpoints, so it follows the same rule.
  - _Requirements: 2.3, 2.4_

- [x] 3. Processing stages and progress while the job runs
  - No test watched the status while `run_recording` runs; the stand-in reported its stages only after the work was done, and nothing checked the 0.5 s throttle or that unknown stages are ignored.
  - **Result (2026-11-30):** New `test_status_and_progress_move_through_the_stages_while_the_job_runs`: a runner reads `GET /api/recordings/{id}` after each `on_progress` call and sees `decoding` 0/10, `detecting` 5/10, a repeat within 0.5 s not written, an unknown stage ignored, `storing` 10/10, then `ready` with `record_count` 10. `progress` is null while queued. 1 test, passes; no code change.
  - _Requirements: 4.7, 7.1, 7.5, 7.6_

- [x] 4. Upload refusals with no test
  - Untested: a part or a complete on an upload that is no longer `uploading` (409), the 404s of GET, parts, complete and process for an unknown id, a pcap named `.atx` (415), and the free-disk check on create (413).
  - **Result (2026-11-30):** New `test_upload_refusals` covers all of them; the disk check is driven by a patched `shutil.disk_usage`. 1 test, passes; no code change.
  - _Requirements: 4.5, 4.6, 5.4, 5.5, 6.1, 6.3_

- [x] 5. Recipe, quarantine and preview from scanned on
  - The contract says these work from `scanned` on. Only `scanned` and `ready` were tested.
  - **Result (2026-11-30):** New `test_recipe_quarantine_and_preview_work_while_queued_or_processing[queued]` and `[detecting]`: recipe (same body as when scanned, `stored_bytes` and `ratio` null), quarantine and preview answer 200, export stays 409. 2 tests, pass; no code change.
  - _Requirements: 9.3, 9.6, 10.1_

- [x] 6. One worker per process, and startup when the database is not up
  - No test called `ensure_worker` twice, tried `FLIGHTMIND_UPLOAD_WORKER=off`, or ran the app's lifespan with a worker that cannot start.
  - **Result (2026-11-30):** New `test_one_worker_per_process_and_the_off_switch` (no database: `recover` and `_loop` are patched): `off` starts nothing; `on` twice gives the same live thread and one `recover`; `stop_worker` ends it. New `test_startup_goes_on_when_the_worker_cannot_start`: with no DSN the lifespan does not try; with a DSN to a closed port and a worker that raises, the app starts and `/api/meta` answers 503. 2 tests, pass; no code change.
  - _Requirements: 1.9, 8.1, 8.2_

- [x] 7. CORS
  - `FLIGHTMIND_CORS_ORIGINS` had no test. It is read when the module loads, so the test loads a fresh copy of `real_api/app.py` under another module name.
  - **Result (2026-11-30):** New `test_cors_allows_only_the_listed_origins` (a listed origin gets `access-control-allow-origin` on the preflight and on a 503 GET; another origin gets none; spaces around entries are trimmed) and `test_no_cors_origins_means_same_origin_only`. 2 tests, pass; no code change.
  - _Requirements: 12.3_

- [x] 8. `/api/ask` on the real API
  - The 500-character limit, the rate limit and the `recording_id` pass-through were only tested on the mock API's `/api/ask`, which is a separate route.
  - **Result (2026-11-30):** New `test_real_ask_checks_length_and_rate_and_passes_the_recording`, with the agent switched on by patching `agent_enabled` and a fake `answer_question` (no model call): a 501-character question is 422 and never reaches the agent, `recording_id` reaches it, and the third question with a 2-per-minute guard is 429. 1 test, passes; no code change.
  - _Requirements: 3.2, 3.3, 3.4_

- [x] 9. Read cases with hand-made rows: compression with no data, `since`, a recording file that is gone
  - `data-contracts.md` says a recording with `raw_bytes` 0 is 404 for compression; no test had one. The `since` filter and `/api/raw` for a file that is no longer on disk had no test.
  - **Result (2026-11-30):** New `test_compression_404_with_no_data_since_filter_and_a_missing_raw_file` on its own empty database: a report with `raw_bytes` 0 is 404 "has no data yet", a recording with no report is 404, `since` keeps only the later of two events, and `/api/raw` for a missing file is 404 "no longer on this server". 1 test, passes; no code change.
  - _Requirements: 1.2, 1.5, 1.7_

**Test run after tasks 2 to 9 (2026-11-30):** from `services/intel` with `FLIGHTMIND_TEST_DSN` (Postgres in `fm-test-db`), `python -m pytest -q -p no:cacheprovider`: 287 passed, 0 skipped (275 before, plus 12 in `test_real_api_spec.py`).

## Not done

Smaller gaps found while writing the spec, left open:

- `/api/meta` falls back to `datetime.now(timezone.utc)` for `sim_time` when there is no recording. Contract C6 says to call `clock.now()`, but `services/intel` has no clock module yet; adding one is a separate change.
- `FLIGHTMIND_DEFAULT_RECORDING` (2.2) and "no recording at all" (2.5) have no test.
- The 10-minute idle sweep inside `_loop`, `scanning` before `queued` in `run_pending_once`, and a worker step that survives a database that is down (8.3, 8.4, 8.6) have no test.
- A failed job whose rows were stored keeps its file so its raw_refs still open (7.7); no test.
- Complete when the stored file has another size than `size_bytes` (6.1), and two concurrent completes of the same bytes (6.4), have no test.
- Preview of a supported stream that is not the sidecar's stream (9.4) has no test; it can only happen once several CAT021 streams can be processed.
- The upload id format (`r` + 10 hex digits, 4.2) is not asserted.
- Re-sending the last part after `complete` answers 409, not 204. The contract allows both readings (204 for a retry, 409 when no longer uploading); a client retries before it completes, so this was left as it is.
- `/api/events/{id}` `similar` is not limited to one recording or to ready recordings. The contract is silent, and similar past events across recordings is the side feature in `product.md`.
- `scripts/run-upload-demo.ps1` (13.1 to 13.4) has no automated test.
- The C8 `quarantine` table is not written; the quarantine endpoint reads the sidecar.
