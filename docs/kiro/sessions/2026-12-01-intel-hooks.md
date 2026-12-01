# 2026-12-01: hooks for the intel API tests, the real API contract and commit conventions

- **Who / role:** Zahran (Role 3)
- **Kiro feature:** hook
- **Prompt (verbatim):**

> You are working in the FlightMind repo (current folder), on branch role3/kiro-hooks, which is up to date with main. Read `.kiro/steering/*.md` and the four existing hooks in `.kiro/hooks/` first (their JSON shape is the one to follow). Do not commit, push, or switch branches. Do not touch `.kiro/agents/`, `.kiro/specs/agent-mcp/.spec-state.json`, or any code outside `.kiro/hooks/` and `KIRO.md`.
>
> # Task: agent hooks for the Role 3 code (the real API and the upload backend)
>
> The existing hooks cover the pipeline (property tests, raw_ref guard), the contract types and the Kiro log. Nothing runs when the real API in `services/intel/` changes, and nothing checks the commit conventions this team agreed on. Add these hooks, each as its own `.kiro/hooks/<name>.kiro.hook` file:
>
> 1. **Intel API tests** (`intel-api-tests.kiro.hook`): when a Python file under `services/intel/real_api/`, `services/intel/mock_api/`, `services/intel/agent/` or `services/intel/serve.py` is saved, run the `services/intel` tests. `services/intel/pytest.ini` expects to be run from `services/intel`, so the command must set that as the working folder (the pipeline hook shows how to wrap pytest in `python -c` with `subprocess`; use `cwd=`). Pytest exit code 5 is not a failure. Without `FLIGHTMIND_TEST_DSN` the database tests skip, which is fine.
>
> 2. **Contract check for the real API** (`real-api-contract.kiro.hook`): when a file under `services/intel/real_api/` is saved, ask the agent to check only the saved file: does any response it builds add, drop or rename a field compared with the matching schema in `contracts/openapi.yaml`, or return a status code the contract does not list for that path? If so, say where in one line each; otherwise say nothing and change nothing.
>
> 3. **Commit conventions** (`commit-conventions.kiro.hook`): a manually triggered hook (the user runs it before pushing). It asks the agent to read `git log origin/main..HEAD` and report, without changing anything: any commit with no `Kiro:` trailer (allowed values: `Kiro: spec <spec>/<task>`, `Kiro: vibe`, `Kiro: none`); any commit whose message body names an AI tool or says it was generated (the team rule is to describe the change only; the trailer and KIRO.md are the only places tool use is recorded); and, when a commit's trailer is `spec` or `vibe`, whether `KIRO.md` has a log row for that work. One line per finding, or "all commits follow the conventions".
>
> Check the Kiro documentation you have for the exact `when.type` value of a manually triggered hook and of a file-save hook with several patterns, and use those; do not guess field names.
>
> ## Check them
>
> - Each file is valid JSON (parse it with Python) and has the same keys as the existing hooks.
> - Run hook 1's command yourself from the repo root, with `FLIGHTMIND_TEST_DSN=postgresql://flightmind:flightmind@127.0.0.1:55432/flightmind` set and the interpreter `<temp>` (hook commands run `python`; for this check call that interpreter instead), and record the pass count. Also confirm a failing test makes the command exit non-zero (make a throwaway failing test in the system temp folder or with `-k` on a name that does not exist only if that proves it; do not leave any file behind).
> - Do hook 3's check by hand once on this branch against `origin/main` and record what it reports.
>
> ## Rules
>
> - LF line endings, same indentation as the existing hooks.
> - Add one line at the end of the log table in `KIRO.md`, in the format of the rows above it: `2026-11-30 | Role 3 | hooks/intel | <the three hooks and the check results> | by hand: <write "nothing" unless something was>`.
> - When done, print a short summary: files added, check results, anything you could not do.

- **What Kiro did:** added three files in `.kiro/hooks/`. `intel-api-tests` (fileEdited on
  `services/intel/real_api`, `mock_api` and `agent` Python files and `serve.py`) runs
  `pytest -q` with `cwd=services/intel`; exit code 5 counts as a pass. `real-api-contract`
  (fileEdited on `services/intel/real_api/**`) asks the agent to check the saved file's
  response fields and status codes against `contracts/openapi.yaml`, one line per finding,
  else nothing. `commit-conventions` (userTriggered) asks the agent to read
  `git log origin/main..HEAD` and report missing or unknown `Kiro:` trailers, message bodies
  that name an AI tool, and `spec` or `vibe` commits with no `KIRO.md` row; it accepts
  `Kiro: hook` because `.gitmessage` lists it, although the prompt left it out. Checks: all
  seven hook files parse as JSON with the same top-level keys; the test hook's command,
  run with the test database up and `FLIGHTMIND_TEST_DSN` set, gave 275 passed with exit 0
  (Kiro's own run without a database gave 242 passed and 33 skipped), exited 1 on a
  throwaway failing test, and exited 0 on pytest exit 5. `commit-conventions` checked by
  hand: there were no commits ahead of `origin/main`. Kiro CLI lists manual hooks but cannot
  run them from `/hooks`. Commit f763e11 (`Kiro: vibe`), PR #47; its message reports the same 275
  passed.
- **What we fixed by hand:** nothing (`KIRO.md` row: "by hand: nothing").
- **Screenshot:** none
- **Worth using in:** write-up
