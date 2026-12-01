# 2026-12-01: a spec for the real API and uploads, written after the code (real-api-uploads)

- **Who / role:** Zahran (Role 3)
- **Kiro feature:** spec
- **Prompt (verbatim):**

> You are working in the FlightMind repo (current folder), on branch role3/real-api-spec, which is up to date with main. Read `.kiro/steering/*.md` first, and `.kiro/specs/api-deploy/` for the spec format and tone this team uses. Do not commit, push, or switch branches. Do not touch `.kiro/agents/`, `.kiro/specs/agent-mcp/.spec-state.json`, `web/`, `services/pipeline/` or `contracts/`.
>
> # Task: a spec for the real API and the upload backend, then close the gaps it finds
>
> The Postgres-backed API and the upload flow were built before this repo had a spec for them (SCRUM-37 real API, SCRUM-62 upload contract, SCRUM-64 upload worker, SCRUM-65 local demo with a tunnel, SCRUM-68 preview/recipe/quarantine/export, BUG-005 preview values). The code is:
> - `services/intel/real_api/app.py`, `db.py`, `uploads.py`, `raw_file.py`, `clean.py`, `cat021.py`
> - `services/intel/tests/test_real_api.py`, `test_real_api_nodb.py`, `test_real_uploads.py`, `test_real_clean.py`, `test_real_review_fixes.py`, `test_cat021.py`
> - `scripts/run-upload-demo.ps1` and the upload part of `infra/smoke.py`
> - the contract they serve: `contracts/openapi.yaml` (read only)
>
> ## 1. Write the spec: `.kiro/specs/real-api-uploads/`
>
> `requirements.md`, `design.md`, `tasks.md` in the same style as `.kiro/specs/api-deploy/`.
> - At the top of `requirements.md` and `design.md`, one line saying plainly that this spec was written on 2026-11-30 from code that already existed, to record what it must do and to drive the remaining work; it is not a plan the code was built from.
> - `requirements.md`: numbered requirements with acceptance criteria for what the code must do as the contract and the tickets describe it: read endpoints (meta, events, event detail, tracks, raw, compression, stream, ask), the upload lifecycle (create, parts, complete, scan, process, statuses `uploading`, `scanned`, `queued`, the processing stages, `ready`, `failed`, delete), the worker (one per process, failure handling when a connection drops, an upload that finished before a drop stays ready), preview/recipe/quarantine/export, size limits, CORS, where files live (`FLIGHTMIND_UPLOAD_DIR`, `FLIGHTMIND_REPORT_DIR`), and the local tunnel demo. Derive them from the contract, the code, the docstrings and the existing tests; do not invent behaviour the code does not have.
> - `design.md`: modules and how they fit, the database tables they touch (from `contracts/schema.sql`, read only), the worker model, the clean sidecar, error responses, and a testing table mapping each requirement to the test(s) that cover it today, or "none".
> - `tasks.md`: task 1 = this spec (ticked, with Result). Then one task per real gap you found: a requirement with no test, or code that does not do what the contract or the docstring says. Each with `_Requirements:_` links. Keep it to the gaps that matter (at most about 8); list anything smaller under "Not done" at the end.
>
> ## 2. Do the gap tasks
>
> For each gap task: write the missing test first; if it fails because the code is wrong, fix the code with the smallest change and say what was wrong in the task's Result. Do not change the API's behaviour where the contract and the code agree, do not refactor, do not rename. Tick each task with its Result (what was added, test names, pass counts).
>
> ## 3. Run the tests
>
> From `services/intel`, with `FLIGHTMIND_TEST_DSN=postgresql://flightmind:flightmind@127.0.0.1:55432/flightmind` (Postgres in the Docker container `fm-test-db`, already running), using `<temp> -m pytest -q -p no:cacheprovider`. The whole `services/intel` suite must pass (275 or more, plus your new tests), with no skips caused by your tests.
>
> ## Rules
>
> - Keep each file's line endings and encoding as they are (check with a byte read before editing; `test_real_clean.py` starts with a UTF-8 BOM).
> - No new dependencies. Python 3.12. Follow the style of the surrounding code (short docstrings that say why).
> - Add one line at the end of the log table in `KIRO.md`, in the format of the rows above it: `2026-11-30 | Role 3 | real-api-uploads/1-N | <spec written after the code; the gaps found and closed, with test counts> | by hand: <write "nothing" unless something was>`.
> - When done, print a short summary: files changed, gaps found, fixes made, test results, anything you could not do.

- **What Kiro did:** wrote `.kiro/specs/real-api-uploads/` from `contracts/openapi.yaml`
  1.2.0, `data-contracts.md`, SCRUM-37, 62, 64, 65, 68, BUG-005, the docstrings and the
  tests: 13 requirements, and a table in `design.md` mapping each acceptance criterion to
  its tests. The first line of `requirements.md` says the spec was written from code that
  already existed. It found eight gaps and closed them (tasks 2 to 9), with every new test
  in `services/intel/tests/test_real_api_spec.py`. One was a code fix: `/api/events`,
  `/api/tracks` and `/api/stream` served the rows of an upload that was not ready (storing,
  or failed after rows were written); `_resolve` in `real_api/app.py` now gives no data for
  such an upload, as the contract says (2 tests, red before the fix). The other seven added
  tests only: stage progress and the 0.5 s throttle, upload refusals, recipe, quarantine and
  preview while queued or processing, one worker per process and the off switch, CORS, the
  real `/api/ask` limits, and compression, `since` and missing-file reads. `services/intel`
  pytest: 275 passed before, 287 passed and 0 skipped after. Smaller gaps are listed under
  "Not done" in `tasks.md`, including `sim_time` reading system time instead of
  `clock.now()`. Commit 91a77fa (`Kiro: spec real-api-uploads/1-9`), PR #46.
- **What we fixed by hand:** nothing (`KIRO.md` row: "by hand: nothing"). The code the spec
  describes was written earlier outside Kiro (SCRUM-37, 62, 64, 65 rows in `KIRO.md`).
- **Screenshot:** none
- **Worth using in:** write-up (a spec used to audit existing code; its first gap test
  found a real contract bug)
