# FlightMind Crew app

Two Kiro Crew extensions that make a Crew agent safe and useful on FlightMind: a Stop hook
that keeps `contracts/types.ts` in step with `contracts/openapi.yaml`, and an MCP server that
lets the agent query recorded CAT021 data and cite the raw record behind every answer.

Crew does not read `.kiro/hooks/` or `.kiro/settings/mcp.json`, so both are added by hand in
the Crew dashboard. This folder holds the files you need for that.

| Part | File |
| --- | --- |
| Stop hook (single source, not copied) | `scripts/crew-hooks/contract-types-guard.py` |
| MCP server entry | `crew/mcp/flightmind.crew.json` |

## Feature 1: Contract-types Stop hook

After each Crew agent turn, the hook checks whether `contracts/openapi.yaml` changed (against
HEAD) while `contracts/types.ts` did not. If so, it prints `{"decision":"block"}` with a reason,
and the agent takes one more turn to regenerate the types with `openapi-typescript@7`:

```
npx --yes openapi-typescript@7 contracts/openapi.yaml -o contracts/types.ts
```

- It blocks at most once per contract state. The state is a hash of both files, kept in a
  temp file, so the agent cannot be stuck in a loop.
- It always exits 0. Any error inside the script is swallowed so it never stops the agent.
- If `contracts/openapi.yaml` is not in the folder it is given, it stays silent.

Install: Crew dashboard > Agent Capabilities > Hooks > New Hook.

- Event: `Stop`
- Command: `python <repo>/scripts/crew-hooks/contract-types-guard.py <repo>`

Replace `<repo>` with the absolute path of this repo. Demo: 2026-11-22 (see [KIRO.md](../KIRO.md)).

## Feature 2: FlightMind MCP server

The server (`services/intel/mcp_server/server.py`) exposes four tools over the FlightMind HTTP
API. Their descriptions come from `services/intel/agent/tools.py`. In short:

- `query_tracks`: summarises the tracks of aircraft in the recording. For each aircraft it gives
  the number of points in the time window, first and last time, lowest and highest altitude in
  feet, and the first and last `raw_ref`, plus `min_alt_raw_ref` and `max_alt_raw_ref` for
  altitude claims. It only searches aircraft that have at least one detected event, and at most
  20 of them.
- `search_events`: lists detected events (`go_around`, `holding`, `squawk_7500`, `squawk_7600`,
  `squawk_7700`) with id, type, aircraft, start and end time, airport, severity, record count
  and first and last `raw_ref`. Filters: `type`, `airport`, `since`.
- `get_track`: the 4D track (time, latitude, longitude, altitude in feet) of one aircraft by
  `icao24`, with optional `from`, `to` and `max_points` (2 to 200). Every point has a `raw_ref`,
  and `kept_for_event` marks points that belong to a detected event.
- `get_raw`: one raw CAT021 record by `raw_ref` (for example `rec01:12`), with the decoded fields
  and the record's hex bytes.

`get_raw` is what lets every answer cite the raw ASTERIX CAT021 record: the agent can check the
exact squawk or altitude at one moment instead of trusting a summary.

Install: Crew > Customize > MCP Servers > Add Custom. Paste `crew/mcp/flightmind.crew.json` and
replace `<ABSOLUTE_REPO_PATH>` with the absolute path of this repo.

- `FLIGHTMIND_API_BASE` defaults to `http://localhost:8000` (the local API). To use the hosted
  Railway API instead, set it to that URL.
- Crew 0.13.1 does not read `.kiro/settings/mcp.json`, which is why this manual entry is needed:
  [screenshot](../docs/kiro/scrum-34/2026-11-26_role3_crew-mcp-servers.png).

## Try it

Ask the Crew agent:

1. "Find holding events and cite the raw records."
2. "Which aircraft squawked 7700? Show the raw record that proves it."
3. "Get the track of 8A0F21 and tell me its highest altitude, with the raw_ref."

If the data does not support an answer, the agent should say "not enough evidence".

## Honest status

- The hook was demoed in Crew on 2026-11-22.
- The MCP tools were verified in Kiro IDE and kiro-cli. Crew uses the manual entry above.
