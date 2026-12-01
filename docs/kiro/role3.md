# How Role 3 used Kiro

Role 3 is Zahran. Role 3 owns the intelligence side of FlightMind: embeddings, the cited
agent and its MCP server, the mock API and the real API, the upload backend, and deploy
(`services/intel/`, `infra/`). This page is source material for the Kiro write-up. Every
fact comes from `KIRO.md`, the `tasks.md` Result lines of the specs, or the git log of
`main` and of three open branches: `role3/backend-image` (PR #45),
`role3/real-api-spec` (PR #46) and `role3/kiro-hooks` (PR #47).

## Specs

Role 3 has four specs. Two are on `main`, two are on open pull requests.

| Spec | Ticket | Where | Tasks ticked |
| --- | --- | --- | --- |
| `agent-mcp` | SCRUM-34, SCRUM-36 | `main` | 23 of 25 |
| `api-deploy` | SCRUM-38 | `main` | 12 of 20 |
| `backend-deploy` | BUG-001, BUG-002, BUG-006 | PR #45 | 5 of 6 |
| `real-api-uploads` | SCRUM-37, 62, 64, 65, 68, BUG-005 | PR #46 | 9 of 9 |

**`agent-mcp`.** Part 1 (tasks 1 to 9) is a stdio MCP server with one tool, `get_track`,
that calls `GET /api/tracks/{icao24}` and returns the body unchanged. Part 2 (tasks 10 to
25) is the cited agent behind `/api/ask`: an API client, four tools (`query_tracks`,
`search_events`, `get_track`, `get_raw`), a tool-use loop, an evidence rule that drops any
claim whose citation no tool returned, and a rate-limit guard. Kiro wrote the spec and
implemented tasks 1 to 4, 6 and 10 to 21. Tasks 8, 22 and 23 were done by hand outside
Kiro. Tasks 24 and 25 are open.
What the spec process caught: task 1 was a spike. It found that `FastMCP` publishes a
parameter named `from` in the schema but fails at call time ("unexpected keyword argument
'from'"). The design switched to the low-level `Server` with a hand-written input schema,
and `requirements.txt` pins `mcp>=1.2,<2` because `mcp` 2.x renamed `FastMCP`. In Part 2,
review found that the Docker image did not copy the new `agent` package. Kiro added the
missing `COPY` line and `tests/test_dockerfile.py`, which fails if a module the image
imports is not copied.

**`api-deploy`.** One container that serves the API under `/api/` and the built web UI
everywhere else (`serve.py`), a two-stage root `Dockerfile` (216 MB, non-root), and the
smoke check `infra/smoke.py`. Kiro wrote the spec (16 tasks in two phases) and implemented
tasks 1 to 7, then tasks 17, 18 and 20 for Vercel. Kiro built the image and ran the smoke
check against the container: 6 of 6 passed. Tasks 8 (browser check) and 19 (the Vercel
deploy) were done by hand. Task 9 is open because Railway refused to create the project
(the trial had expired); tasks 11 to 16 were blocked on the real API.
What the spec process caught: task 1 found that Starlette `StaticFiles` raises
`HTTPException` when it is called as a bare ASGI app, so the dispatcher catches it. When
Railway, Render and Azure for Students each refused, the spec was rewritten for Vercel
(tasks 17 to 20) instead of patching the deploy by hand. The site is live at
https://flightmind.vercel.app and `infra/smoke.py` passes 6 of 6 against it.

**`backend-deploy` (PR #45).** The backend image for Railway, built from
`services/intel/Dockerfile` (started in Role 2's commit 9fe88bb). Stage 1 builds the
ASTERIX decoder with the existing `build_asterix.sh`. Stage 2 adds the decoder, the
pipeline package and only the API dependencies, and keeps uploads under `/data` for a
Railway volume. `infra/smoke.py` gained `--api-only`. Kiro wrote the spec and did tasks 1
to 5. The check ran for real: image 284 MB, uid 10001, decoder 2.8.10, the fixture upload
reached `ready` 2.1 s after upload (383 telemetry rows), and the upload was still `ready`
after `docker restart`. 277 tests passed. Task 6, the Railway deploy, is not ticked in the spec, but Role 2
(Ata) deployed the backend on Railway: checked on 2026-12-01,
`GET https://flightmind-api-production.up.railway.app/api/recordings` listed two uploads
with status `ready`, `adsb_5minute.pcap` (9,643,214 bytes, 86,660 records) and
`flightmind-sample-cat021.pcap` (749,688 bytes, 6,576 records, 3 events).
What the spec process caught: review of the first result found a `VOLUME /data` line.
Railway refuses to build a Dockerfile that uses `VOLUME`. A follow-up prompt had Kiro
remove the line, add a comment saying why, and add "no VOLUME keyword" as an acceptance
criterion.

**`real-api-uploads` (PR #46).** This spec was written after the code (see "Work done
outside Kiro" below). It records 13 requirements for the real API and the upload backend,
with a table in `design.md` that maps every acceptance criterion to its tests, or "none".
Task 1 is the spec. Tasks 2 to 9 are the eight gaps it found, all done in Kiro, with the
new tests in `services/intel/tests/test_real_api_spec.py`.
What the spec process caught: one place where the code disagreed with the contract.
`/api/events`, `/api/tracks` and `/api/stream` still served the rows of an upload that was
not ready (still `storing`, or `failed` after rows were written). The contract says a
not-ready recording has no data. The test was written first and failed; the fix is in
`_resolve` in `real_api/app.py`. The other seven gap tasks added tests for behaviour that
had none: stage progress while a job runs, upload refusals, recipe and preview before
ready, one worker per process, CORS, `/api/ask` limits and read edge cases. Tests went
from 275 to 287 passed. Smaller gaps are listed under "Not done" in `tasks.md`.

## Hooks

`main` has four hooks from Role 1. PR #47 adds three for Role 3, written in a Kiro chat
session:

- **`intel-api-tests`** (on file save): when a Python file under
  `services/intel/real_api/`, `mock_api/` or `agent/`, or `services/intel/serve.py`, is
  saved, it runs the `services/intel` tests from that folder. Pytest exit code 5 (no tests
  collected) counts as a pass. Checked: with the test database running and `FLIGHTMIND_TEST_DSN` set, the
  command passed 275 tests with exit 0 (an earlier run without a database gave 242 passed
  and 33 skipped), and it exited 1 on a throwaway failing test.
- **`real-api-contract`** (on file save): when a file under `services/intel/real_api/` is
  saved, Kiro checks that file's response fields and status codes against
  `contracts/openapi.yaml` and reports one line per difference. It never edits a file.
- **`commit-conventions`** (run by hand before pushing): Kiro reads
  `git log origin/main..HEAD` and reports a missing or unknown `Kiro:` trailer, a message
  body that names an AI tool, and a `spec` or `vibe` commit with no `KIRO.md` row. It
  changes nothing.

Kiro CLI lists the manual hook but cannot run it from `/hooks`; the `KIRO.md` row records
this.

## Steering

Every Role 3 prompt starts with "Read `.kiro/steering/*.md` first". The files Role 3 relies
on:

- **`data-contracts.md`** (included for `services/**` and `contracts/**`). It states the
  API rules in plain words: citations as `{kind, id, label}`, the compression report
  (a recording with `raw_bytes` 0 returns 404), and the upload flow (50 MB parts, the
  status order, what works from `scanned` on, and that an unknown or not-ready recording
  has no data). The not-ready bug above was found by checking the code against this
  rule. The compression line was added in the SCRUM-60 session, together with the
  endpoint.
- **`tech.md`** (always included). It names the model APIs, keys and budget, and the rules
  `raw_ref` on every row and `clock.now()` instead of system time. The SCRUM-32 session
  edited it. The `real-api-uploads` spec lists one rule it does not meet yet: `/api/meta`
  reads system time for `sim_time` when there is no recording, because `services/intel`
  has no clock module.
- **`structure.md`** (always included). Folder ownership. Role 3 prompts say not to edit
  `web/`, `contracts/` or `services/pipeline/`, and the specs repeat it.
- **`product.md`**. The "not enough evidence" rule, which the agent's evidence rule
  implements.

## MCP

SCRUM-34 added the `flightmind` MCP server (`services/intel/mcp_server/`), registered in
`.kiro/settings/mcp.json`. It started with `get_track`; agent-mcp task 17 added
`query_tracks`, `search_events` and `get_raw`, sharing one API client with the agent.

The server was checked in Kiro twice, against the mock API. Both clips are in
`docs/kiro/scrum-34/` and listed in `docs/kiro/clips.md`:

- `2026-11-25_role3_mcp-get_track.mp4` (with a `.png`): Kiro IDE connected the server
  (log `mcp.connect.ok`) once the folder was trusted, and `kiro-cli chat` called
  `get_track` three times: `8A0F21` returned 60 points starting at `rec01:0`, `ZZZZZZ`
  returned the unknown-aircraft message, and with the API stopped it returned the
  unreachable message. These calls were not typed by a person.
- `2026-11-26_role3_mcp-get_track-ide.mp4`: Zahran typed the same three asks into the
  Kiro IDE chat panel, with the same results (115 s, played at 1.75x).
- `2026-11-26_role3_crew-mcp-servers.png`: Kiro Crew 0.13.1 does not read
  `.kiro/settings/mcp.json`; `flightmind` is not among its 13 servers.

## Chat (vibe) sessions

- **SCRUM-31, local stack.** Kiro wrote `infra/docker-compose.yml` (Timescale and pgvector
  in one image) and the init scripts, and checked that both extensions load and all
  tables build. Fixed by hand: the first draft mounted a subfolder into
  `/docker-entrypoint-initdb.d`, which Postgres does not scan.
- **SCRUM-32, model providers.** Kiro compared providers and edited `schema.sql`,
  `data-contracts.md` and `tech.md`. Zahran rejected its switch to `vector(768)` and kept
  `vector(1024)` with `output_dimensionality=1024`. Role 1's review caught a retired
  embedding model and a missing README disclosure, which Kiro then fixed.
- **SCRUM-33, mock API.** Kiro wrote `services/intel/mock_api` (all 7 paths of
  `openapi.yaml`) and 12 tests that validate every response against the contract, checked
  by breaking the data on purpose. The web UI could start before the pipeline existed.
- **SCRUM-60, compression endpoint.** One prompt: the contract path and schema,
  regenerated `types.ts`, the `data-contracts.md` line, the mock response and 4 tests.
- **BUG-005, preview before processing.** On the real API the Preview step showed dashes
  before an upload was processed. Kiro wrote a CAT021 value reader for the first record of
  a block and a pcap time reader, and checked all 500 fixture records against the
  pipeline's own `point_from_block` for all 10 keys. 275 tests passed. Session note:
  `docs/kiro/sessions/2026-11-30-bug005-preview.md`.

## Work done outside Kiro, and how it was brought back

Some Role 3 work was written with Claude Code, outside Kiro, and carries `Kiro: none` in
the log: the upload contract (SCRUM-62), the first real API and the upload worker
(SCRUM-37, SCRUM-64), and the local demo behind a Cloudflare tunnel (SCRUM-65). Several
deploy fixes and the proof runs of the agent on the live LLM API were also done by hand.
Each has a `KIRO.md` row that says "by hand, outside Kiro" and, where it applies, names
the tool (see the SCRUM-62, SCRUM-37 + SCRUM-64 and SCRUM-65 rows).

To bring the real API and upload backend back under Kiro, the `real-api-uploads` spec was
written afterwards from the existing code, the contract and the tickets. Its first line
says so: it records what the code must do and drives the remaining work; it is not a plan
the code was built from. Kiro then did its eight gap tasks, including the not-ready fix.

## Numbers

`bash scripts/kiro-stats` on `main` at 0f9cde4 (the open branches are not counted):

```
specs=10
tasks_done=117
tasks_open=13
hooks=4
steering_files=6
custom_agents=2
kiro_md_entries=75
commits_total=225
commits_kiro_spec=56
commits_kiro_vibe=50
commits_kiro_hook=0
commits_kiro_none=57
trailer_corrections_applied=5
```

Role 3 spec tasks ticked: 49 of 60. On `main`, 35 (`agent-mcp` 23, `api-deploy` 12); on
the open PRs, 14 (`backend-deploy` 5, `real-api-uploads` 9). The ticked count includes
tasks 8, 22 and 23 of `agent-mcp` and 8 and 19 of `api-deploy`, which were done by hand.

Role 3's 66 non-merge commits on `main`, after the trailer corrections in `KIRO.md`:
`Kiro: spec` 4, `Kiro: vibe` 16, `Kiro: none` 46. The three open PRs add one `spec`
commit each for `backend-deploy` and `real-api-uploads`, and one `vibe` commit for the
hooks.
